"""Paper trading: forward-testing signals without real funds."""
from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Optional

from .db import get_paper_trades, upsert_paper_trade
from .models import utcnow_iso

PAPER_FEE_BPS = 5.0
PAPER_SLIPPAGE_BPS = 3.0
TARGET_EXIT_FRACTION = 1.0 / 3.0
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
        "remaining_fraction": 1.0,
        "realized_pnl_pct": 0.0,
        "tp1_exit_price": None,
        "tp2_exit_price": None,
        "tp3_exit_price": None,
        "fee_bps": PAPER_FEE_BPS,
        "slippage_bps": PAPER_SLIPPAGE_BPS,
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


def _net_return_pct(trade: Dict[str, Any], exit_price: float) -> float:
    """Return one tranche's net percentage after estimated entry/exit fees and slippage."""
    entry = float(trade["entry_price"])
    sign = 1.0 if trade["direction"] == "LONG" else -1.0
    fee_bps = float(trade.get("fee_bps") if trade.get("fee_bps") is not None else PAPER_FEE_BPS)
    slippage_bps = float(
        trade.get("slippage_bps") if trade.get("slippage_bps") is not None else PAPER_SLIPPAGE_BPS
    )
    costs_pct = (2.0 * fee_bps + 2.0 * slippage_bps) / 100.0
    return sign * (exit_price / entry - 1.0) * 100.0 - costs_pct


def _add_partial_exit(trade: Dict[str, Any], target: str, exit_price: float) -> None:
    remaining = max(0.0, float(trade.get("remaining_fraction") or 0.0))
    fraction = remaining if target == "TP3" else min(TARGET_EXIT_FRACTION, remaining)
    trade["realized_pnl_pct"] = float(trade.get("realized_pnl_pct") or 0.0) + (
        fraction * _net_return_pct(trade, exit_price)
    )
    trade["remaining_fraction"] = max(0.0, remaining - fraction)
    trade[f"{target.lower()}_exit_price"] = exit_price
    trade["status"] = target
    if target == "TP3" or trade["remaining_fraction"] <= 1e-9:
        trade["remaining_fraction"] = 0.0
        trade["exit_price"] = exit_price
        trade["pnl_pct"] = round(float(trade["realized_pnl_pct"]), 4)
        trade["closed_at"] = utcnow_iso()


def update_open_trades(conn: sqlite3.Connection, prices: Dict[str, float]) -> List[Dict[str, Any]]:
    """Advance paper trades; take one-third off at each target and model round-trip costs."""
    events: List[Dict[str, Any]] = []
    for trade in get_paper_trades(conn, OPEN_STATUSES):
        price = prices.get(f"{trade['exchange']}:{trade['symbol']}")
        if price is None:
            price = prices.get(trade["symbol"])
        if price is None or not isinstance(price, (int, float)) or price <= 0:
            continue

        long = trade["direction"] == "LONG"
        if trade["status"] == "PENDING":
            if float(trade["entry_low"]) <= price <= float(trade["entry_high"]):
                trade["status"] = "OPEN"
                trade["entry_price"] = float(price)
                upsert_paper_trade(conn, trade)
                events.append({"trade_id": trade["id"], "event": "entry_reached", "price": price})
            elif _pending_setup_expired(trade, float(price)):
                trade["status"] = "EXPIRED"
                trade["closed_at"] = utcnow_iso()
                trade["exit_price"] = float(price)
                trade["pnl_pct"] = 0.0
                trade["remaining_fraction"] = 0.0
                upsert_paper_trade(conn, trade)
                events.append({"trade_id": trade["id"], "event": "expired", "price": price})
            continue

        stop = float(trade["stop_loss"])
        stop_hit = (long and price <= stop) or (not long and price >= stop)
        if stop_hit:
            remaining = max(0.0, float(trade.get("remaining_fraction") or 0.0))
            trade["realized_pnl_pct"] = float(trade.get("realized_pnl_pct") or 0.0) + (
                remaining * _net_return_pct(trade, float(price))
            )
            trade["remaining_fraction"] = 0.0
            trade["status"] = "SL"
            trade["closed_at"] = utcnow_iso()
            trade["exit_price"] = float(price)  # use observed price to reflect adverse gaps
            trade["pnl_pct"] = round(float(trade["realized_pnl_pct"]), 4)
            upsert_paper_trade(conn, trade)
            events.append({"trade_id": trade["id"], "event": "sl", "price": price})
            continue

        targets = (("TP1", float(trade["tp1"])), ("TP2", float(trade["tp2"])), ("TP3", float(trade["tp3"])))
        for target, target_price in targets:
            already_reached = (
                target == "TP1" and trade["status"] in ("TP1", "TP2")
                or target == "TP2" and trade["status"] == "TP2"
                or target == "TP3" and trade["status"] == "TP3"
            )
            if already_reached:
                continue
            reached = price >= target_price if long else price <= target_price
            if not reached:
                break
            _add_partial_exit(trade, target, target_price)
            upsert_paper_trade(conn, trade)
            events.append({"trade_id": trade["id"], "event": target.lower(), "price": target_price})
            if target == "TP3":
                break
    return events


def paper_stats(conn: sqlite3.Connection) -> Dict[str, Any]:
    # get_paper_trades returns the complete history: lifetime metrics must not silently stop at 200.
    trades = get_paper_trades(conn)
    closed = [t for t in trades if t["status"] in CLOSED_STATUSES and t.get("pnl_pct") is not None]
    open_trades = [t for t in trades if t["status"] in OPEN_STATUSES]
    wins = [t for t in closed if (t["pnl_pct"] or 0) > 0]
    pnls = [float(t["pnl_pct"] or 0.0) for t in closed]
    gross_profit = sum(p for p in pnls if p > 0)
    gross_loss = abs(sum(p for p in pnls if p < 0))
    partial_realized = sum(float(t.get("realized_pnl_pct") or 0.0) for t in open_trades)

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
        "partial_realized_pnl_pct_open": round(partial_realized, 4),
        "sample_adequate": len(closed) >= 30,
        "note": "Paper trading only. Each target closes one-third of initial size; fees and slippage are estimated round-trip basis-point costs, not exchange fills. Small samples are not statistically reliable.",
    }
