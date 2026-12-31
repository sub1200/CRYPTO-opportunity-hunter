#!/usr/bin/env python3
"""Initialise the SQLite database and print table row counts."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hunter import db  # noqa: E402
from hunter.config import get_settings  # noqa: E402


def main() -> None:
    settings = get_settings()
    conn = db.init_db()
    print(f"database: {settings.db_path}")
    for table in ("signals", "scans", "markets", "notifications", "paper_trades",
                  "backtests", "news_items", "analysis_snapshots"):
        count = conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
        print(f"  {table:<20} {count}")
    print("artifacts dir:", settings.artifact_dir)


if __name__ == "__main__":
    main()
