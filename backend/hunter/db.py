"""SQLite persistence helpers.

The schema is intentionally portable to PostgreSQL (see sql/schema.sql).
Every helper takes an explicit connection so tests can use `:memory:` DBs.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .config import BACKEND_DIR, get_settings
from .models import SignalDocument, utcnow_iso

SCHEMA_PATH = BACKEND_DIR / "sql" / "schema.sql"


def connect(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = db_path or get_settings().db_path
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    if path != ":memory:":
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError:
            pass
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(conn: Optional[sqlite3.Connection] = None) -> sqlite3.Connection:
    owned = conn is None
    conn = conn or connect()
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn.executescript(sql)
    _ensure_paper_trade_columns(conn)
    conn.commit()
    if owned:
        return conn
    return conn


def _ensure_paper_trade_columns(conn: sqlite3.Connection) -> None:
    """Add paper-trade accounting fields to databases created by older releases."""
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(paper_trades)")}
    additions = {
        "remaining_fraction": "REAL NOT NULL DEFAULT 1.0",
        "realized_pnl_pct": "REAL NOT NULL DEFAULT 0.0",
        "tp1_exit_price": "REAL",
        "tp2_exit_price": "REAL",
        "tp3_exit_price": "REAL",
        "fee_bps": "REAL NOT NULL DEFAULT 5.0",
        "slippage_bps": "REAL NOT NULL DEFAULT 3.0",
    }
    for name, declaration in additions.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE paper_trades ADD COLUMN {name} {declaration}")


# --------------------------------------------------------------------------- scans
def start_scan(conn: sqlite3.Connection, exchange: str) -> int:
    cur = conn.execute(
        "INSERT INTO scans (started_at, status, exchange) VALUES (?, 'running', ?)",
        (utcnow_iso(), exchange),
    )
    conn.commit()
    return int(cur.lastrowid)


def finish_scan(
    conn: sqlite3.Connection,
    scan_id: int,
    status: str,
    symbols: int,
    opportunities: int,
    signals_new: int,
    errors: Optional[List[str]] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> None:
    conn.execute(
        """UPDATE scans SET finished_at=?, status=?, symbols_scanned=?, opportunities=?,
           signals_new=?, errors=?, meta=? WHERE id=?""",
        (
            utcnow_iso(),
            status,
            symbols,
            opportunities,
            signals_new,
            json.dumps(errors or []),
            json.dumps(meta or {}),
            scan_id,
        ),
    )
    conn.commit()


def latest_scan(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM scans ORDER BY id DESC LIMIT 1").fetchone()
    return _scan_row(row) if row else None


def _scan_row(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    for key in ("errors", "meta"):
        try:
            d[key] = json.loads(d[key]) if d.get(key) else ([] if key == "errors" else {})
        except (json.JSONDecodeError, TypeError):
            d[key] = [] if key == "errors" else {}
    return d


# --------------------------------------------------------------------------- signals
def save_signal(conn: sqlite3.Connection, doc: SignalDocument) -> None:
    s = doc.plan
    conn.execute(
        """INSERT INTO signals (
              id, created_at, updated_at, symbol, exchange, market_type, direction, state, status,
              opportunity_score, confidence, price, entry_low, entry_high, stop_loss, tp1, tp2, tp3,
              risk_reward, atr, holding_period, timeframes_supported, data_freshness_sec, payload)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET
              updated_at=excluded.updated_at, state=excluded.state, status=excluded.status,
              opportunity_score=excluded.opportunity_score, confidence=excluded.confidence,
              price=excluded.price, payload=excluded.payload""",
        (
            doc.id,
            doc.created_at,
            doc.updated_at or utcnow_iso(),
            doc.symbol,
            doc.exchange,
            doc.market_type,
            doc.direction,
            doc.state,
            doc.status,
            doc.opportunity_score,
            doc.confidence,
            doc.price,
            s.entry_low,
            s.entry_high,
            s.stop_loss,
            s.tp1,
            s.tp2,
            s.tp3,
            s.risk_reward,
            s.atr,
            doc.holding_period,
            json.dumps(doc.timeframes_supported),
            doc.data_freshness_sec,
            doc.model_dump_json(),
        ),
    )
    conn.commit()


def get_signal(conn: sqlite3.Connection, signal_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT payload, status, state, updated_at FROM signals WHERE id=?", (signal_id,)
    ).fetchone()
    if not row:
        return None
    doc = json.loads(row["payload"])
    # Keep lifecycle columns authoritative even when only the columns were updated.
    doc["status"] = row["status"]
    doc["state"] = row["state"]
    doc["updated_at"] = row["updated_at"]
    return doc


def update_signal_status(conn: sqlite3.Connection, signal_id: str, status: str, state: Optional[str] = None) -> None:
    if state:
        conn.execute(
            "UPDATE signals SET status=?, state=?, updated_at=? WHERE id=?",
            (status, state, utcnow_iso(), signal_id),
        )
    else:
        conn.execute(
            "UPDATE signals SET status=?, updated_at=? WHERE id=?",
            (status, utcnow_iso(), signal_id),
        )
    conn.commit()


def list_signals(
    conn: sqlite3.Connection,
    direction: Optional[str] = None,
    status: Optional[str] = None,
    symbol: Optional[str] = None,
    min_score: Optional[float] = None,
    state: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    since: Optional[str] = None,
) -> List[Dict[str, Any]]:
    clauses: List[str] = []
    params: List[Any] = []
    if direction:
        clauses.append("direction=?")
        params.append(direction.upper())
    if status:
        clauses.append("status=?")
        params.append(status.upper())
    if state:
        clauses.append("state=?")
        params.append(state.upper())
    if symbol:
        clauses.append("symbol=?")
        params.append(symbol.upper())
    if min_score is not None:
        clauses.append("opportunity_score>=?")
        params.append(min_score)
    if since:
        clauses.append("created_at>=?")
        params.append(since)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM signals{where} ORDER BY created_at DESC, opportunity_score DESC LIMIT ? OFFSET ?",
        (*params, max(1, min(limit, 500)), max(0, offset)),
    ).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        try:
            d["timeframes_supported"] = json.loads(d.get("timeframes_supported") or "[]")
        except (json.JSONDecodeError, TypeError):
            d["timeframes_supported"] = []
        d.pop("payload", None)
        out.append(d)
    return out


def count_signals(conn: sqlite3.Connection, **filters: Any) -> int:
    clauses: List[str] = []
    params: List[Any] = []
    for key in ("direction", "status", "symbol", "state"):
        val = filters.get(key)
        if val:
            clauses.append(f"{key}=?")
            params.append(val.upper() if key != "symbol" else val.upper())
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    row = conn.execute(f"SELECT COUNT(*) AS c FROM signals{where}", params).fetchone()
    return int(row["c"])


def active_signals(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT payload FROM signals WHERE status='ACTIVE'").fetchall()
    return [json.loads(r["payload"]) for r in rows]


def find_active_signal(
    conn: sqlite3.Connection,
    exchange: str,
    market_type: str,
    symbol: str,
    direction: str,
    exclude_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    rows = conn.execute(
        """SELECT payload FROM signals
           WHERE status='ACTIVE' AND exchange=? AND market_type=? AND symbol=? AND direction=?
           ORDER BY created_at DESC LIMIT 5""",
        (exchange, market_type, symbol, direction.upper()),
    ).fetchall()
    for r in rows:
        try:
            doc = json.loads(r["payload"])
        except (json.JSONDecodeError, TypeError):
            continue
        if exclude_id and doc.get("id") == exclude_id:
            continue
        return doc
    return None


def latest_signals_by_symbol(conn: sqlite3.Connection, within_hours: int = 24) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM signals ORDER BY created_at DESC LIMIT 200"
    ).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------- analysis snapshots
def save_analysis(conn: sqlite3.Connection, symbol: str, exchange: str, market_type: str,
                  score: float, direction: str, payload: Dict[str, Any]) -> None:
    conn.execute(
        """INSERT INTO analysis_snapshots (created_at, symbol, exchange, market_type, score, direction, payload)
           VALUES (?,?,?,?,?,?,?)""",
        (utcnow_iso(), symbol, exchange, market_type, score, direction, json.dumps(payload)),
    )
    conn.commit()


def latest_analysis(conn: sqlite3.Connection, symbol: str, exchange: Optional[str] = None) -> Optional[Dict[str, Any]]:
    if exchange:
        row = conn.execute(
            "SELECT payload FROM analysis_snapshots WHERE symbol=? AND exchange=? ORDER BY id DESC LIMIT 1",
            (symbol.upper(), exchange.lower()),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT payload FROM analysis_snapshots WHERE symbol=? ORDER BY id DESC LIMIT 1",
            (symbol.upper(),),
        ).fetchone()
    return json.loads(row["payload"]) if row else None


# --------------------------------------------------------------------------- markets
def upsert_market(conn: sqlite3.Connection, row: Dict[str, Any]) -> None:
    conn.execute(
        """INSERT INTO markets (symbol, exchange, market_type, price, change_24h, quote_volume_24h, updated_at)
           VALUES (?,?,?,?,?,?,?)
           ON CONFLICT(symbol, exchange, market_type) DO UPDATE SET
             price=excluded.price, change_24h=excluded.change_24h,
             quote_volume_24h=excluded.quote_volume_24h, updated_at=excluded.updated_at""",
        (
            row["symbol"],
            row["exchange"],
            row["market_type"],
            row.get("price"),
            row.get("change_24h"),
            row.get("quote_volume_24h"),
            row.get("updated_at") or utcnow_iso(),
        ),
    )
    conn.commit()


def list_markets(conn: sqlite3.Connection, exchange: Optional[str] = None,
                 market_type: Optional[str] = None, limit: int = 100,
                 sort: str = "quote_volume_24h") -> List[Dict[str, Any]]:
    clauses: List[str] = []
    params: List[Any] = []
    if exchange:
        clauses.append("exchange=?")
        params.append(exchange)
    if market_type:
        clauses.append("market_type=?")
        params.append(market_type)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    safe_sort = sort if sort in {"quote_volume_24h", "change_24h", "price", "symbol"} else "quote_volume_24h"
    rows = conn.execute(
        f"SELECT * FROM markets{where} ORDER BY {safe_sort} DESC LIMIT ?",
        (*params, max(1, min(limit, 500))),
    ).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------- settings kv
def get_kv(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM settings_kv WHERE key=?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["value"])
    except (json.JSONDecodeError, TypeError):
        return default


def set_kv(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        """INSERT INTO settings_kv (key, value, updated_at) VALUES (?,?,?)
           ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at""",
        (key, json.dumps(value), utcnow_iso()),
    )
    conn.commit()


# --------------------------------------------------------------------------- notifications
def notification_exists(conn: sqlite3.Connection, dedup_key: str) -> bool:
    row = conn.execute("SELECT 1 FROM notifications WHERE dedup_key=?", (dedup_key,)).fetchone()
    return row is not None


def record_notification(conn: sqlite3.Connection, dedup_key: str, event: str,
                        signal_id: Optional[str], chat_id: Optional[str],
                        ok: bool, error: Optional[str] = None) -> None:
    conn.execute(
        """INSERT INTO notifications (dedup_key, signal_id, event, chat_id, sent_at, ok, error)
           VALUES (?,?,?,?,?,?,?)
           ON CONFLICT(dedup_key) DO UPDATE SET sent_at=excluded.sent_at, ok=excluded.ok, error=excluded.error""",
        (dedup_key, signal_id, event, chat_id, utcnow_iso(), 1 if ok else 0, error),
    )
    conn.commit()


# --------------------------------------------------------------------------- paper trades
def get_paper_trades(conn: sqlite3.Connection, status: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    if status:
        statuses = list(status)
        marks = ",".join("?" for _ in statuses)
        rows = conn.execute(f"SELECT * FROM paper_trades WHERE status IN ({marks})", statuses).fetchall()
    else:
        rows = conn.execute("SELECT * FROM paper_trades ORDER BY opened_at DESC").fetchall()
    return [dict(r) for r in rows]


def upsert_paper_trade(conn: sqlite3.Connection, trade: Dict[str, Any]) -> None:
    cols = ["id", "signal_id", "symbol", "exchange", "direction", "entry_low", "entry_high",
            "entry_price", "stop_loss", "tp1", "tp2", "tp3", "opened_at", "closed_at",
            "status", "exit_price", "pnl_pct", "notes", "remaining_fraction",
            "realized_pnl_pct", "tp1_exit_price", "tp2_exit_price", "tp3_exit_price",
            "fee_bps", "slippage_bps"]
    defaults = {"remaining_fraction": 1.0, "realized_pnl_pct": 0.0, "fee_bps": 5.0, "slippage_bps": 3.0}
    values = [trade.get(c) if trade.get(c) is not None else defaults.get(c) for c in cols]
    marks = ",".join("?" for _ in cols)
    updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "id")
    conn.execute(
        f"INSERT INTO paper_trades ({','.join(cols)}) VALUES ({marks}) "
        f"ON CONFLICT(id) DO UPDATE SET {updates}",
        values,
    )
    conn.commit()


# --------------------------------------------------------------------------- backtests
def save_backtest(conn: sqlite3.Connection, bt_id: str, symbol: str, exchange: str,
                  timeframe: str, params: Dict[str, Any], metrics: Dict[str, Any],
                  equity_curve: List[float]) -> None:
    conn.execute(
        """INSERT INTO backtests (id, created_at, symbol, exchange, timeframe, params, metrics, equity_curve)
           VALUES (?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET metrics=excluded.metrics, equity_curve=excluded.equity_curve""",
        (bt_id, utcnow_iso(), symbol, exchange, timeframe, json.dumps(params),
         json.dumps(metrics), json.dumps(equity_curve)),
    )
    conn.commit()


def latest_backtest(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM backtests ORDER BY created_at DESC LIMIT 1").fetchone()
    if not row:
        return None
    d = dict(row)
    for key in ("params", "metrics", "equity_curve"):
        try:
            d[key] = json.loads(d[key]) if d.get(key) else None
        except (json.JSONDecodeError, TypeError):
            d[key] = None
    return d


# --------------------------------------------------------------------------- news
def upsert_news(conn: sqlite3.Connection, item: Dict[str, Any]) -> None:
    conn.execute(
        """INSERT INTO news_items (id, published_at, source, title, url, symbols, classification,
                                   sentiment, summary, fetched_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET
             classification=excluded.classification, sentiment=excluded.sentiment,
             summary=excluded.summary, fetched_at=excluded.fetched_at""",
        (
            item["id"], item.get("published_at"), item.get("source"), item["title"], item["url"],
            json.dumps(item.get("symbols") or []), item.get("classification"),
            item.get("sentiment"), item.get("summary"), utcnow_iso(),
        ),
    )
    conn.commit()


def list_news(conn: sqlite3.Connection, symbol: Optional[str] = None, limit: int = 30) -> List[Dict[str, Any]]:
    rows = conn.execute("SELECT * FROM news_items ORDER BY published_at DESC LIMIT ?", (max(limit * 3, 50),)).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        try:
            d["symbols"] = json.loads(d.get("symbols") or "[]")
        except (json.JSONDecodeError, TypeError):
            d["symbols"] = []
        if symbol and symbol.upper() not in [s.upper() for s in d["symbols"]]:
            continue
        out.append(d)
    return out[:limit]
