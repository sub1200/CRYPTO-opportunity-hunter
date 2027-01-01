"""Configuration for Crypto Opportunity Hunter AI.

All settings come from environment variables (and an optional .env file at the
repository root). Nothing here requires paid services or exchange trading keys.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, List

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

ALL_TIMEFRAMES = ["5m", "15m", "30m", "1h", "2h", "4h"]
SUPPORTED_EXCHANGES = [
    "bingx",
    "binance",
    "bybit",
    "okx",
    "kucoin",
    "gate",
    "bitget",
    "kraken",
    "coinbase",
]

DEFAULT_WEIGHTS: Dict[str, float] = {
    "volume_liquidity": 20,
    "market_structure": 20,
    "technicals": 15,
    "derivatives": 15,
    "multi_timeframe": 15,
    "market_regime": 10,
    "data_quality": 5,
}

DEFAULT_TF_WEIGHTS: Dict[str, float] = {
    "5m": 0.5,
    "15m": 0.75,
    "30m": 1.0,
    "1h": 1.25,
    "2h": 1.5,
    "4h": 2.0,
}

# Holding-period guidance per dominant timeframe (minutes shown as a range string key)
HOLDING_PERIODS = {
    "5m": "30-90 minutes",
    "15m": "1-3 hours",
    "30m": "2-6 hours",
    "1h": "4-12 hours",
    "2h": "8-24 hours",
    "4h": "1-4 days",
}

SCORE_CATEGORIES = [
    (90, "Exceptional"),
    (80, "Very Strong"),
    (70, "Strong"),
    (60, "Moderate"),
    (0, "No actionable signal"),
]


def _load_dotenv(path: Path) -> None:
    """Tiny .env loader (no dependency). Does not override real environment vars."""
    if not path.is_file():
        return
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_list(value: str | None, default: List[str]) -> List[str]:
    if not value:
        return list(default)
    return [v.strip() for v in value.split(",") if v.strip()]


def _load_weights_file() -> dict:
    candidates = [
        BACKEND_DIR / "config" / "weights.json",
        REPO_ROOT / "config" / "weights.json",
    ]
    for path in candidates:
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
    return {}


@dataclass
class Settings:
    # --- storage ---
    db_path: str = ""
    artifact_dir: str = ""
    # --- exchanges ---
    exchanges: List[str] = field(default_factory=lambda: ["bingx"])
    quote: str = "USDT"
    market_types: List[str] = field(default_factory=lambda: ["spot", "swap"])
    # --- scanner ---
    max_symbols: int = 40
    analysis_workers: int = 4
    min_quote_volume: float = 5_000_000
    min_score: float = 65.0
    signal_ttl_hours: float = 48.0
    min_agreement: float = 0.5
    timeframes: List[str] = field(default_factory=lambda: list(ALL_TIMEFRAMES))
    skip_orderbook: bool = False
    ohlcv_limit: int = 300
    # --- backtest ---
    fee_bps: float = 5.0
    slippage_bps: float = 3.0
    funding_bps_per_8h: float = 1.0
    # --- API ---
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    rate_limit_per_min: int = 120
    # --- telegram ---
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_enabled: bool = False
    # --- scoring ---
    weights: Dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    tf_weights: Dict[str, float] = field(default_factory=lambda: dict(DEFAULT_TF_WEIGHTS))
    rr_targets: List[float] = field(default_factory=lambda: [1.5, 2.5, 4.0])
    backtest_warmup_bars: int = 120
    # --- misc ---
    http_timeout: float = 15.0

    def weight(self, key: str) -> float:
        return float(self.weights.get(key, DEFAULT_WEIGHTS.get(key, 0)))

    def tf_weight(self, tf: str) -> float:
        return float(self.tf_weights.get(tf, DEFAULT_TF_WEIGHTS.get(tf, 1.0)))


def build_settings(env: Dict[str, str] | None = None) -> Settings:
    _load_dotenv(REPO_ROOT / ".env")
    env = env if env is not None else dict(os.environ)
    wfile = _load_weights_file()

    db_path = env.get("HUNTER_DB_PATH") or str(BACKEND_DIR / "data" / "hunter.sqlite")
    artifact_dir = env.get("HUNTER_ARTIFACT_DIR") or str(REPO_ROOT / "docs" / "data")

    s = Settings(
        db_path=db_path,
        artifact_dir=artifact_dir,
        exchanges=_as_list(env.get("HUNTER_EXCHANGES"), ["bingx"]),
        quote=env.get("HUNTER_QUOTE", "USDT"),
        market_types=_as_list(env.get("HUNTER_MARKET_TYPES"), ["spot", "swap"]),
        max_symbols=int(env.get("HUNTER_MAX_SYMBOLS", "40")),
        analysis_workers=max(1, min(16, int(env.get("HUNTER_ANALYSIS_WORKERS", "4")))),
        min_quote_volume=float(env.get("HUNTER_MIN_QUOTE_VOLUME", "5000000")),
        min_score=float(env.get("HUNTER_MIN_SCORE", "65")),
        signal_ttl_hours=float(env.get("HUNTER_SIGNAL_TTL_HOURS", "48")),
        min_agreement=float(env.get("HUNTER_MIN_AGREEMENT", "0.5")),
        timeframes=_as_list(env.get("HUNTER_TIMEFRAMES"), list(ALL_TIMEFRAMES)),
        skip_orderbook=_as_bool(env.get("HUNTER_SKIP_ORDERBOOK"), False),
        fee_bps=float(env.get("HUNTER_FEE_BPS", "5")),
        slippage_bps=float(env.get("HUNTER_SLIPPAGE_BPS", "3")),
        funding_bps_per_8h=float(env.get("HUNTER_FUNDING_BPS_PER_8H", "1")),
        api_host=env.get("HUNTER_API_HOST", "127.0.0.1"),
        api_port=int(env.get("HUNTER_API_PORT", "8000")),
        rate_limit_per_min=int(env.get("HUNTER_RATE_LIMIT_PER_MIN", "120")),
        telegram_bot_token=env.get("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_chat_id=env.get("TELEGRAM_CHAT_ID", "").strip(),
        telegram_enabled=_as_bool(env.get("TELEGRAM_ENABLED"), False),
    )
    if isinstance(wfile.get("weights"), dict):
        s.weights.update({k: float(v) for k, v in wfile["weights"].items()})
    if isinstance(wfile.get("timeframe_weights"), dict):
        s.tf_weights.update({k: float(v) for k, v in wfile["timeframe_weights"].items()})
    if isinstance(wfile.get("rr_targets"), list) and len(wfile["rr_targets"]) == 3:
        s.rr_targets = [float(x) for x in wfile["rr_targets"]]
    return s


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return build_settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()


def score_category(score: float) -> str:
    for threshold, label in SCORE_CATEGORIES:
        if score >= threshold:
            return label
    return "No actionable signal"
