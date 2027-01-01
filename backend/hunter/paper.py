"""Paper trading: forward-testing signals without real funds."""
from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Optional

from .db import get_paper_trades, upsert_paper_trade
from .models import utcnow_iso

PAPER_FEE_BPS = 5.0
CLOSED_STATUSES = ("SL", "TP3", "INVALIDATED", "EXPIRED")
OPEN_STATUSES = ("PENDING", "OPEN", "TP1", "TP2")


def open_from_signal(conn: sqlite3.Connection, signal: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    trade_id = "pt_" + signal["id"]
    row = conn.execute("SELECT 1 FROM paper_trades WHERE id=?", (trade_id,)).fetchone()
    if row:
        return None
    plan = signal["plan"]
    trade = {
        "id": trade_id,
        "signal_id": signal["id"],
        "symbol": signal["symbol"],
        "exchange": signal["exchange"],
        "direction": signal["direction"],
        "entry_low": plan["entry_low"],
        "entry_high": plan["entry_high"],
        "entry_price": None,
        "stop_loss": plan["stop_loss"],
        "tp1": plan["tp1"],
        "tp2": plan["tp2"],
        "tp3": plan["tp3"],
        "opened_at": utcnow_iso(),
        "closed_at": None,
        "status": "PENDING",
        "exit_price": None,
        "pnl_pct": None,
        "notes": f"score={signal.get('opportunity_score')} state={signal.get('state')}",
    }
    upsert_paper_trade(conn, trade)
    return trade


def _pending_setup_expired(trade: Dict[str, Any], price: float) -> bool:
    """Expire an unfilled setup only after price moves materially beyond its entry zone."""
    low = float(trade["entry_low"])
    high = float(trade["entry_high"])
    stop = float(trade["stop_loss"])
    midpoint = (low + high) / 2.0
    risk_distance = abs(midpoint - stop)
    if risk_distance <= 0:
        return False
    buffer = risk_distance * 0.5
    if trade["direction"] == "LONG":
        return price < low - buffer
    return price > high + buffer


def update_open_trades(conn: sqlite3.Connection, prices: Dict[str, float]) -> List[Dict[str, Any]]:
    """Advance PENDING/OPEN paper trades using the latest available prices."""
    events: List[Dict[str, Any]] = []
    for trade in get_paper_trades(conn, OPEN_STATUSES):
        price = prices.get(f"{trade['exchange']}:{trade['symbol']}")
        if price is None:
            price = prices.get(trade["symbol"])
        if price is None or price <= 0:
            continue

        long = trade["direction"] == "LONG"
        sign = 1.0 if long else -1.0

        if trade["status"] == "PENDING":
            if float(trade["entry_low"]) <= price <= float(trade["entry_high"]):
                trade["status"] = "OPEN"
                trade["entry_price"] = price
                upsert_paper_trade(conn, trade)
                events.append({"trade_id": trade["id"], "event": "entry_reached", "price": price})
            elif _pending_setup_expired(trade, price):
                trade["status"] = "EXPIRED"
                trade["closed_at"] = utcnow_iso()
                trade["exit_price"] = price
                trade["pnl_pct"] = 0.0
                upsert_paper_trade(conn, trade)
                events.append({"trade_id": trade["id"], "event": "expired", "price": price})
            continue

        entry = float(trade["entry_price"] or price)
        new_status = trade["status"]
        exit_price = None
        if (long and price <= trade["stop_loss"]) or ((not long) and price >= trade["stop_loss"]):
            new_status, exit_price = "SL", price
        elif (long and price >= trade["tp3"]) or ((not long) and price <= trade["tp3"]):
            new_status, exit_price = "TP3", price
        elif (long and price >= trade["tp2"]) or ((not long) and price <= trade["tp2"]):
            new_status = "TP2"
        elif (long and price >= trade["tp1"]) or ((not long) and price <= trade["tp1"]):
            new_status = "TP1"

        if new_status != trade["status"]:
            trade["status"] = new_status
            if new_status in CLOSED_STATUSES:
                trade["closed_at"] = utcnow_iso()
                exit_price = exit_price if exit_price is not None else price
                trade["exit_price"] = exit_price
                trade["pnl_pct"] = round(
                    (sign * (exit_price / entry - 1.0) - 2 * PAPER_FEE_BPS / 10000.0) * 100.0, 3
                )
            upsert_paper_trade(conn, trade)
            events.append({"trade_id": trade["id"], "event": new_status.lower(), "price": price})
    return events


def paper_stats(conn: sqlite3.Connection) -> Dict[str, Any]:
    trades = get_paper_trades(conn)
    closed = [t for t in trades if t["status"] in CLOSED_STATUSES and t.get("pnl_pct") is not None]
    open_trades = [t for t in trades if t["status"] in OPEN_STATUSES]
    wins = [t for t in closed if (t["pnl_pct"] or 0) > 0]
    pnls = [float(t["pnl_pct"] or 0.0) for t in closed]
    gross_profit = sum(p for p in pnls if p > 0)
    gross_loss = abs(sum(p for p in pnls if p < 0))

    # Compound the closed trade returns in close-time order to estimate portfolio drawdown.
    equity = peak = 1.0
    max_drawdown = 0.0
    for trade in sorted(closed, key=lambda t: (t.get("closed_at") or t.get("opened_at") or "")):
        equity *= max(0.0, 1.0 + float(trade.get("pnl_pct") or 0.0) / 100.0)
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak)

    return {
        "total_trades": len(trades),
        "open_trades": len(open_trades),
        "closed_trades": len(closed),
        "wins": len(wins),
        "losses": len(closed) - len(wins),
        "win_rate": round(len(wins) / len(closed), 4) if closed else None,
        "average_pnl_pct": round(sum(pnls) / len(pnls), 3) if pnls else None,
        "expectancy_pct": round(sum(pnls) / len(pnls), 3) if pnls else None,
        "profit_factor": round(gross_profit / gross_loss, 3) if gross_loss > 0 else None,
        "gross_profit_pct": round(gross_profit, 3),
        "gross_loss_pct": round(gross_loss, 3),
        "max_drawdown_pct": round(max_drawdown * 100.0, 3) if closed else None,
        "sample_adequate": len(closed) >= 30,
        "note": "Paper trading on live signals — no real funds. Fees are estimated; partial exits and fill-level slippage are not modelled. Sample sizes are usually small early on.",
    }
