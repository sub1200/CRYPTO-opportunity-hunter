"""Exchange data layer built on CCXT. Public market data only.

No exchange trading API keys are ever requested or stored. Every method returns
`None` on failure and records the error in `self.last_errors` so callers can
degrade gracefully instead of inventing data.
"""
from __future__ import annotations

import logging
import math
import os
import time
from typing import Any, Dict, List, Optional

import ccxt
import pandas as pd

from .config import Settings, get_settings

logger = logging.getLogger(__name__)

TIMEFRAME_MS = {
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "2h": 7_200_000,
    "4h": 14_400_000,
}

# (exchange, market_type) -> ccxt class name
CLIENT_CLASSES = {
    ("bingx", "spot"): "bingx",
    ("bingx", "swap"): "bingx",
    ("binance", "spot"): "binance",
    ("binance", "swap"): "binanceusdm",
    ("bybit", "spot"): "bybit",
    ("bybit", "swap"): "bybit",
    ("okx", "spot"): "okx",
    ("okx", "swap"): "okx",
    ("kucoin", "spot"): "kucoin",
    ("kucoin", "swap"): "kucoinfutures",
    ("gate", "spot"): "gate",
    ("gate", "swap"): "gate",
    ("bitget", "spot"): "bitget",
    ("bitget", "swap"): "bitget",
    ("kraken", "spot"): "kraken",
    ("coinbase", "spot"): "coinbase",
}


class ExchangeManager:
    def __init__(self, settings: Optional[Settings] = None, exchanges: Optional[List[str]] = None):
        self.settings = settings or get_settings()
        self.exchanges = exchanges or list(self.settings.exchanges)
        self.clients: Dict[str, ccxt.Exchange] = {}
        self.last_errors: Dict[str, str] = {}
        self._markets_loaded: Dict[str, bool] = {}
        for name in self.exchanges:
            for market_type in self.settings.market_types:
                self._init_client(name, market_type)

    # ------------------------------------------------------------------ setup
    def _init_client(self, exchange: str, market_type: str) -> Optional[ccxt.Exchange]:
        key = f"{exchange}:{market_type}"
        if key in self.clients:
            return self.clients[key]
        class_name = CLIENT_CLASSES.get((exchange, market_type))
        if not class_name or not hasattr(ccxt, class_name):
            return None
        try:
            cls = getattr(ccxt, class_name)
            config: Dict[str, Any] = {
                "enableRateLimit": True,
                "timeout": int(self.settings.http_timeout * 1000),
                "options": {"defaultType": market_type, "adjustForTimeDifference": True},
            }
            # Honour HTTP(S)_PROXY when present (sandboxes / corporate networks). ccxt's sync
            # HTTP layer does not read these variables by itself.
            proxy_url = (
                os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
                or os.environ.get("ALL_PROXY") or os.environ.get("all_proxy")
            )
            if proxy_url and not os.environ.get("HUNTER_IGNORE_PROXY"):
                config["proxies"] = {"http": proxy_url, "https": proxy_url}
            ex = cls(config)
            self.clients[key] = ex
            return ex
        except Exception as exc:  # pragma: no cover - depends on ccxt internals
            self.last_errors[key] = f"init_failed: {exc}"
            return None

    def client(self, exchange: str, market_type: str) -> Optional[ccxt.Exchange]:
        return self._init_client(exchange, market_type)

    def configured_pairs(self) -> List[Dict[str, str]]:
        return [{"exchange": e, "market_type": mt} for e in self.exchanges for mt in self.settings.market_types
                if f"{e}:{mt}" in self.clients]

    def load_markets(self, exchange: str, market_type: str) -> Dict[str, Any]:
        key = f"{exchange}:{market_type}"
        ex = self.client(exchange, market_type)
        if ex is None:
            return {}
        try:
            if not self._markets_loaded.get(key) or not ex.markets:
                ex.load_markets()
                self._markets_loaded[key] = True
            return ex.markets or {}
        except Exception as exc:
            self.last_errors[key] = f"load_markets: {exc}"
            logger.warning("load_markets failed for %s: %s", key, exc)
            return {}

    # ------------------------------------------------------------------ discovery
    def list_pairs(self, exchange: str, market_type: str, quote: Optional[str] = None) -> List[str]:
        quote = quote or self.settings.quote
        markets = self.load_markets(exchange, market_type)
        out: List[str] = []
        for symbol, m in markets.items():
            if m.get("quote") != quote:
                continue
            if not m.get("active", True):
                continue
            if market_type == "spot" and not m.get("spot"):
                continue
            if market_type == "swap":
                if not m.get("swap"):
                    continue
                if m.get("linear") is False:
                    continue
                settle = m.get("settle")
                if settle and settle != quote:
                    continue
            out.append(symbol)
        return sorted(set(out))

    def fetch_tickers(self, exchange: str, market_type: str) -> Dict[str, Dict[str, Any]]:
        ex = self.client(exchange, market_type)
        key = f"{exchange}:{market_type}"
        if ex is None:
            return {}
        try:
            tickers = ex.fetch_tickers()
            return tickers or {}
        except Exception as exc:
            self.last_errors[key] = f"fetch_tickers: {exc}"
            logger.warning("fetch_tickers failed for %s: %s", key, exc)
            return {}

    def top_symbols(self, exchange: str, market_type: str, limit: int = 40,
                    min_quote_volume: float = 0.0) -> List[Dict[str, Any]]:
        """Discover pairs dynamically and rank by 24h quote volume."""
        pairs = set(self.list_pairs(exchange, market_type))
        tickers = self.fetch_tickers(exchange, market_type)
        rows: List[Dict[str, Any]] = []
        for symbol, t in tickers.items():
            if symbol not in pairs:
                continue
            last_price = _to_float(t.get("last"))
            if last_price is None or last_price <= 0:
                continue
            quote_volume = t.get("quoteVolume")
            qv_value = _to_float(quote_volume)
            if qv_value is None:
                base_volume = _to_float(t.get("baseVolume"))
                if base_volume is None:
                    continue
                qv_value = base_volume * last_price
            if not math.isfinite(qv_value) or qv_value < 0 or qv_value < min_quote_volume:
                continue
            qv = qv_value
            rows.append(
                {
                    "symbol": symbol,
                    "exchange": exchange,
                    "market_type": market_type,
                    "price": last_price,
                    "change_24h": _to_float(t.get("percentage")),
                    "quote_volume_24h": qv,
                }
            )
        rows.sort(key=lambda r: r["quote_volume_24h"], reverse=True)
        return rows[:limit]

    # ------------------------------------------------------------------ OHLCV
    def fetch_ohlcv(self, exchange: str, market_type: str, symbol: str, timeframe: str,
                    limit: Optional[int] = None, drop_unclosed: bool = True) -> Optional[pd.DataFrame]:
        ex = self.client(exchange, market_type)
        key = f"{exchange}:{market_type}"
        if ex is None:
            return None
        limit = limit or self.settings.ohlcv_limit
        try:
            raw = ex.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
        except Exception as exc:
            self.last_errors[key] = f"fetch_ohlcv {symbol} {timeframe}: {exc}"
            logger.warning("ohlcv failed %s %s %s: %s", key, symbol, timeframe, exc)
            return None
        if not raw:
            return None
        df = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"])
        numeric_columns = ["ts", "open", "high", "low", "close", "volume"]
        for column in numeric_columns:
            df[column] = pd.to_numeric(df[column], errors="coerce")
        df = df.replace([float("inf"), float("-inf")], float("nan"))
        df = df.dropna(subset=numeric_columns)
        if df.empty:
            return None
        df = df.astype({"ts": "int64", "open": "float64", "high": "float64",
                        "low": "float64", "close": "float64", "volume": "float64"})
        valid = (
            (df["ts"] > 0)
            & (df[["open", "high", "low", "close"]] > 0).all(axis=1)
            & (df["volume"] >= 0)
            & (df["high"] >= df[["open", "low", "close"]].max(axis=1))
            & (df["low"] <= df[["open", "high", "close"]].min(axis=1))
        )
        df = df.loc[valid].sort_values("ts").drop_duplicates(subset=["ts"], keep="last").reset_index(drop=True)
        if df.empty:
            return None
        tf_ms = TIMEFRAME_MS.get(timeframe, 60_000)
        now_ms = int(time.time() * 1000)
        if drop_unclosed and int(df["ts"].iloc[-1]) + tf_ms > now_ms:
            df = df.iloc[:-1]
        if df.empty:
            return None
        df = df.sort_values("ts").reset_index(drop=True)
        df.index = pd.to_datetime(df["ts"], unit="ms", utc=True)
        return df

    # ------------------------------------------------------------------ extras
    def fetch_order_book(self, exchange: str, market_type: str, symbol: str, limit: int = 50) -> Optional[Dict[str, Any]]:
        ex = self.client(exchange, market_type)
        if ex is None:
            return None
        try:
            return ex.fetch_order_book(symbol, limit=limit)
        except Exception as exc:
            self.last_errors[f"{exchange}:{market_type}"] = f"order_book {symbol}: {exc}"
            return None

    def fetch_trades(self, exchange: str, market_type: str, symbol: str, limit: int = 500) -> Optional[List[Dict[str, Any]]]:
        ex = self.client(exchange, market_type)
        if ex is None:
            return None
        try:
            return ex.fetch_trades(symbol, limit=limit)
        except Exception as exc:
            self.last_errors[f"{exchange}:{market_type}"] = f"trades {symbol}: {exc}"
            return None

    def fetch_open_interest(self, exchange: str, market_type: str, symbol: str) -> Optional[Dict[str, Any]]:
        ex = self.client(exchange, market_type)
        if ex is None or not ex.has.get("fetchOpenInterest"):
            return None
        try:
            return ex.fetch_open_interest(symbol)
        except Exception:
            return None

    def fetch_open_interest_history(self, exchange: str, market_type: str, symbol: str,
                                    timeframe: str = "1h", limit: int = 25) -> Optional[List[Dict[str, Any]]]:
        ex = self.client(exchange, market_type)
        if ex is None or not ex.has.get("fetchOpenInterestHistory"):
            return None
        try:
            return ex.fetch_open_interest_history(symbol, timeframe=timeframe, limit=limit)
        except Exception:
            return None

    def fetch_funding_rate(self, exchange: str, market_type: str, symbol: str) -> Optional[Dict[str, Any]]:
        ex = self.client(exchange, market_type)
        if ex is None or not ex.has.get("fetchFundingRate"):
            return None
        try:
            return ex.fetch_funding_rate(symbol)
        except Exception:
            return None

    def fetch_long_short_ratio(self, exchange: str, market_type: str, symbol: str,
                               timeframe: str = "1h", limit: int = 24) -> Optional[List[Dict[str, Any]]]:
        ex = self.client(exchange, market_type)
        if ex is None:
            return None
        fn = getattr(ex, "fetch_long_short_ratio_history", None)
        if fn is None:
            return None
        try:
            return fn(symbol, timeframe=timeframe, limit=limit)
        except Exception:
            return None

    def fetch_btc_ohlcv(self, timeframe: str = "1h", limit: int = 300) -> Optional[pd.DataFrame]:
        """Fetch BTC reference candles, preferring BingX before fallback venues."""
        candidates = [
            ("bingx", "spot", "BTC/USDT"),
            ("bingx", "swap", "BTC/USDT:USDT"),
            ("binance", "spot", "BTC/USDT"),
            ("bybit", "spot", "BTC/USDT"),
            ("okx", "spot", "BTC/USDT"),
            ("kraken", "spot", "BTC/USDT"),
            ("coinbase", "spot", "BTC/USD"),
        ]
        for exchange, market_type, symbol in candidates:
            if f"{exchange}:{market_type}" not in self.clients:
                continue
            df = self.fetch_ohlcv(exchange, market_type, symbol, timeframe, limit)
            if df is not None and len(df) > 50:
                return df
        return None


def _to_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        f = float(value)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None
