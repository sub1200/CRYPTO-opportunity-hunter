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
