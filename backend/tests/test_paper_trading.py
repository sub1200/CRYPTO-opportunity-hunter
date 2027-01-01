"""Regression tests for paper-trade lifecycle and statistics."""
from hunter.db import connect, init_db, upsert_paper_trade
from hunter.paper import open_from_signal, paper_stats, update_open_trades
import pytest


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
    assert 100.0 < trade["entry_price"] < 100.1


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



def _open_long_trade(conn, signal_id="partial-long"):
    open_from_signal(conn, _signal(signal_id=signal_id))
    update_open_trades(conn, {"BTC/USDT": 100.0})


def test_targets_realize_weighted_partial_exits_and_apply_costs():
    import json
    conn = _conn()
    _open_long_trade(conn)
    first = update_open_trades(conn, {"BTC/USDT": 106.0})
    row = conn.execute("SELECT * FROM paper_trades").fetchone()
    assert first[0]["event"] == "tp1"
    assert row["status"] == "TP1"
    assert row["remaining_pct"] == pytest.approx(60.0)
    assert row["pnl_pct"] is None
    assert row["realized_pnl_pct"] > 0
    exits = json.loads(row["exits_json"])
    assert exits[0]["reason"] == "TP1"
    assert exits[0]["fraction_pct"] == pytest.approx(40.0)

    update_open_trades(conn, {"BTC/USDT": 111.0})
    row = conn.execute("SELECT * FROM paper_trades").fetchone()
    assert row["status"] == "TP2"
    assert row["remaining_pct"] == pytest.approx(30.0)

    final = update_open_trades(conn, {"BTC/USDT": 116.0})
    row = conn.execute("SELECT * FROM paper_trades").fetchone()
    assert final[0]["event"] == "tp3"
    assert row["status"] == "TP3"
    assert row["remaining_pct"] == 0.0
    assert row["pnl_pct"] == pytest.approx(row["realized_pnl_pct"], abs=1e-4)
    assert len(json.loads(row["exits_json"])) == 3

def test_price_jump_processes_all_targets_in_order():
    conn = _conn()
    _open_long_trade(conn, "jump-long")
    events = update_open_trades(conn, {"BTC/USDT": 120.0})
    assert [event["event"] for event in events] == ["tp1", "tp2", "tp3"]
    row = conn.execute("SELECT status, pnl_pct FROM paper_trades").fetchone()
    assert row["status"] == "TP3"
    assert row["pnl_pct"] is not None


def test_stop_after_tp1_closes_only_remaining_fraction():
    import json
    conn = _conn()
    _open_long_trade(conn, "partial-stop")
    update_open_trades(conn, {"BTC/USDT": 106.0})
    update_open_trades(conn, {"BTC/USDT": 94.0})
    row = conn.execute("SELECT * FROM paper_trades").fetchone()
    exits = json.loads(row["exits_json"])
    assert row["status"] == "SL"
    assert row["remaining_pct"] == 0.0
    assert [item["reason"] for item in exits] == ["TP1", "SL"]
    assert exits[-1]["fraction_pct"] == pytest.approx(60.0)
    assert row["pnl_pct"] == pytest.approx(row["realized_pnl_pct"], abs=1e-4)

def test_paper_stats_include_more_than_200_historical_trades():
    conn = _conn()
    for i in range(205):
        upsert_paper_trade(conn, {
            "id": f"history-{i}", "signal_id": f"history-{i}", "symbol": "BTC/USDT",
            "exchange": "bingx", "direction": "LONG", "status": "TP3",
            "opened_at": f"2027-01-{(i % 28) + 1:02d}T00:00:00Z",
            "closed_at": f"2027-01-{(i % 28) + 1:02d}T01:00:00Z", "pnl_pct": 1.0,
        })
    stats = paper_stats(conn)
    assert stats["total_trades"] == 205
    assert stats["closed_trades"] == 205


def test_init_db_migrates_existing_paper_trade_table():
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE paper_trades (
        id TEXT PRIMARY KEY, signal_id TEXT NOT NULL, symbol TEXT NOT NULL,
        exchange TEXT NOT NULL, direction TEXT NOT NULL, entry_low REAL, entry_high REAL,
        entry_price REAL, stop_loss REAL, tp1 REAL, tp2 REAL, tp3 REAL, opened_at TEXT,
        closed_at TEXT, status TEXT NOT NULL DEFAULT 'PENDING', exit_price REAL,
        pnl_pct REAL, notes TEXT
    )""")
    init_db(conn)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(paper_trades)")}
    assert {"remaining_pct", "realized_pnl_pct", "exits_json"} <= columns



def test_partial_take_profits_reduce_position_and_weight_returns():
    import json
    conn = _conn()
    open_from_signal(conn, _signal())
    update_open_trades(conn, {"BTC/USDT": 100.0})
    events = update_open_trades(conn, {"BTC/USDT": 111.0})
    row = conn.execute("SELECT status, remaining_pct, realized_pnl_pct, exits_json FROM paper_trades").fetchone()
    assert [event["event"] for event in events] == ["tp1", "tp2"]
    assert row["status"] == "TP2" and row["remaining_pct"] == 30.0
    assert row["realized_pnl_pct"] > 0
    assert len(json.loads(row["exits_json"])) == 2


def test_tp3_closes_remaining_position_and_persists_weighted_pnl():
    import json
    conn = _conn()
    open_from_signal(conn, _signal())
    update_open_trades(conn, {"BTC/USDT": 100.0})
    update_open_trades(conn, {"BTC/USDT": 111.0})
    events = update_open_trades(conn, {"BTC/USDT": 116.0})
    row = conn.execute("SELECT status, remaining_pct, pnl_pct, exits_json FROM paper_trades").fetchone()
    assert events[0]["event"] == "tp3"
    assert row["status"] == "TP3" and row["remaining_pct"] == 0.0
    assert row["pnl_pct"] > 0 and len(json.loads(row["exits_json"])) == 3


def test_stop_loss_closes_only_remaining_fraction_after_partial_targets():
    import json
    conn = _conn()
    open_from_signal(conn, _signal())
    update_open_trades(conn, {"BTC/USDT": 100.0})
    update_open_trades(conn, {"BTC/USDT": 106.0})
    update_open_trades(conn, {"BTC/USDT": 94.0})
    row = conn.execute("SELECT status, remaining_pct, pnl_pct, exits_json FROM paper_trades").fetchone()
    exits = json.loads(row["exits_json"])
    assert row["status"] == "SL" and row["remaining_pct"] == 0.0
    assert exits[-1]["reason"] == "SL" and exits[-1]["fraction_pct"] == 60.0


def test_short_partial_exits_use_correct_direction():
    conn = _conn()
    open_from_signal(conn, _signal(direction="SHORT"))
    update_open_trades(conn, {"BTC/USDT": 100.0})
    events = update_open_trades(conn, {"BTC/USDT": 89.0})
    row = conn.execute("SELECT status, remaining_pct, realized_pnl_pct FROM paper_trades").fetchone()
    assert [event["event"] for event in events] == ["tp1", "tp2"]
    assert row["status"] == "TP2" and row["remaining_pct"] == 30.0
    assert row["realized_pnl_pct"] > 0


def test_paper_trade_migration_adds_partial_exit_columns():
    conn = _conn()
    names = {row["name"] for row in conn.execute("PRAGMA table_info(paper_trades)")}
    assert {"remaining_pct", "realized_pnl_pct", "exits_json"} <= names


def test_paper_stats_include_all_history_beyond_recent_200():
    conn = _conn()
    for i in range(205):
        upsert_paper_trade(conn, {
            "id": f"closed-{i}", "signal_id": f"closed-{i}", "symbol": "BTC/USDT",
            "exchange": "bingx", "direction": "LONG", "status": "TP3",
            "opened_at": f"2027-01-{(i % 28) + 1:02d}T00:00:00Z",
            "closed_at": f"2027-01-{(i % 28) + 1:02d}T01:00:00Z", "pnl_pct": 1.0,
        })
    assert paper_stats(conn)["closed_trades"] == 205
