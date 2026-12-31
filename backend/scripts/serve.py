#!/usr/bin/env python3
"""Run the Crypto Opportunity Hunter AI API server.

Usage: python backend/scripts/serve.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn  # noqa: E402

from hunter.api import create_app  # noqa: E402
from hunter.config import get_settings  # noqa: E402


def main() -> None:
    settings = get_settings()
    app = create_app(settings=settings)
    uvicorn.run(app, host=settings.api_host, port=settings.api_port, log_level="info")


if __name__ == "__main__":
    main()
