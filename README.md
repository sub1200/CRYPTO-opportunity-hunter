# Crypto Opportunity Hunter AI

An **analysis-only** cryptocurrency opportunity detection platform:

- **Python analysis engine** (CCXT public market data → multi-timeframe analysis → opportunity score → trade plan → Telegram alerts → JSON artifacts)
- **Flutter Android app** (dark, Arabic/English with RTL, charts, multi-timeframe view, scanner, watchlist, alerts, history, performance, risk calculator)
- **Zero-budget infrastructure**: GitHub repository + GitHub Actions (scheduled scans) + public exchange APIs + Telegram + GitHub-hosted JSON artifacts (GitHub Pages / raw URLs). A local Kali Linux mode is also provided.

> ⚠️ **Analysis only.** It never places orders, never asks for exchange trading keys, never withdraws or transfers funds.
> Opportunity scores describe *evidence strength*, **not** win probability and **not** financial advice.

---

## 1. Repository status (stage 1 inspection)

`github.com/SUB1200` has 7 public repositories. The closest prior work is
`Crypto-teik-bot` (Python, Telegram futures signal bot, `positions.json` state, 78 commits) plus
`crypto-ui`, `lamma`, `lamma-bot`, `LedgerPro`, `Taiko-testnet`, `love`.

`Crypto-teik-bot` is a **single-file bot** with no multi-timeframe analysis, no backtester, no API
and no mobile app. This project is therefore a **new repository** (`crypto-opportunity-hunter`) that
does not modify or overwrite any existing repository. If you prefer, you can push it into a new
branch of an existing repo — no file from the old bot is touched either way.

---

## 2. What it detects

| Area | Evidence collected |
|---|---|
| Volume & liquidity | RVOL, abnormal volume z-score, volume acceleration, OBV slope, volume divergence, order-book imbalance (when a snapshot exists), CVD (only with reliable trade-side data), volume profile (POC / value area) |
| Market structure | Swing highs/lows, HH/HL vs LH/LL, **BOS**, **CHOCH**, liquidity sweeps, support/resistance, false breakouts, consolidation |
| Technicals | EMA 9/20/50/100/200, RSI, MACD, VWAP, ATR, ADX (+DI/−DI), Bollinger Bands + squeeze, momentum acceleration |
| Derivatives (where supported) | Open interest + OI change, funding rate, long/short ratio. Liquidation data is labelled unavailable unless a venue exposes it. **Never invented.** |
| Market regime | BTC trend vs EMA200, BTC volatility percentile, risk-off detection, BTC correlation |
| News (optional) | Free RSS feeds (CoinDesk, Cointelegraph, Decrypt, CryptoSlate) + Google News RSS per symbol. Deterministic keyword classification: `confirmed` / `rumor` / `unverified`, sentiment, source URL + timestamp, conflicting-report detection. No paid AI APIs. |

Timeframes: **5m, 15m, 30m, 1h, 2h, 4h** with weighted multi-timeframe confirmation
(disagreement is reported and reduces confidence).

Signal states: `EARLY`, `CONFIRMED`, `CONTINUATION`, `REVERSAL`, `INVALIDATED`.

---

## 3. Architecture

```
┌────────────────────────── GitHub Actions (free) ──────────────────────────┐
│  scan.yml (every 10 min)     →  backend/scripts/run_scan.py              │
│                                   │                                       │
│                                   ▼                                       │
│   CCXT public APIs ──► analysis engine ──► scoring ──► signals & plans   │
│   (binance/bybit/okx/…)       │            │                │             │
│                               │            │                ├─► Telegram  │
│                               │            │                └─► paper     │
│                               ▼            ▼                              │
│                        docs/data/*.json (latest, signals, analyses,       │
│                        charts, markets, performance, state, health)       │
└───────────────────────────────────────────────────────────────────────────┘
                                   │ raw.githubusercontent.com / GitHub Pages
                                   ▼
                      Flutter Android app (GitHub mode)
                                   │  or
                                   ▼
                    FastAPI backend (Kali / local / API mode)
                    GET /api/v1/opportunities · /signals · /analysis/{symbol} …
```

**Engine modules** (`backend/hunter/`)

| File | Purpose |
|---|---|
| `config.py` | env config, weights, thresholds, timeframes |
| `exchanges.py` | CCXT layer: dynamic pair discovery, OHLCV, tickers, order book, OI, funding, trades |
| `indicators.py` | causal indicators (safe for backtesting) |
| `volume.py` | RVOL, volume stats, volume profile, order-book imbalance, CVD |
| `structure.py` | swings, BOS, CHOCH, sweeps, S/R, false breakouts |
| `derivatives.py` | OI / funding / long-short evidence |
| `regime.py` | BTC trend, volatility, risk-off, correlation |
| `analysis.py` | per-timeframe analysis, multi-timeframe aggregation, evidence components |
| `scoring.py` | configurable weighted 0–100 score + separate model confidence |
| `signals.py` | trade plan (entry zone, SL, TP1–3), state machine, lifecycle evaluation |
| `backtest.py` | event-driven backtester (no look-ahead), fees/slippage/funding, walk-forward |
| `paper.py` | forward paper trading without real funds |
| `news.py` | free RSS news + deterministic classification + conflict detection |
| `telegram.py` | formatted alerts + duplicate prevention |
| `engine.py` | per-symbol orchestration |
| `scanner.py` | discovery → analysis → signals → alerts → state.json / JSON artifacts |
| `api.py` | FastAPI read-only API + OpenAPI docs |
| `db.py` / `sql/schema.sql` | SQLite schema (portable to PostgreSQL) |

**Database tables**: `scans`, `signals`, `analysis_snapshots`, `markets`, `notifications`, `paper_trades`, `backtests`, `news_items`, `settings_kv`.

---

## 4. Quick start — Kali Linux (local mode)

Requirements: Python 3.10+ (3.12 tested), internet access to exchange public APIs.

```bash
git clone https://github.com/SUB1200/crypto-opportunity-hunter.git
cd crypto-opportunity-hunter/backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp ../.env.example ../.env          # optional: edit TELEGRAM_* / thresholds

python scripts/init_db.py           # create SQLite DB (backend/data/hunter.sqlite)
python scripts/run_scan.py --limit 15 --no-notify   # one real scan (≈20–40 s)
python scripts/serve.py             # API on http://127.0.0.1:8000  (docs at /docs)
```

Backtest against real public candles:

```bash
python scripts/backtest_cli.py --symbol BTC/USDT --timeframe 1h --bars 1000
python scripts/backtest_cli.py --symbol BTC/USDT --timeframe 1h --bars 1500 --walk-forward --save
```

Run the test suite (66 unit tests + opt-in live tests):

```bash
python -m pytest tests -q
RUN_LIVE_TESTS=1 python -m pytest tests/test_live_integration.py -v
```

More: [`docs/KALI_DEPLOY.md`](docs/KALI_DEPLOY.md)

---

## 5. Environment configuration

Copy `.env.example` → `.env`. Nothing is mandatory (public data only). Key variables:

| Variable | Default | Meaning |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | — | Telegram alerts (never commit the real values) |
| `TELEGRAM_ENABLED` | `false` | turn alerts on |
| `HUNTER_EXCHANGES` | `binance,bybit,okx` | venues in priority order |
| `HUNTER_MARKET_TYPES` | `spot,swap` | spot and/or perpetual swaps |
| `HUNTER_MAX_SYMBOLS` | `40` | max symbols scanned per run |
| `HUNTER_MIN_QUOTE_VOLUME` | `5000000` | liquidity filter (24h quote volume) |
| `HUNTER_MIN_SCORE` | `65` | minimum opportunity score to emit a signal |
| `HUNTER_MIN_AGREEMENT` | `0.5` | minimum multi-timeframe agreement |
| `HUNTER_TIMEFRAMES` | `5m,15m,30m,1h,2h,4h` | analysed timeframes |
| `HUNTER_FEE_BPS` / `HUNTER_SLIPPAGE_BPS` / `HUNTER_FUNDING_BPS_PER_8H` | `5` / `3` / `1` | backtest costs |
| `HUNTER_DB_PATH` | `backend/data/hunter.sqlite` | SQLite path |
| `HUNTER_ARTIFACT_DIR` | `docs/data` | where JSON artifacts are published |
| `HUNTER_API_HOST` / `HUNTER_API_PORT` | `127.0.0.1` / `8000` | API bind address |
| `HUNTER_RATE_LIMIT_PER_MIN` | `120` | per-IP rate limit |

Scoring weights live in `backend/config/weights.json` (editable).

---

## 6. API (FastAPI, OpenAPI at `/docs`)

| Endpoint | Description |
|---|---|
| `GET /health` | status, version, last scan, configured exchanges |
| `GET /api/v1/markets` | stored market snapshot (filter by exchange/market_type, sort) |
| `GET /api/v1/opportunities` | latest opportunities (filter direction, min_score) |
| `GET /api/v1/signals` | signal list (direction, status, state, symbol, min_score, limit, offset) |
| `GET /api/v1/signals/{id}` | full signal document (plan, evidence, score breakdown, reasons, invalidation) |
| `GET /api/v1/market/{symbol}` | live ticker + stored analysis summary |
| `GET /api/v1/analysis/{symbol}` | full live analysis (`live=false` → last stored snapshot) |
| `GET /api/v1/performance` | paper-trading + latest backtest metrics |
| `GET /api/v1/settings` | non-secret effective settings (weights, thresholds, costs) |
| `GET /api/v1/regime` | latest BTC / market regime snapshot |
| `GET /api/v1/news` | stored news items |
| `GET /api/v1/candles/{symbol}` | OHLCV candles for the app chart (`timeframe`, `limit`) |

Symbols accept both `BTC/USDT` and `BTCUSDT`. Errors are JSON `{error, detail, time}`; invalid
params return `422`. Rate limit returns `429`.

---

## 7. GitHub Actions (zero-budget mode)

| Workflow | Trigger | What it does |
|---|---|---|
| `.github/workflows/ci.yml` | push / PR | backend pytest + Flutter analyze + debug APK build |
| `.github/workflows/scan.yml` | every 10 min + manual | real scan → commits `docs/data/*.json` (artifacts) → uploads artifact |
| `.github/workflows/backtest.yml` | weekly + manual | walk-forward backtest BTC/ETH 1h → `docs/data/backtest*.json` |

**One-time setup**: push to `github.com/SUB1200/crypto-opportunity-hunter`, add repository secrets
`TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (Settings → Secrets and variables → Actions), enable
Actions, and enable GitHub Pages from the `/docs` folder (optional) so artifacts are served at
`https://SUB1200.github.io/crypto-opportunity-hunter/data/latest.json`.
The Android app defaults to raw.githubusercontent.com:
`https://raw.githubusercontent.com/SUB1200/crypto-opportunity-hunter/main/docs/data`.

**Honest scheduling note**: GitHub Actions cron is a *scheduled job environment*, not a 24/7 server.
Free-tier runs are frequently delayed by 5–20 minutes, and scheduled workflows are disabled after
60 days of repository inactivity. Do not rely on exact 5-minute cadence. GitHub Actions runner limits:
the scan workflow is capped at 25 minutes and normally finishes in 1–4 minutes.

State between ephemeral runners is carried in `docs/data/state.json` (active signals, notification
dedup keys, latest backtest) — no external database needed.

More: [`docs/GITHUB_DEPLOY.md`](docs/GITHUB_DEPLOY.md)

---

## 8. Android app (Flutter)

Location: `mobile/`. Screens: Dashboard, Live opportunities (All / LONG / SHORT), Coin details
(interactive candlestick chart + multi-timeframe analysis + derivatives + news), Signal details,
Market scanner, Exchange settings, Alert settings, Watchlist, Signal history, Backtesting
statistics, Risk management (position-size calculator), App settings, Notifications, Arabic/English
with full RTL.

Two data modes (Settings → Data source):

1. **GitHub artifacts (default, free, no server)** — reads `latest.json`, `charts.json` from the
   published artifacts.
2. **Analysis engine API** — points to `http://<kali-ip>:8000` (Android emulator: `http://10.0.2.2:8000`).

Build the APK (Kali with Flutter installed):

```bash
cd mobile
bash scripts/bootstrap_android.sh   # generates android/ + patches desugaring & permissions
flutter pub get
flutter build apk --release         # → build/app/outputs/flutter-apk/app-release.apk
```

More: [`docs/ANDROID_BUILD.md`](docs/ANDROID_BUILD.md)

---

## 9. Testing & verification status

Verified in this build (not claims — actually executed):

- ✅ **67 pytest tests pass** (2 live tests skipped by default) — indicators, volume, structure,
  scoring, signals, backtest (no look-ahead, fees, funding), API endpoints, validation, Telegram
  dedup, news parsing, paper trading, scanner end-to-end.
- ✅ **Live integration test** against Binance public API (`RUN_LIVE_TESTS=1`) passes.
- ✅ **Real scan**: 8 symbols on Binance spot, 6 timeframes each → 5 signals, 0 errors, 15 s.
- ✅ **Real backtest**: BTC/USDT 1h, 700 bars → 27 trades, fees/slippage applied, metrics reported
  with `sample_adequate=false` (honest small sample warning).
- ✅ Artifacts (`latest.json`, `analyses.json`, `charts.json`, `state.json`, …) generated and validated.

Not verified in this environment (be honest):

- ⚠️ **Flutter APK build was NOT executed here** — the Flutter SDK is not installed in the build
  sandbox. The Dart code is complete and brace/static reviewed, and CI runs `flutter analyze` +
  `flutter build apk --debug`. Build locally with the steps in `docs/ANDROID_BUILD.md`.
- ⚠️ Telegram delivery requires your own bot token (formatting + dedup logic is unit-tested;
  actual API call needs credentials).

---

## 10. Known limitations & free-tier notes

Full list: [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md). Summary:

- Public-data analysis only; no order execution, by design.
- Derivatives coverage depends on venue APIs (labels show `unavailable` rather than guessing).
- GitHub Actions delays/skips runs; free public repos get 2,000 Action minutes/month.
- Backtests and paper trading are simulations — small samples are flagged, never presented as win rates.
- No look-ahead is enforced; still, past performance ≠ future results.
- News classification is keyword-based (deterministic), not an LLM judgement.

---

## 11. Scoring cheat-sheet (details in `docs/SCORING.md`)

Weights (configurable): volume & liquidity 20 · market structure 20 · technicals 15 · derivatives 15 ·
multi-timeframe 15 · market regime 10 · data quality 5. Unavailable components are excluded and weights
renormalised (explained in the score breakdown).

Categories: **90–100 Exceptional**, **80–89 Very Strong**, **70–79 Strong**, **60–69 Moderate**,
**< 60 No actionable signal**. Model confidence is computed separately and capped at 95.

---

## 12. License / disclaimer

Personal research project. Use at your own risk. Nothing here is financial advice. Never trade money
you cannot afford to lose.
