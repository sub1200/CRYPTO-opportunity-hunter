from hunter.config import Settings
from hunter.exchanges import ExchangeManager, _to_float


class FakeExchange:
    def fetch_ohlcv(self, symbol, timeframe, limit):
        return [
            [1_000, 10, 12, 9, 11, 100],
            [2_000, 11, 13, 10, 12, 100],
            [2_000, 11, 13, 10, 12, 100],  # duplicate timestamp
            [3_000, 11, 10, 12, 11, 100],  # impossible high/low range
            [4_000, 0, 1, -1, 0.5, 100],   # non-positive prices
            [5_000, 10, 12, 9, 11, float("inf")],
        ]


def test_ohlcv_drops_invalid_rows_and_duplicate_timestamps(monkeypatch):
    manager = ExchangeManager(Settings(exchanges=[], market_types=["spot"]))
    monkeypatch.setattr(manager, "client", lambda exchange, market_type: FakeExchange())

    result = manager.fetch_ohlcv(
        "fake", "spot", "TEST/USDT", "1h", drop_unclosed=False
    )

    assert result is not None
    assert result["ts"].tolist() == [1_000, 2_000]
    assert result["ts"].is_unique
    assert (result["high"] >= result["low"]).all()


def test_float_conversion_rejects_non_finite_values():
    assert _to_float(float("inf")) is None
    assert _to_float(float("-inf")) is None
    assert _to_float(float("nan")) is None
    assert _to_float("12.5") == 12.5


def test_top_symbols_handles_malformed_quote_volume(monkeypatch):
    manager = ExchangeManager(Settings(exchanges=[], market_types=["spot"]))
    monkeypatch.setattr(manager, "list_pairs", lambda exchange, market_type: ["GOOD/USDT", "BAD/USDT", "BADPRICE/USDT"])
    monkeypatch.setattr(manager, "fetch_tickers", lambda exchange, market_type: {
        "GOOD/USDT": {"quoteVolume": None, "baseVolume": "2", "last": "5"},
        "BAD/USDT": {"quoteVolume": float("inf"), "baseVolume": "nan", "last": "5"},
        "BADPRICE/USDT": {"quoteVolume": "1000", "baseVolume": "10", "last": float("inf")},
    })

    rows = manager.top_symbols("fake", "spot", limit=10, min_quote_volume=0)

    assert [row["symbol"] for row in rows] == ["GOOD/USDT"]
    assert rows[0]["quote_volume_24h"] == 10.0

def test_bingx_is_first_btc_regime_reference(monkeypatch):
    import pandas as pd

    manager = ExchangeManager(Settings(exchanges=["bingx"], market_types=["spot", "swap"]))
    expected = pd.DataFrame({"close": [1.0] * 51})
    calls = []

    def fake_fetch(exchange, market_type, symbol, timeframe, limit):
        calls.append((exchange, market_type, symbol))
        return expected

    monkeypatch.setattr(manager, "fetch_ohlcv", fake_fetch)
    result = manager.fetch_btc_ohlcv()

    assert result is expected
    assert calls == [("bingx", "spot", "BTC/USDT")]


def test_bingx_btc_swap_is_fallback_when_spot_unavailable(monkeypatch):
    import pandas as pd

    manager = ExchangeManager(Settings(exchanges=["bingx"], market_types=["spot", "swap"]))
    expected = pd.DataFrame({"close": [1.0] * 51})
    calls = []

    def fake_fetch(exchange, market_type, symbol, timeframe, limit):
        calls.append((exchange, market_type, symbol))
        return expected if market_type == "swap" else None

    monkeypatch.setattr(manager, "fetch_ohlcv", fake_fetch)
    result = manager.fetch_btc_ohlcv()

    assert result is expected
    assert calls == [
        ("bingx", "spot", "BTC/USDT"),
        ("bingx", "swap", "BTC/USDT:USDT"),
    ]
