# Known limitations & free-tier usage

Honest list of what the system can and cannot do, plus estimated zero-budget resource usage.

## 1. By design

- **Analysis only.** No order placement, no withdrawals, no transfers. No exchange trading keys are
  requested, read or stored — only public endpoints are used.
- **Scores are not probabilities.** The 0–100 opportunity score measures the strength of collected
  evidence. Model confidence is a separate 0–95 number. Neither is a win probability.
- **No fabricated data.** If a venue does not expose open interest, funding, order-book depth,
  CVD or liquidations, the field is reported as `unavailable` and the scoring component is excluded
  with weights renormalised.
- **Data source labels.** Every analysis carries exchange, market type and the age of the newest
  candle; signals include `data_freshness_sec`.

## 2. Scheduling and infrastructure

- GitHub Actions cron is **best-effort**: runs are often delayed 5–20 minutes, can be skipped under
  load, and scheduled workflows are disabled after 60 days of repository inactivity.
- It is **not a 24/7 server**. The app displays the last scan time and status so stale data is visible.
- No fake uptime pings or artificial traffic are used anywhere.
- State between ephemeral runners is carried in `docs/data/state.json`; if that file is deleted,
  signal continuation and alert dedup reset for one run (duplicate alerts possible once).

## 3. Free-tier estimates

| Resource | Free allowance | Estimated usage here |
|---|---|---|
| GitHub Actions (public repo) | free standard runners (fair use) | ~70 runs/day × 1–4 min ≈ 70–280 min/day worst case; lower with smaller `HUNTER_MAX_SYMBOLS` |
| GitHub Actions (private repo) | 2,000 min/month | a 20-min cadence may exceed the monthly quota → use a 60-min cron or manual runs |
| GitHub Pages (optional) | 1 GB storage, ~100 GB/month soft bandwidth | `docs/data` ~0.4–1 MB per scan, overwritten each run; git history grows ~0.2–0.5 MB/day |
| Exchange public APIs | rate-limited per IP | CCXT `enableRateLimit`; ~25 symbols × 6 timeframes ≈ 150 OHLCV calls + extras per scan |
| Telegram Bot API | free | a few messages per new signal/event |
| Database | SQLite (file) / `state.json` | < few MB |

## 4. Data & analysis limitations

- **5m/15m depth**: exchanges often cap history (~500–1500 candles), so higher-timeframe EMA200 can
  be short on some venues → `data_quality` is reduced and flagged.
- **Derivatives availability**: spot markets have no derivatives component (excluded cleanly).
  For swaps, open-interest history, funding and long/short ratio depend on the venue; liquidation
  data is generally not public and is labelled unavailable.
- **Order book & CVD**: order-book imbalance uses a single snapshot (not depth history); CVD needs
  trade-side data and is skipped otherwise; both are optional in scoring.
- **Multi-timeframe agreement**: timeframes are not required to agree; disagreement lowers the
  agreement ratio (and confidence) and is displayed explicitly.
- **News**: keyword-based deterministic classification (`confirmed` / `rumor` / `unverified`) and
  simple sentiment. It is not a fact-checker; always open the source URL. Conflicting reports are
  flagged, not resolved.
- **Backtests**: event-driven with next-bar execution, fees, slippage and funding. Conservative
  assumption: if stop loss and a target are both inside the same candle, the stop is assumed first;
  same-bar exits after entry are not simulated (first exit check is on the next candle). Results
  are historical simulations — sample sizes below 30 are explicitly flagged as not meaningful.
- **Paper trading** is a simplified forward test (full position, no partial scaling), also without
  real funds.

## 5. App limitations

- Android only (APK). iOS is not built.
- Chart candles come from `charts.json` (1h, top 10 symbols) in GitHub mode; live multi-timeframe
  candles and on-demand analysis need API mode.
- System notifications are local (generated while the app is running/refreshing); there is no push
  server. This is a consequence of the zero-budget constraint.
- The app talks plain HTTP to a LAN API; do not expose the API to the public internet without a
  VPN/tunnel.

## 6. Not verified in the build sandbox

- The Flutter APK build was not executed in the environment where this project was generated
  (no Flutter SDK there). Backend tests and live-data integration tests were executed and passed.
  Run `docs/ANDROID_BUILD.md` steps locally or let the `CI` workflow build a debug APK.
- Telegram delivery requires your own bot token; formatting and duplicate-prevention are unit-tested.
