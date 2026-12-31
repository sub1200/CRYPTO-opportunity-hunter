#!/usr/bin/env python3
"""Run a historical backtest (optionally walk-forward) on real public candles.

Examples:
  python backend/scripts/backtest_cli.py --symbol BTC/USDT --timeframe 1h --bars 1200
  python backend/scripts/backtest_cli.py --symbol ETH/USDT --market-type swap --walk-forward
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hunter import db  # noqa: E402
from hunter.backtest import BacktestConfig, run_backtest, walk_forward  # noqa: E402
from hunter.config import get_settings  # noqa: E402
from hunter.exchanges import ExchangeManager  # noqa: E402
from hunter.indicators import compute_indicators  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Backtest the opportunity engine")
    parser.add_argument("--symbol", default="BTC/USDT")
    parser.add_argument("--exchange", default="binance")
    parser.add_argument("--market-type", default="spot", choices=["spot", "swap"])
    parser.add_argument("--timeframe", default="1h")
    parser.add_argument("--bars", type=int, default=1000)
    parser.add_argument("--min-score", type=float, default=65.0)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=3.0)
    parser.add_argument("--walk-forward", action="store_true")
    parser.add_argument("--folds", type=int, default=3)
    parser.add_argument("--save", action="store_true", help="save metrics into DB + docs/data/backtest.json")
    parser.add_argument("--json", action="store_true", help="print full JSON result")
    args = parser.parse_args()

    settings = get_settings()
    manager = ExchangeManager(settings, exchanges=[args.exchange])
    df = manager.fetch_ohlcv(args.exchange, args.market_type, args.symbol, args.timeframe, limit=args.bars)
    if df is None or len(df) < 200:
        print("Not enough data from exchange (public API may be unavailable/rate-limited).")
        return 1
    df = compute_indicators(df)

    cfg = BacktestConfig(
        timeframe=args.timeframe,
        min_score=args.min_score,
        fee_bps=args.fee_bps,
        slippage_bps=args.slippage_bps,
        window=150 if args.timeframe in ("1h", "2h", "4h") else 180,
        is_swap=args.market_type == "swap",
    )
    result = run_backtest(df, cfg, settings)
    metrics = result["metrics"]
    output = {"symbol": args.symbol, "exchange": args.exchange, "market_type": args.market_type,
              "timeframe": args.timeframe, "bars": len(df), "metrics": metrics}

    if args.walk_forward:
        wf = walk_forward(df, cfg, folds=args.folds, settings=settings)
        output["walk_forward"] = wf
        oos = wf.get("out_of_sample", {})
        print(f"walk-forward out-of-sample: trades={oos.get('sample_size')} "
              f"win_rate={oos.get('win_rate')} profit_factor={oos.get('profit_factor')} "
              f"expectancy={oos.get('expectancy')} max_dd={oos.get('max_drawdown_pct')}%")
    else:
        print(f"trades={metrics['sample_size']} win_rate={metrics['win_rate']} "
              f"profit_factor={metrics['profit_factor']} expectancy={metrics['expectancy']} "
              f"max_dd={metrics['max_drawdown_pct']}% total_return={metrics['total_return_pct']}% "
              f"sample_adequate={metrics['sample_adequate']}")

    if args.save:
        conn = db.init_db()
        bt_id = f"{args.exchange}:{args.market_type}:{args.symbol}:{args.timeframe}"
        db.save_backtest(conn, bt_id, args.symbol, args.exchange, args.timeframe,
                         cfg.__dict__, metrics, result["equity_curve"][-300:])
        out_dir = Path(settings.artifact_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        from datetime import datetime, timezone

        payload = {
            **output,
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "disclaimer": "Simulated historical results. Not a guarantee of future performance.",
        }
        (out_dir / "backtest.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        per_symbol = out_dir / f"backtest_{args.symbol.replace('/', '_')}_{args.timeframe}.json"
        per_symbol.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        print("saved to", out_dir / "backtest.json")

    if args.json:
        print(json.dumps(output, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
