"""Shared fixtures and synthetic candle helpers for tests."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hunter.config import Settings  # noqa: E402


def make_candles(
    n: int = 300,
    start_price: float = 100.0,
    trend: float = 0.0,
    noise: float = 0.004,
    volume_base: float = 1000.0,
    seed: int = 42,
    timeframe_ms: int = 3_600_000,
    volatile_last: bool = False,
) -> pd.DataFrame:
    """Generate deterministic synthetic OHLCV candles (for unit tests only)."""
    rng = np.random.default_rng(seed)
    rows = []
    price = start_price
    ts0 = 1_700_000_000_000
    for i in range(n):
        drift = trend
        shock = rng.normal(0.0, noise)
        if volatile_last and i == n - 1:
            shock += 0.03
        open_ = price
        close = max(0.01, price * (1.0 + drift + shock))
        high = max(open_, close) * (1.0 + abs(rng.normal(0.0, noise * 0.6)))
        low = min(open_, close) * (1.0 - abs(rng.normal(0.0, noise * 0.6)))
        volume = volume_base * (1.0 + abs(rng.normal(0.0, 0.3)))
        if volatile_last and i == n - 1:
            volume *= 4.0
        rows.append(
            {
                "ts": ts0 + i * timeframe_ms,
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "volume": volume,
            }
        )
        price = close
    df = pd.DataFrame(rows)
    df.index = pd.to_datetime(df["ts"], unit="ms", utc=True)
    return df


def make_uptrend_candles(n: int = 260) -> pd.DataFrame:
    """Steady uptrend with a clean pullback/swing pattern."""
    rng = np.random.default_rng(7)
    rows = []
    price = 100.0
    ts0 = 1_700_000_000_000
    for i in range(n):
        wave = 0.004 if i % 12 < 8 else -0.003
        close = price * (1.0 + wave + rng.normal(0.0, 0.0015) + 0.0008)
        open_ = price
        high = max(open_, close) * 1.002
        low = min(open_, close) * 0.998
        rows.append(
            {
                "ts": ts0 + i * 3_600_000,
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "volume": 1000.0 * (1.3 if i % 12 < 8 else 0.8),
            }
        )
        price = close
    df = pd.DataFrame(rows)
    df.index = pd.to_datetime(df["ts"], unit="ms", utc=True)
    return df


@pytest.fixture
def settings() -> Settings:
    return Settings(db_path=":memory:", telegram_enabled=False, skip_orderbook=True)


@pytest.fixture
def candles() -> pd.DataFrame:
    return make_candles(300)


class FakeExchangeManager:
    """Deterministic stand-in for ExchangeManager in API/scanner tests."""

    def __init__(self, trend: float = 0.0005):
        self.trend = trend
        self.exchanges = ["binance"]
        self.last_errors = {}
        self.frames = {}

    def configured_pairs(self):
        return [{"exchange": "binance", "market_type": "spot"}]

    def client(self, exchange, market_type):
        return None

    def _frame(self, symbol, timeframe):
        key = (symbol, timeframe)
        if key not in self.frames:
            seed = abs(hash((symbol, timeframe))) % 10000
            self.frames[key] = make_candles(300, trend=self.trend, seed=seed)
        return self.frames[key]

    def fetch_ohlcv(self, exchange, market_type, symbol, timeframe, limit=None, drop_unclosed=True):
        return self._frame(symbol, timeframe).copy()

    def fetch_tickers(self, exchange, market_type):
        return {
            "BTC/USDT": {"last": 100000.0, "percentage": 2.5, "quoteVolume": 2.5e9, "high": 101000.0, "low": 97000.0},
            "ETH/USDT": {"last": 3500.0, "percentage": -1.2, "quoteVolume": 1.2e9, "high": 3600.0, "low": 3450.0},
        }

    def top_symbols(self, exchange, market_type, limit=40, min_quote_volume=0.0):
        return [
            {"symbol": "BTC/USDT", "exchange": exchange, "market_type": market_type, "price": 100000.0,
             "change_24h": 2.5, "quote_volume_24h": 2.5e9},
            {"symbol": "ETH/USDT", "exchange": exchange, "market_type": market_type, "price": 3500.0,
             "change_24h": -1.2, "quote_volume_24h": 1.2e9},
        ][:limit]

    def list_pairs(self, exchange, market_type, quote=None):
        return ["BTC/USDT", "ETH/USDT"]

    def fetch_order_book(self, exchange, market_type, symbol, limit=50):
        return None

    def fetch_trades(self, exchange, market_type, symbol, limit=500):
        return None

    def fetch_open_interest(self, exchange, market_type, symbol):
        return None

    def fetch_open_interest_history(self, exchange, market_type, symbol, timeframe="1h", limit=25):
        return None

    def fetch_funding_rate(self, exchange, market_type, symbol):
        return None

    def fetch_long_short_ratio(self, exchange, market_type, symbol, timeframe="1h", limit=24):
        return None

    def fetch_btc_ohlcv(self, timeframe="1h", limit=300):
        return self._frame("BTC/USDT", timeframe).copy()
