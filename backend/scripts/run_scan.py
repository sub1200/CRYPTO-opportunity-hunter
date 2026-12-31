#!/usr/bin/env python3
"""Run one full market scan (used locally and by GitHub Actions).

Usage:
  python backend/scripts/run_scan.py [--limit N] [--no-notify] [--no-publish] [--no-news] [--json]
"""
import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hunter import db  # noqa: E402
from hunter.config import get_settings  # noqa: E402
from hunter.scanner import run_scan  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a single Crypto Opportunity Hunter scan")
    parser.add_argument("--limit", type=int, default=None, help="max symbols to scan")
    parser.add_argument("--no-notify", action="store_true", help="disable Telegram alerts")
    parser.add_argument("--no-publish", action="store_true", help="do not write JSON artifacts")
    parser.add_argument("--no-news", action="store_true", help="skip the news module")
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    conn = db.init_db()
    result = run_scan(
        settings=settings,
        conn=conn,
        notify=not args.no_notify,
        publish=not args.no_publish,
        symbols_limit=args.limit,
        with_news=not args.no_news,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, default=str))
        return 0 if result["status"] in ("ok", "partial") else 1

    print(f"scan #{result['scan_id']} status={result['status']} "
          f"symbols={result['symbols_scanned']} duration={result['duration_sec']}s")
    print(f"new signals: {len(result['new_signals'])}  "
          f"signal updates: {len(result['updated_signals'])}  errors: {len(result['errors'])}")
    regime = result.get("market_condition") or {}
    if regime.get("available"):
        print(f"market: {regime.get('market_condition')} | BTC {regime.get('btc_trend')} "
              f"({regime.get('btc_change_24h_pct')}% 24h) | vol {regime.get('volatility_regime')}")
    for opp in result["opportunities"][:10]:
        print(f"  {opp['score']:5.1f} {opp['direction'] or '-':5} {opp['symbol']:<18} "
              f"{opp['exchange']:<8} {opp['market_type']:<4} {opp['category']}")
    for err in result["errors"][:5]:
        print(f"  error: {err}")
    return 0 if result["status"] in ("ok", "partial") else 1


if __name__ == "__main__":
    raise SystemExit(main())
