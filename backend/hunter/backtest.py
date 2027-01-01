"""Event-driven backtester.

Correctness rules:
- A signal computed from bar i (using only bars <= i) can only be filled from bar i+1.
- Fees and slippage apply to every entry and exit.
- When a bar touches both stop loss and a target, the stop loss is assumed first.
- Funding costs are charged for futures-style (swap) tests.
- Every result reports sample size; small samples are flagged.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from .analysis import MIN_BARS, aggregate_views, analyze_timeframe, build_components
from .config import Settings, get_settings
from .indicators import compute_indicators
from .scoring import compute_confidence, score_opportunity
from .signals import build_trade_plan

TF_HOURS = {"5m": 1 / 12, "15m": 0.25, "30m": 0.5, "1h": 1.0, "2h": 2.0, "4h": 4.0}


@dataclass
class BacktestConfig:
    timeframe: str = "1h"
    min_score: float = 65.0
    min_agreement: float = 0.5
    fee_bps: float = 5.0
    slippage_bps: float = 3.0
    funding_bps_per_8h: float = 1.0
    max_holding_bars: int = 24
    entry_expiry_bars: int = 3
    window: int = 150
    notional: float = 1000.0
    allow_long: bool = True
    allow_short: bool = True
    is_swap: bool = False


def _setup_at(df: pd.DataFrame, i: int, cfg: BacktestConfig, settings: Settings) -> Optional[Dict[str, Any]]:
    """Evaluate a setup using only df.iloc[:i+1] (no look-ahead)."""
    start = max(0, i - cfg.window + 1)
    window = df.iloc[start:i + 1]
    if len(window) < MIN_BARS + 5:
        return None
    view = analyze_timeframe(window, cfg.timeframe)
    if view.bars < MIN_BARS:
        return None
    agg = aggregate_views({cfg.timeframe: view}, settings)
    direction = agg.get("direction")
    if direction is None:
        return None
    if direction == "LONG" and not cfg.allow_long:
        return None
    if direction == "SHORT" and not cfg.allow_short:
        return None
    components = build_components({cfg.timeframe: view}, agg, derivatives=None, regime=None, settings=settings)
    breakdown = score_opportunity(components, settings)
    if breakdown.total < cfg.min_score:
        return None
    if float(agg.get("agreement") or 0.0) < cfg.min_agreement:
        return None
    dq = components.get("data_quality")
    if dq is None or dq.score < 40:
        return None
    price = float(view.price or 0.0)
    if price <= 0:
        return None
    atr = view.indicators.get("atr")
    plan = build_trade_plan(direction, price, atr, view.structure, settings)
    return {
        "direction": direction,
        "plan": plan,
        "score": breakdown.total,
        "state": "EARLY" if not view.structure.get("bos") else "CONFIRMED",
        "signal_bar": i,
    }


def run_backtest(
    df: pd.DataFrame,
    cfg: Optional[BacktestConfig] = None,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    cfg = cfg or BacktestConfig()
    settings = replace(settings or get_settings(), timeframes=[cfg.timeframe])
    if df is None or len(df) < cfg.window + 20:
        return {
            "trades": [],
            "equity_curve": [cfg.notional],
            "metrics": _empty_metrics("not enough data"),
            "config": cfg.__dict__,
        }
    data = df if "ema_200" in df.columns else compute_indicators(df)
    data = data.reset_index(drop=True)

    trades: List[Dict[str, Any]] = []
    equity = cfg.notional
    equity_curve = [equity]
    pending: Optional[Dict[str, Any]] = None
    position: Optional[Dict[str, Any]] = None
    fee = cfg.fee_bps / 10000.0
    slip = cfg.slippage_bps / 10000.0
    bar_hours = TF_HOURS.get(cfg.timeframe, 1.0)

    for i in range(cfg.window, len(data)):
        bar = data.iloc[i]
        ts = int(bar["ts"])
        o, h, l, c = float(bar["open"]), float(bar["high"]), float(bar["low"]), float(bar["close"])

        # ---------------------------------------------------- manage position
        if position is not None:
            direction = position["direction"]
            entry = position["entry"]
            sign = 1.0 if direction == "LONG" else -1.0
            def hit_stop() -> bool:
                return l <= position["stop"] if direction == "LONG" else h >= position["stop"]

            def hit_target(level: float) -> bool:
                return h >= level if direction == "LONG" else l <= level

            def exit_parts(price_ref: float) -> None:
                for part in position["open_parts"]:
                    part_notional = part["frac"] * cfg.notional
                    position["realized"] += part_notional * sign * (price_ref / entry - 1.0)
                    position["realized"] -= part_notional * fee
                    position["exit_weighted"] += part["frac"] * price_ref
                    position["exit_weight"] += part["frac"]
                position["open_parts"] = []

            # Conservative: stop is checked before targets if both touch the same bar.
            if hit_stop():
                stop_ref = min(position["stop"], o) if direction == "LONG" else max(position["stop"], o)
                exit_parts(stop_ref * (1.0 - sign * slip))
            else:
                for part in list(position["open_parts"]):
                    if hit_target(part["target"]):
                        price_ref = part["target"] * (1.0 - sign * slip)
                        part_notional = part["frac"] * cfg.notional
                        position["realized"] += part_notional * sign * (price_ref / entry - 1.0)
                        position["realized"] -= part_notional * fee
                        position["exit_weighted"] += part["frac"] * price_ref
                        position["exit_weight"] += part["frac"]
                        position["open_parts"].remove(part)
                        if part["index"] == 0:
                            position["stop"] = entry  # move to breakeven after TP1
                            # If price also revisits breakeven in this candle,
                            # conservatively close all remaining parts there.
                            # Do not assume the later targets were reached first.
                            if position["open_parts"] and hit_stop():
                                stop_ref = min(position["stop"], o) if direction == "LONG" else max(position["stop"], o)
                                exit_parts(stop_ref * (1.0 - sign * slip))
                                break
                if position["open_parts"] and i - position["entry_bar"] >= cfg.max_holding_bars:
                    exit_parts(c * (1.0 - sign * slip))

            if not position["open_parts"]:
                funding = 0.0
                if cfg.is_swap:
                    held_hours = max(1e-9, (i - position["entry_bar"]) * bar_hours)
                    funding = cfg.notional * (cfg.funding_bps_per_8h / 10000.0) * (held_hours / 8.0)
                realized = position["realized"] - cfg.notional * fee - funding  # entry fee + funding
                equity += realized
                equity_curve.append(equity)
                avg_exit = position["exit_weighted"] / max(position["exit_weight"], 1e-9)
                trades.append(
                    {
                        "direction": direction,
                        "signal_bar": int(position["signal_bar"]),
                        "signal_ts": int(position["signal_ts"]),
                        "entry_bar": int(position["fill_bar"]),
                        "entry_ts": int(position["fill_ts"]),
                        "entry_price": round(entry, 8),
                        "exit_price": round(avg_exit, 8),
                        "exit_ts": ts,
                        "bars_held": int(i - position["entry_bar"]),
                        "score": position["score"],
                        "state": position["state"],
                        "pnl": round(realized, 4),
                        "return_pct": round(realized / cfg.notional * 100.0, 4),
                        "funding_cost": round(funding, 4),
                    }
                )
                position = None

        # ---------------------------------------------------- manage pending order
        if pending is not None and position is None:
            plan = pending["plan"]
            direction = pending["direction"]
            if i - pending["signal_bar"] > cfg.entry_expiry_bars:
                pending = None
            else:
                if direction == "LONG":
                    touched = l <= plan.entry_high
                    fill = min(o, plan.entry_high) * (1.0 + slip) if touched else None
                    # Do not chase: if the bar opened far above the zone, skip
                    if touched and o > plan.entry_high * (1.0 + 0.5 * plan.atr / plan.entry_high):
                        pending = None
                else:
                    touched = h >= plan.entry_low
                    fill = max(o, plan.entry_low) * (1.0 - slip) if touched else None
                    if touched and o < plan.entry_low * (1.0 - 0.5 * plan.atr / plan.entry_low):
                        pending = None
                if touched and fill is not None:
                    position = {
                        "direction": direction,
                        "entry": fill,
                        "stop": plan.stop_loss,
                        "open_parts": [
                            {"index": 0, "frac": 0.4, "target": plan.tp1},
                            {"index": 1, "frac": 0.3, "target": plan.tp2},
                            {"index": 2, "frac": 0.3, "target": plan.tp3},
                        ],
                        "entry_bar": i,
                        "fill_bar": i,
                        "fill_ts": ts,
                        "signal_bar": pending["signal_bar"],
                        "signal_ts": pending["ts"],
                        "score": pending["score"],
                        "state": pending["state"],
                        "realized": 0.0,
                        "exit_weighted": 0.0,
                        "exit_weight": 0.0,
                    }
                    pending = None
                    # A newly filled entry is exposed to the remainder of this
                    # same candle. If its stop was also touched, assume the
                    # adverse stop happened first (conservative OHLC handling).
                    if position is not None:
                        sign = 1.0 if direction == "LONG" else -1.0
                        same_bar_stop = (
                            l <= position["stop"] if direction == "LONG"
                            else h >= position["stop"]
                        )
                        if same_bar_stop:
                            stop_ref = min(position["stop"], o) if direction == "LONG" else max(position["stop"], o)
                            stop_fill = stop_ref * (1.0 - sign * slip)
                            realized = 0.0
                            for part in position["open_parts"]:
                                part_notional = part["frac"] * cfg.notional
                                realized += part_notional * sign * (stop_fill / position["entry"] - 1.0)
                                realized -= part_notional * fee
                            realized -= cfg.notional * fee  # entry fee
                            equity += realized
                            equity_curve.append(equity)
                            trades.append({
                                "direction": direction,
                                "signal_bar": int(position["signal_bar"]),
                                "signal_ts": int(position["signal_ts"]),
                                "entry_bar": int(position["fill_bar"]),
                                "entry_ts": int(position["fill_ts"]),
                                "entry_price": round(position["entry"], 8),
                                "exit_price": round(stop_fill, 8),
                                "exit_ts": ts,
                                "bars_held": 0,
                                "score": position["score"],
                                "state": position["state"],
                                "pnl": round(realized, 4),
                                "return_pct": round(realized / cfg.notional * 100.0, 4),
                                "funding_cost": 0.0,
                            })
                            position = None

        # ---------------------------------------------------- new signal at close (for next bar)
        if pending is None and position is None:
            setup = _setup_at(data, i, cfg, settings)
            if setup is not None:
                pending = {
                    "direction": setup["direction"],
                    "plan": setup["plan"],
                    "score": setup["score"],
                    "state": setup["state"],
                    "signal_bar": i,
                    "ts": ts,
                }

    # Do not silently discard a position that is still open when history ends.
    # Mark it to the final close, applying exit costs and estimated swap funding.
    if position is not None and position["open_parts"]:
        direction = position["direction"]
        sign = 1.0 if direction == "LONG" else -1.0
        final_bar = data.iloc[-1]
        final_ts = int(final_bar["ts"])
        final_close = float(final_bar["close"])
        exit_fill = final_close * (1.0 - sign * slip)
        realized = position["realized"]
        for part in position["open_parts"]:
            part_notional = part["frac"] * cfg.notional
            realized += part_notional * sign * (exit_fill / position["entry"] - 1.0)
            realized -= part_notional * fee
            position["exit_weighted"] += part["frac"] * exit_fill
            position["exit_weight"] += part["frac"]
        funding = 0.0
        if cfg.is_swap:
            held_hours = max(0.0, (len(data) - 1 - position["entry_bar"]) * bar_hours)
            funding = cfg.notional * (cfg.funding_bps_per_8h / 10000.0) * (held_hours / 8.0)
        realized -= cfg.notional * fee + funding
        equity += realized
        equity_curve.append(equity)
        avg_exit = position["exit_weighted"] / max(position["exit_weight"], 1e-9)
        trades.append({
            "direction": direction,
            "signal_bar": int(position["signal_bar"]),
            "signal_ts": int(position["signal_ts"]),
            "entry_bar": int(position["fill_bar"]),
            "entry_ts": int(position["fill_ts"]),
            "entry_price": round(position["entry"], 8),
            "exit_price": round(avg_exit, 8),
            "exit_ts": final_ts,
            "exit_reason": "end_of_data",
            "bars_held": int(len(data) - 1 - position["entry_bar"]),
            "score": position["score"],
            "state": position["state"],
            "pnl": round(realized, 4),
            "return_pct": round(realized / cfg.notional * 100.0, 4),
            "funding_cost": round(funding, 4),
        })

    metrics = compute_metrics(trades, equity_curve, cfg.notional)
    return {
        "trades": trades,
        "equity_curve": [round(e, 2) for e in equity_curve],
        "metrics": metrics,
        "config": {k: v for k, v in cfg.__dict__.items()},
        "candles": int(len(data)),
        "range": {"from_ts": int(data["ts"].iloc[0]), "to_ts": int(data["ts"].iloc[-1])},
    }


def _empty_metrics(reason: str) -> Dict[str, Any]:
    return {
        "sample_size": 0,
        "sample_adequate": False,
        "win_rate": None,
        "profit_factor": None,
        "average_return_pct": None,
        "expectancy": None,
        "max_drawdown_pct": 0.0,
        "total_return_pct": 0.0,
        "average_win": None,
        "average_loss": None,
        "average_bars_held": None,
        "note": reason,
    }


def compute_metrics(trades: List[Dict[str, Any]], equity_curve: List[float], starting: float) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        m = _empty_metrics("no trades generated")
        m["ending_equity"] = round(starting, 2)
        return m
    pnls = [t["pnl"] for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    peak = starting
    max_dd = 0.0
    for e in equity_curve:
        peak = max(peak, e)
        dd = (peak - e) / peak * 100.0 if peak > 0 else 0.0
        max_dd = max(max_dd, dd)
    return {
        "sample_size": n,
        "sample_adequate": n >= 30,
        "win_rate": round(len(wins) / n, 4),
        "profit_factor": round(gross_profit / gross_loss, 3) if gross_loss > 0 else None,
        "average_return_pct": round(sum(t["return_pct"] for t in trades) / n, 4),
        "expectancy": round(sum(pnls) / n, 4),
        "average_win": round(sum(wins) / len(wins), 4) if wins else None,
        "average_loss": round(sum(losses) / len(losses), 4) if losses else None,
        "max_drawdown_pct": round(max_dd, 3),
        "total_return_pct": round((equity_curve[-1] / starting - 1.0) * 100.0, 3),
        "average_bars_held": round(sum(t["bars_held"] for t in trades) / n, 2),
        "ending_equity": round(equity_curve[-1], 2),
        "note": "Simulated results on historical candles, net of fees/slippage/funding. Not a guarantee.",
    }


def walk_forward(
    df: pd.DataFrame,
    cfg: Optional[BacktestConfig] = None,
    folds: int = 3,
    param_grid: Optional[List[float]] = None,
    settings: Optional[Settings] = None,
) -> Dict[str, Any]:
    """Optimise min_score on each training fold, evaluate on the next, report OOS metrics."""
    cfg = cfg or BacktestConfig()
    settings = settings or get_settings()
    param_grid = param_grid or [55.0, 60.0, 65.0, 70.0]
    data = df if "ema_200" in df.columns else compute_indicators(df)
    data = data.reset_index(drop=True)
    n = len(data)
    fold_size = n // (folds + 1)
    if fold_size < cfg.window + 20:
        return {"folds": [], "out_of_sample": _empty_metrics("not enough data for walk-forward"), "note": "Need more history"}

    fold_results: List[Dict[str, Any]] = []
    all_oos_trades: List[Dict[str, Any]] = []
    for k in range(folds):
        train_start = k * fold_size
        train_end = (k + 1) * fold_size
        test_end = min(n, (k + 2) * fold_size)
        train_df = data.iloc[train_start:train_end].reset_index(drop=True)
        test_df = data.iloc[train_end:test_end].reset_index(drop=True)
        best_param = param_grid[0]
        best_expectancy = -math.inf
        for p in param_grid:
            m = run_backtest(train_df, replace(cfg, min_score=p), settings)["metrics"]
            exp = m.get("expectancy")
            if exp is None:
                continue
            if exp > best_expectancy:
                best_expectancy = exp
                best_param = p
        oos = run_backtest(test_df, replace(cfg, min_score=best_param), settings)
        all_oos_trades.extend(oos["trades"])
        fold_results.append(
            {
                "fold": k,
                "train_bars": len(train_df),
                "test_bars": len(test_df),
                "chosen_min_score": best_param,
                "train_expectancy": None if best_expectancy == -math.inf else round(best_expectancy, 4),
                "out_of_sample": oos["metrics"],
            }
        )
    oos_metrics = compute_metrics(all_oos_trades, [cfg.notional] + [cfg.notional], cfg.notional)
    if all_oos_trades:
        equity = cfg.notional
        curve = [equity]
        for t in all_oos_trades:
            equity += t["pnl"]
            curve.append(equity)
        oos_metrics = compute_metrics(all_oos_trades, curve, cfg.notional)
    return {
        "folds": fold_results,
        "out_of_sample": oos_metrics,
        "total_oos_trades": len(all_oos_trades),
        "method": "walk-forward: min_score chosen on train fold, applied to next fold only",
    }
