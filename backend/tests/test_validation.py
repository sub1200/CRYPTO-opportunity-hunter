"""Data validation, persistence round-trip and paper trading tests."""
from hunter import db
from hunter.api import _normalise_symbol
from hunter.config import Settings
from hunter.models import SignalDocument
from hunter.paper import open_from_signal, paper_stats, update_open_trades
from hunter.signals import build_trade_plan


def _doc(signal_id="sig001", direction="LONG", price=100.0):
    plan = build_trade_plan(direction, price, 2.0, {"support": price - 1.5}, Settings(db_path=":memory:"))
    return SignalDocument(
        id=signal_id,
        created_at="2026-01-01T00:00:00Z",
        symbol="BTC/USDT",
        exchange="binance",
        market_type="spot",
        direction=direction,
        state="EARLY",
        opportunity_score=70.0,
        category="Strong",
        confidence=60.0,
        price=price,
        plan=plan,
        holding_period="4-12 hours",
        timeframes_supported=["1h"],
    )


def test_normalise_symbol():
    assert _normalise_symbol("btcusdt", "USDT") == "BTC/USDT"
    assert _normalise_symbol("BTC/USDT", "USDT") == "BTC/USDT"
    assert _normalise_symbol("eth/usdt", "USDT") == "ETH/USDT"


def test_signal_roundtrip_and_filters():
    conn = db.init_db(db.connect(":memory:"))
    doc = _doc()
    db.save_signal(conn, doc)
    loaded = db.get_signal(conn, doc.id)
    assert loaded["symbol"] == "BTC/USDT"
    assert loaded["plan"]["stop_loss"] == doc.plan.stop_loss
    assert db.count_signals(conn, direction="LONG") == 1
    assert db.count_signals(conn, direction="SHORT") == 0
    assert len(db.list_signals(conn, min_score=60)) == 1
    assert len(db.list_signals(conn, min_score=80)) == 0
    db.update_signal_status(conn, doc.id, "TP1")
    assert db.get_signal(conn, doc.id)["status"] == "TP1"
    assert db.active_signals(conn) == []


def test_markets_kv_and_scan_rows():
    conn = db.init_db(db.connect(":memory:"))
    db.upsert_market(conn, {"symbol": "BTC/USDT", "exchange": "binance", "market_type": "spot",
                            "price": 100.0, "change_24h": 1.0, "quote_volume_24h": 5e8})
    db.upsert_market(conn, {"symbol": "BTC/USDT", "exchange": "binance", "market_type": "spot",
                            "price": 101.0, "change_24h": 1.2, "quote_volume_24h": 5.1e8})
    rows = db.list_markets(conn)
    assert len(rows) == 1 and rows[0]["price"] == 101.0
    db.set_kv(conn, "k", {"a": 1})
    assert db.get_kv(conn, "k") == {"a": 1}
    scan_id = db.start_scan(conn, "binance")
    db.finish_scan(conn, scan_id, "ok", 10, 3, 1, [], {"d": 1})
    latest = db.latest_scan(conn)
    assert latest["status"] == "ok" and latest["symbols_scanned"] == 10


def test_paper_trading_flow():
    conn = db.init_db(db.connect(":memory:"))
    doc = _doc()
    sig = doc.model_dump()
    trade = open_from_signal(conn, sig)
    assert trade is not None and trade["status"] == "PENDING"
    assert open_from_signal(conn, sig) is None  # no duplicates
    plan = sig["plan"]
    key = f"binance:{sig['symbol']}"
    # price inside zone -> OPEN
    events = update_open_trades(conn, {key: plan["entry_mid"]})
    assert any(e["event"] == "entry_reached" for e in events)
    # price at TP3 -> closed
    events = update_open_trades(conn, {key: plan["tp3"] + 1})
    assert any(e["event"] == "tp3" for e in events)
    stats = paper_stats(conn)
    assert stats["closed_trades"] == 1
    assert stats["wins"] == 1


def test_news_persistence():
    conn = db.init_db(db.connect(":memory:"))
    db.upsert_news(conn, {"id": "n1", "published_at": "2026-01-01T00:00:00Z", "source": "X",
                          "title": "BTC rally", "url": "https://e.com/1", "symbols": ["BTC"],
                          "classification": "confirmed", "sentiment": 0.5, "summary": "s"})
    items = db.list_news(conn, symbol="BTC")
    assert len(items) == 1 and items[0]["symbols"] == ["BTC"]
    assert db.list_news(conn, symbol="ETH") == []
