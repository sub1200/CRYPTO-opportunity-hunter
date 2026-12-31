# API reference

Run: `python backend/scripts/serve.py` → interactive OpenAPI docs at `http://127.0.0.1:8000/docs`
(spec: `/openapi.json`). All endpoints are **GET** and read-only.

## Conventions

- Symbols: `BTC/USDT` or `BTCUSDT` (auto-normalised). Perpetual symbols keep the CCXT form
  `BTC/USDT:USDT` on swap markets.
- Errors: JSON `{"error": "...", "detail": "...", "time": "..."}` with proper HTTP codes
  (`404` not found, `422` validation, `429` rate limited, `502` exchange failure, `500` internal).
- Rate limit: per-IP sliding window (`HUNTER_RATE_LIMIT_PER_MIN`, default 120/min) → `429`.
- All responses include ISO-8601 UTC timestamps (`Z`).

## Endpoints

### `GET /health`
```json
{
  "status": "ok",
  "version": "1.0.0",
  "time": "2026-12-31T13:32:27Z",
  "database": "ok",
  "last_scan": {"id": 2, "started_at": "...", "finished_at": "...", "status": "ok",
                 "symbols_scanned": 6, "opportunities": 6, "signals_new": 0, "errors": [], "meta": {}},
  "exchanges_configured": ["binance"],
  "market_types": ["spot"],
  "timeframes": ["15m", "1h", "4h"],
  "telegram_enabled": false,
  "disclaimer": "Analysis only. Not financial advice. No automatic trading."
}
```

### `GET /api/v1/markets`
Query: `exchange`, `market_type`, `limit` (1–500, default 50), `sort` (`quote_volume_24h` default,
`change_24h`, `price`, `symbol`).
Returns `{count, generated_at, items:[{symbol, exchange, market_type, price, change_24h, quote_volume_24h, updated_at}]}`.

### `GET /api/v1/opportunities`
Query: `direction` (`LONG`/`SHORT`), `min_score`, `limit` (1–200).
Returns the latest scan's opportunities sorted by score. Each item:
`{symbol, exchange, market_type, price, score, category, confidence, direction, state, has_signal,
timeframes_supported, score_breakdown, generated_at}`.

### `GET /api/v1/signals`
Query: `direction`, `status` (`ACTIVE|TP1|TP2|TP3|SL|INVALIDATED|EXPIRED`), `state`
(`EARLY|CONFIRMED|CONTINUATION|REVERSAL|INVALIDATED`), `symbol`, `min_score`, `limit` (1–200), `offset`.
Returns `{count, total, limit, offset, items:[summary rows]}`.

Summary row fields: `id, created_at, updated_at, symbol, exchange, market_type, direction, state,
status, opportunity_score, confidence, price, entry_low, entry_high, stop_loss, tp1, tp2, tp3,
risk_reward, atr, holding_period, timeframes_supported, data_freshness_sec, category`.

### `GET /api/v1/signals/{id}`
Full signal document (see `docs/SCORING.md` §6). `404 {"error":"signal_not_found"}` if unknown.

### `GET /api/v1/market/{symbol}`
Query: `exchange`, `market_type`.
Live ticker + stored analysis summary:
`{symbol, exchange, market_type, price, change_24h, high_24h, low_24h, quote_volume_24h, updated_at,
analysis_summary:{score, category, direction, confidence, state, generated_at}}`.

### `GET /api/v1/analysis/{symbol}`
Query: `exchange`, `market_type`, `live` (default `true`).
- `live=true` → runs the full multi-timeframe analysis now (cached 60 s per symbol).
- `live=false` → returns the last stored snapshot.

Response: `{symbol, exchange, market_type, generated_at, price, direction, score, category,
confidence, state, score_breakdown, aggregation, timeframes{tf → TimeframeView}, derivatives,
btc_regime, signal (or null), news[], data_freshness_sec, thresholds}`.

`TimeframeView`: `{timeframe, bias, strength, signed_score, indicators{}, structure{}, volume{},
technicals{}, unavailable[], last_candle_ts, bars, price}`.

### `GET /api/v1/performance`
`{generated_at, paper:{total_trades, open_trades, closed_trades, wins, losses, win_rate,
average_pnl_pct, sample_adequate, note}, backtest:{...latest saved backtest...}, disclaimer}`.

### `GET /api/v1/settings`
Non-secret effective configuration: timeframes, exchanges, thresholds, weights, timeframe weights,
RR targets, costs, telegram_enabled, analysis_only, automatic_trading:false. **No tokens/keys.**

### `GET /api/v1/regime`
Latest stored BTC/market regime: `{generated_at, regime:{available, market_condition, btc_trend,
btc_change_1h_pct, btc_change_24h_pct, volatility_regime, risk_off, correlation_with_btc, reasons[]}}`.

### `GET /api/v1/news`
Query: `symbol`, `limit` (1–100). Items: `{id, published_at, source, title, url, symbols,
classification, sentiment, summary, fetched_at}`.

### `GET /api/v1/candles/{symbol}`
Query: `exchange`, `market_type`, `timeframe` (`5m|15m|30m|1h|2h|4h`), `limit` (20–500).
Returns `{symbol, exchange, market_type, timeframe, generated_at, candles:[[ts, open, high, low, close, volume], ...]}`.

## Example session

```bash
BASE=http://127.0.0.1:8000
curl -s $BASE/health | jq '.status, .last_scan.status'
curl -s "$BASE/api/v1/opportunities?direction=LONG&min_score=65" | jq '.items[] | {symbol, score, category}'
curl -s "$BASE/api/v1/signals?status=ACTIVE&limit=5" | jq '.items[].symbol'
curl -s "$BASE/api/v1/signals/<id>" | jq '.plan'
curl -s "$BASE/api/v1/analysis/ETHUSDT?exchange=binance&market_type=spot" | jq '.score, .signal.state'
```

## Security notes

- Read-only; no endpoint mutates exchange state.
- No trading credentials are accepted or stored; Telegram token lives only in server env.
- `GET /api/v1/settings` never exposes secrets.
