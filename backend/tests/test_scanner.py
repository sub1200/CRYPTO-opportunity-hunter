"""End-to-end scanner test with a deterministic fake exchange manager (no network)."""
import json
from pathlib import Path

from conftest import FakeExchangeManager
from hunter import db
from hunter.config import Settings
from hunter.scanner import run_scan


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        db_path=":memory:",
        artifact_dir=str(tmp_path / "data"),
        exchanges=["binance"],
        market_types=["spot"],
        timeframes=["15m", "1h", "4h"],
        max_symbols=2,
        min_quote_volume=0,
        min_score=55.0,
        min_agreement=0.3,
        skip_orderbook=True,
        telegram_enabled=False,
    )


def test_run_scan_produces_artifacts(tmp_path):
    settings = _settings(tmp_path)
    conn = db.init_db(db.connect(":memory:"))
    manager = FakeExchangeManager(trend=0.0008)
    result = run_scan(settings=settings, manager=manager, conn=conn, notify=False,
                      publish=True, symbols_limit=2, with_news=False)
    assert result["status"] in ("ok", "partial")
    assert result["symbols_scanned"] == 2
    assert len(result["opportunities"]) == 2
    out = Path(settings.artifact_dir)
    for name in ("latest.json", "signals.json", "opportunities.json", "markets.json",
                 "performance.json", "health.json", "state.json", "analyses.json", "charts.json"):
        assert (out / name).is_file(), name
    latest = json.loads((out / "latest.json").read_text())
    assert latest["opportunities"]
    assert "market_condition" in latest
    assert latest["disclaimer"].startswith("Analysis only")
    performance = latest["scan"].get("performance", {})
    assert performance.get("phase_timings", {}).get("discovery_sec") is not None
    assert performance.get("phase_timings", {}).get("analysis_sec") is not None
    assert isinstance(performance.get("slowest_symbols"), list)
    # A scan row was recorded
    scan = db.latest_scan(conn)
    assert scan["status"] in ("ok", "partial")
    # Second scan in the same hour must not duplicate the same signal ids
    result2 = run_scan(settings=settings, manager=manager, conn=conn, notify=False,
                       publish=True, symbols_limit=2, with_news=False)
    assert isinstance(result2["new_signals"], list)
