"""Live integration tests against real public exchange data.

Skipped by default (CI stays deterministic). Run with:
  RUN_LIVE_TESTS=1 python -m pytest tests/test_live_integration.py -v
"""
import os

import pytest

from hunter.config import Settings
from hunter.engine import analyze_symbol
from hunter.exchanges import ExchangeManager

RUN_LIVE = os.getenv("RUN_LIVE_TESTS", "0") == "1"
pytestmark = pytest.mark.skipif(not RUN_LIVE, reason="set RUN_LIVE_TESTS=1 to run live market tests")


def test_live_ohlcv_fetch_binance():
    settings = Settings(db_path=":memory:", exchanges=["binance"], market_types=["spot"],
                        timeframes=["15m", "1h", "4h"], min_score=60.0)
    manager = ExchangeManager(settings)
    df = manager.fetch_ohlcv("binance", "spot", "BTC/USDT", "1h", limit=200)
    assert df is not None
    assert len(df) >= 150
    assert list(df.columns)[:6] == ["ts", "open", "high", "low", "close", "volume"]
    assert (df["high"] >= df["low"]).all()


def test_live_analysis_pipeline_on_real_data():
    settings = Settings(db_path=":memory:", exchanges=["binance"], market_types=["spot"],
                        timeframes=["15m", "1h", "4h"], min_score=60.0, min_agreement=0.3,
                        skip_orderbook=True)
    manager = ExchangeManager(settings)
    result = analyze_symbol(manager, "binance", "spot", "BTC/USDT", settings=settings, collect_extras=False)
    assert "error" not in result
    assert result["score"] >= 0
    assert result["price"] > 0
    assert set(result["timeframes"].keys()) == {"15m", "1h", "4h"}
    assert result["score_breakdown"]["components"]
    assert result["generated_at"]


@pytest.mark.parametrize(
    ("market_type", "symbol"),
    [
        ("spot", "BTC/USDT"),
        ("swap", "BTC/USDT:USDT"),
    ],
)
def test_live_bingx_ohlcv_fetch(market_type, symbol):
    settings = Settings(
        db_path=":memory:",
        exchanges=["bingx"],
        market_types=[market_type],
        timeframes=["15m", "1h", "4h"],
        min_score=60.0,
        skip_orderbook=True,
    )
    manager = ExchangeManager(settings)
    df = manager.fetch_ohlcv("bingx", market_type, symbol, "1h", limit=200)
    assert df is not None
    assert len(df) >= 100
    assert list(df.columns)[:6] == ["ts", "open", "high", "low", "close", "volume"]
    assert (df["high"] >= df["low"]).all()
