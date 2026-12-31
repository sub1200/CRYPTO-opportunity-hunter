# GitHub deployment (zero-budget, scheduled scans)

This guide pushes the project to `github.com/SUB1200/crypto-opportunity-hunter` and turns on the
free scheduled pipeline. Nothing here needs a credit card.

## 1. Create the repository

```bash
cd crypto-opportunity-hunter
git init -b main
git add .
git commit -m "feat: initial Crypto Opportunity Hunter AI (engine + Flutter app)"
git remote add origin https://github.com/SUB1200/crypto-opportunity-hunter.git
git push -u origin main
```

> If the repository already exists, create it empty on GitHub first (no README) to avoid conflicts.
> The project is a **new** repository — the old `Crypto-teik-bot` is never touched.

Check `.gitignore` before pushing: `.env`, `backend/data/`, `*.sqlite`, `mobile/build/` are ignored.
**Never commit real Telegram tokens or exchange keys.**

## 2. Secrets (Telegram alerts)

Repository → **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Example | Required |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | `123456789:ABCdef...` | for alerts |
| `TELEGRAM_CHAT_ID` | `123456789` | for alerts |

To find your chat id: send a message to your bot, then open
`https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `"chat":{"id": ...}`.

Without secrets, the scan still runs — it just publishes JSON without Telegram alerts.

## 3. Workflows

| Workflow | Schedule | Notes |
|---|---|---|
| `CI` | push / PR | runs 67 backend tests; analyzes + builds a debug APK with Flutter (Linux runner) |
| `Market Scan` | `*/10 * * * *` + manual | runs `backend/scripts/run_scan.py`, commits `docs/data/*.json` |
| `Backtest` | Sundays 03:15 UTC + manual | walk-forward backtests for BTC/USDT and ETH/USDT 1h |

First run manually: **Actions → Market Scan → Run workflow** (set `limit` to e.g. `25`).

Permissions needed: `contents: write` (already set in the workflow) so the job can commit artifacts.

## 4. Published artifacts (what the Android app reads)

After a scan, `docs/data/` contains:

| File | Content |
|---|---|
| `latest.json` | everything the dashboard needs (opportunities, active signals, history, markets, news, analyses, performance, market condition) |
| `opportunities.json`, `signals.json`, `markets.json`, `performance.json` | focused subsets |
| `analyses.json` | per-symbol multi-timeframe analysis for the top 20 |
| `charts.json` | 1h OHLCV candles for the top 10 symbols (interactive chart) |
| `state.json` | persistence carried between ephemeral runners (active signals, notification dedup, latest backtest) |
| `backtest.json`, `backtest_BTC_USDT_1h.json`, … | walk-forward backtest results |
| `health.json` | last scan status |

Two ways to serve them to the app:

1. **raw.githubusercontent.com (default, no setup)**
   `https://raw.githubusercontent.com/SUB1200/crypto-opportunity-hunter/main/docs/data/latest.json`
   Already the app's default artifacts base URL.
2. **GitHub Pages**: Settings → Pages → Source: *Deploy from a branch* → Branch `main`, folder `/docs`.
   Then `https://SUB1200.github.io/crypto-opportunity-hunter/data/latest.json` also works (set that as
   the artifacts URL in the app if you prefer). Free for public repos.

## 5. Free-tier limits you should know (be realistic)

- **Actions minutes**: public repositories get free standard runners (2,000 minutes/month for private
  repos; public repos are free but still subject to fair-use and concurrency limits). A scan of 25
  symbols takes ~1–4 minutes; a 10-minute cadence is ~144 runs/day → still comfortable for public repos.
- **Schedule reliability**: GitHub cron is best-effort. Expect 5–20 minute delays, occasional skipped
  runs, and automatic disabling of schedules after 60 days without repository activity (push a commit
  or re-enable from the Actions tab).
- `concurrency: group: market-scan` prevents two scans from overlapping.
- **Exchange rate limits**: public endpoints are respected via CCXT `enableRateLimit`; the default
  `HUNTER_MAX_SYMBOLS=25` keeps the scan fast (well under the 25-minute job timeout).
- **GitHub Pages** (optional): 1 GB site size, ~100 GB/month soft bandwidth — these JSON files are a
  few hundred KB per scan; the git history grows slowly (artifacts are overwritten, not appended).

## 6. If you want to change the schedule

Edit `.github/workflows/scan.yml` → `cron: "*/10 * * * *"`. GitHub's minimum interval is 5 minutes,
but a 10–20 minute cadence is the practical choice for free-tier reliability and exchange limits.

## 7. State between runs

Runners are ephemeral. Every scan:

1. loads `docs/data/state.json` (active signals, notification dedup keys, latest backtest) into the
   local SQLite DB;
2. evaluates signal lifecycle (entry reached / TP / SL / invalidated), updates signals, sends
   Telegram alerts (deduplicated);
3. publishes fresh JSON and rewrites `state.json`.

So duplicate alerts are suppressed across runs, and a signal keeps progressing until TP3/SL/invalidated.

## 8. Forking / renaming

If your repository name or username changes, update:

- `mobile/lib/core/config.dart` → `githubOwner`, `githubRepo`
- `.github/workflows/*.yml` (no repo name hard-coded, but keep the workflow files)
- README links (optional)

## 7. Runner region note (important)

GitHub-hosted runners run in the US (Azure), and **Binance and Bybit block US IPs**
(`451 Restricted location` / `403 CloudFront`). The workflow therefore scans **OKX + Gate**:

```yaml
HUNTER_EXCHANGES: "okx,gate"
```

Verified from a GitHub runner: `okx`, `gate`, `kucoin`, `bitget`, `kraken`, `coinbase` → 200;
`binance` → 451; `bybit` → 403. (Bitget spot also rejects the 30m/2h timeframes and lists
tokenized stocks, so it was dropped.)

A scan of 25 symbols takes ~70–90 s on a runner. If you run the backend on a non-US VPS/Kali,
you can use `HUNTER_EXCHANGES="binance,bybit"` there — see `docs/KALI_DEPLOY.md`.
