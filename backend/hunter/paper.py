"""Paper trading: forward-testing signals without real funds."""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Dict, List, Optional

from .db import get_paper_trades, upsert_paper_trade
from .models import utcnow_iso

PAPER_FEE_BPS = 5.0
PAPER_SLIPPAGE_BPS = 5.0
TP_FRACTIONS = (("TP1", 0.40), ("TP2", 0.30), ("TP3", 0.30))
CLOSED_STATUSES = ("SL", "TP3", "INVALIDATED", "EXPIRED")
OPEN_STATUSES = ("PENDING", "OPEN", "TP1", "TP2")


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError):
        return default


def _slipped_price(price: float, direction: str, is_entry: bool) -> float:
    adverse = PAPER_SLIPPAGE_BPS / 10000.0
    is_buy = (direction == "LONG") == is_entry
    return price * (1.0 + adverse if is_buy else 1.0 - adverse)


def _trade_defaults(trade: Dict[str, Any]) -> Dict[str, Any]:
    trade.setdefault("remaining_pct", 100.0)
    trade.setdefault("realized_pnl_pct", 0.0)
    trade.setdefault("exits_json", "[]")
    return trade


def open_from_signal(conn: sqlite3.Connection, signal: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    trade_id = "pt_" + signal["id"]
    if conn.execute("SELECT 1 FROM paper_trades WHERE id=?", (trade_id,)).fetchone():
        return None
    plan = signal["plan"]
    trade = {
        "id": trade_id, "signal_id": signal["id"], "symbol": signal["symbol"],
        "exchange": signal["exchange"], "direction": signal["direction"],
        "entry_low": plan["entry_low"], "entry_high": plan["entry_high"],
        "entry_price": None, "stop_loss": plan["stop_loss"], "tp1": plan["tp1"],
        "tp2": plan["tp2"], "tp3": plan["tp3"], "opened_at": utcnow_iso(),
        "closed_at": None, "status": "PENDING", "exit_price": None, "pnl_pct": None,
        "remaining_pct": 100.0, "realized_pnl_pct": 0.0, "exits_json": "[]",
        "notes": f"score={signal.get('opportunity_score')} state={signal.get('state')}",
    }
    upsert_paper_trade(conn, trade)
    return trade


def _pending_setup_expired(trade: Dict[str, Any], price: float) -> bool:
    low, high, stop = float(trade["entry_low"]), float(trade["entry_high"]), float(trade["stop_loss"])
    risk_distance = abs((low + high) / 2.0 - stop)
    if risk_distance <= 0:
        return False
    buffer = risk_distance * 0.5
    return price < low - buffer if trade["direction"] == "LONG" else price > high + buffer


def _record_exit(trade: Dict[str, Any], market_price: float, fraction: float, reason: str) -> None:
    direction = trade["direction"]
    entry = float(trade["entry_price"])
    fill = _slipped_price(market_price, direction, is_entry=False)
    sign = 1.0 if direction == "LONG" else -1.0
    gross_pct = sign * (fill / entry - 1.0) * 100.0
    contribution = gross_pct * fraction - (PAPER_FEE_BPS / 100.0) * fraction
    trade["realized_pnl_pct"] = round(float(trade.get("realized_pnl_pct") or 0.0) + contribution, 8)
    trade["remaining_pct"] = round(max(0.0, float(trade.get("remaining_pct", 100.0)) - fraction * 100.0), 8)
    try:
        exits = json.loads(trade.get("exits_json") or "[]")
    except (TypeError, json.JSONDecodeError):
        exits = []
    exits.append({
        "reason": reason, "market_price": market_price, "fill_price": round(fill, 12),
        "fraction_pct": round(fraction * 100.0, 4), "gross_return_pct": round(gross_pct, 6),
        "net_contribution_pct": round(contribution, 6), "at": utcnow_iso(),
    })
    trade["exits_json"] = json.dumps(exits, separators=(",", ":"))
    trade["exit_price"] = fill


def update_open_trades(conn: sqlite3.Connection, prices: Dict[str, float]) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    for raw in get_paper_trades(conn, OPEN_STATUSES):
        trade = _trade_defaults(raw)
        price = _number(prices.get(f"{trade['exchange']}:{trade['symbol']}", prices.get(trade["symbol"])), -1.0)
        if price <= 0:
            continue
        long = trade["direction"] == "LONG"
        if trade["status"] == "PENDING":
            if float(trade["entry_low"]) <= price <= float(trade["entry_high"]):
                fill = _slipped_price(price, trade["direction"], is_entry=True)
                trade["status"], trade["entry_price"] = "OPEN", fill
                trade["realized_pnl_pct"] = -(PAPER_FEE_BPS / 100.0)
                upsert_paper_trade(conn, trade)
                events.append({"trade_id": trade["id"], "event": "entry_reached", "price": price, "fill_price": fill})
            elif _pending_setup_expired(trade, price):
                trade.update({"status": "EXPIRED", "closed_at": utcnow_iso(), "exit_price": price,
                              "pnl_pct": 0.0, "remaining_pct": 0.0})
                upsert_paper_trade(conn, trade)
                events.append({"trade_id": trade["id"], "event": "expired", "price": price})
            continue

        stop = _number(trade.get("stop_loss"))
        if (long and price <= stop) or ((not long) and price >= stop):
            remaining = float(trade.get("remaining_pct", 100.0)) / 100.0
            if remaining > 0:
                _record_exit(trade, price, remaining, "SL")
            trade.update({"status": "SL", "closed_at": utcnow_iso(),
                          "pnl_pct": round(float(trade["realized_pnl_pct"]), 4), "remaining_pct": 0.0})
            upsert_paper_trade(conn, trade)
            events.append({"trade_id": trade["id"], "event": "sl", "price": price})
            continue

        previous = trade["status"]
        try:
            exits = json.loads(trade.get("exits_json") or "[]")
        except (TypeError, json.JSONDecodeError):
            exits = []
        completed = {item.get("reason") for item in exits}
        for target_status, fraction in TP_FRACTIONS:
            if target_status in completed:
                continue
            target = _number(trade.get(target_status.lower()))
            hit = price >= target if long else price <= target
            if target > 0 and hit:
                _record_exit(trade, target, fraction, target_status)
                trade["status"] = target_status
                events.append({"trade_id": trade["id"], "event": target_status.lower(), "price": price, "exit_price": target})
        if trade["status"] == "TP3":
            trade.update({"closed_at": utcnow_iso(), "pnl_pct": round(float(trade["realized_pnl_pct"]), 4),
                          "remaining_pct": 0.0})
        if trade["status"] != previous:
            upsert_paper_trade(conn, trade)
    return events


def paper_stats(conn: sqlite3.Connection) -> Dict[str, Any]:
    trades = get_paper_trades(conn, limit=None)
    closed = [t for t in trades if t["status"] in CLOSED_STATUSES and t.get("pnl_pct") is not None]
    open_trades = [t for t in trades if t["status"] in OPEN_STATUSES]
    wins = [t for t in closed if (t["pnl_pct"] or 0) > 0]
    pnls = [float(t["pnl_pct"] or 0.0) for t in closed]
    gross_profit = sum(p for p in pnls if p > 0)
    gross_loss = abs(sum(p for p in pnls if p < 0))
    equity = peak = 1.0
    max_drawdown = 0.0
    for trade in sorted(closed, key=lambda t: (t.get("closed_at") or t.get("opened_at") or "")):
        equity *= max(0.0, 1.0 + float(trade.get("pnl_pct") or 0.0) / 100.0)
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak)
    return {
        "total_trades": len(trades), "open_trades": len(open_trades), "closed_trades": len(closed),
        "wins": len(wins), "losses": len(closed) - len(wins),
        "win_rate": round(len(wins) / len(closed), 4) if closed else None,
        "average_pnl_pct": round(sum(pnls) / len(pnls), 3) if pnls else None,
        "expectancy_pct": round(sum(pnls) / len(pnls), 3) if pnls else None,
        "profit_factor": round(gross_profit / gross_loss, 3) if gross_loss > 0 else None,
        "gross_profit_pct": round(gross_profit, 3), "gross_loss_pct": round(gross_loss, 3),
        "max_drawdown_pct": round(max_drawdown * 100.0, 3) if closed else None,
        "sample_adequate": len(closed) >= 30,
        "fee_bps_per_side": PAPER_FEE_BPS, "slippage_bps_per_fill": PAPER_SLIPPAGE_BPS,
        "exit_weights_pct": {"tp1": 40, "tp2": 30, "tp3": 30},
        "note": "Paper trading only. Fees and slippage are estimates; ticker-only updates cannot reconstruct intrabar execution order. Partial exits are weighted against original position size.",
    }
