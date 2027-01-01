"""Regression tests for paper-trade lifecycle and statistics."""
from hunter.db import connect, init_db, upsert_paper_trade
from hunter.paper import open_from_signal, paper_stats, update_open_trades


def _conn():
    conn = connect(':memory:')
    return init_db(conn)


def _signal(signal_id="sig-long", direction="LONG"):
    if direction == "LONG":
        plan = {"entry_low": 99.0, "entry_high": 101.0, "stop_loss": 95.0,
                "tp1": 105.0, "tp2": 110.0, "tp3": 115.0}
    else:
        plan = {"entry_low": 99.0, "entry_high": 101.0, "stop_loss": 105.0,
                "tp1": 95.0, "tp2": 90.0, "tp3": 85.0}
    return {"id": signal_id, "symbol": "BTC/USDT", "exchange": "bingx",
            "direction": direction, "plan": plan, "opportunity_score": 75, "state": "CONFIRMED"}


def test_pending_trade_expires_when_price_runs_away_long():
    conn = _conn()
    open_from_signal(conn, _signal())
    events = update_open_trades(conn, {"bingx:BTC/USDT": 96.0})
    trade = conn.execute("SELECT status, pnl_pct FROM paper_trades").fetchone()
    assert events[0]["event"] == "expired"
    assert trade["status"] == "EXPIRED"
    assert trade["pnl_pct"] == 0.0


def test_pending_short_trade_expires_when_price_runs_away():
    conn = _conn()
    open_from_signal(conn, _signal(direction="SHORT"))
    events = update_open_trades(conn, {"BTC/USDT": 104.0})
    assert events[0]["event"] == "expired"
    assert conn.execute("SELECT status FROM paper_trades").fetchone()["status"] == "EXPIRED"


def test_pending_trade_enters_only_inside_entry_zone():
    conn = _conn()
    open_from_signal(conn, _signal())
    events = update_open_trades(conn, {"bingx:BTC/USDT": 100.0})
    trade = conn.execute("SELECT status, entry_price FROM paper_trades").fetchone()
    assert events[0]["event"] == "entry_reached"
    assert trade["status"] == "OPEN"
    assert trade["entry_price"] == 100.0


def test_paper_stats_include_profit_factor_expectancy_and_drawdown():
    conn = _conn()
    for trade_id, pnl, status in [
        ("win-1", 10.0, "TP3"),
        ("loss-1", -5.0, "SL"),
        ("win-2", 5.0, "TP3"),
    ]:
        upsert_paper_trade(conn, {
            "id": trade_id, "signal_id": trade_id, "symbol": "BTC/USDT",
            "exchange": "bingx", "direction": "LONG", "status": status,
            "opened_at": f"2027-01-0{1 if trade_id == 'win-1' else 2}T00:00:00Z",
            "closed_at": f"2027-01-0{1 if trade_id == 'win-1' else 2}T01:00:00Z",
            "pnl_pct": pnl,
        })
    stats = paper_stats(conn)
    assert stats["closed_trades"] == 3
    assert stats["win_rate"] == 0.6667
    assert stats["profit_factor"] == 3.0
    assert stats["expectancy_pct"] == 3.333
    assert stats["max_drawdown_pct"] > 0
