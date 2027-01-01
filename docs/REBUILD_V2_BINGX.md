# Crypto Opportunity Hunter v2 — Rebuild Plan

## Product direction

BingX is the first exchange integration for both Spot and USDT-M perpetual Futures. The existing analysis engine remains available during the migration; new execution capabilities are isolated from analysis and disabled by default.

## Target architecture

1. **Market data layer**
   - BingX REST for initial snapshots, symbol metadata, historical candles, and recovery after disconnects.
   - BingX public WebSocket streams for live trades, ticker, book ticker, depth, and kline updates.
   - Separate Spot and USDT-M Swap adapters; normalize symbols and timestamps at the boundary.
   - Bounded in-memory cache with freshness timestamps, reconnect/backoff, heartbeat handling, and rate-limit aware REST fallback.
2. **Analysis layer**
   - Incremental candle/indicator updates; do not refetch/recalculate unchanged history on every tick.
   - Parallel symbol analysis with bounded concurrency, request coalescing, and per-stage latency metrics.
   - Keep score, confidence, historical win rate, and realized performance as distinct metrics.
3. **Application API**
   - Live market snapshot and stream endpoints, scan status, freshness, signal lifecycle, and health diagnostics.
   - Persist durable state in SQLite initially; define a repository interface so PostgreSQL/Redis can be added if a continuously hosted backend is later selected.
   - Mobile app consumes the API, not periodically committed GitHub JSON, for live operation. GitHub artifacts remain a fallback/demo distribution path.
4. **Trading validation**
   - Paper trading first, then BingX demo/VST Futures where the account/API supports it.
   - Spot demo availability must be verified separately; do not assume the Futures VST environment covers Spot.
   - Real trading is a separate, explicit opt-in module. It requires a server-side secrets store, read-only connection first, then narrowly scoped Spot/Futures trade permissions. No withdrawal or transfer permissions.
   - Every order is idempotent, persisted, reconciled against exchange order/position state, and protected by notional, leverage, daily-loss, and max-open-position limits.
   - No live order is sent without a separate user confirmation. AI recommendations never bypass the risk engine.
5. **On-demand AI assistant**
   - AI is invoked only when requested.
   - It receives normalized market facts and deterministic engine output, not raw credentials.
   - It proposes a plan with entry, invalidation, stop, targets, size, fees, and risk. It cannot place orders directly.
   - Execution, if enabled later, is a separate confirmation and risk-gate operation.

## Delivery stages

### Stage 1 — Exchange and data foundation
- Make BingX the default configured exchange for Spot and Swap.
- Verify CCXT market discovery, ticker, and OHLCV behavior for each product.
- Add native public WebSocket ingestion, health/freshness metrics, and REST recovery.
- Benchmark 20/50/100 symbol scans and publish measured latency.

### Stage 2 — Faster analysis
- Bounded parallel analysis, per-symbol request reuse, incremental indicators, and cache invalidation.
- Add tests for concurrency limits, stale cache, disconnect recovery, duplicate events, and rate limiting.

### Stage 3 — Trading test lab
- Improve paper trading with exchange-like fees, slippage, partial fills, and funding.
- Add demo/test environment integration where officially supported.
- Build a trade journal and performance dashboard (expectancy, profit factor, max drawdown, Sharpe, sample size).

### Stage 4 — On-demand AI
- Add user-triggered analysis and trade-plan generation.
- Add explicit approval UI and deterministic risk checks.
- No autonomous continuous trading.

### Stage 5 — Optional live execution
- Only after test-lab acceptance and account eligibility confirmation.
- Keep API secrets on the backend, never in the APK, repository, logs, or analytics.
- Enforce no-withdrawal/no-transfer permissions and emergency stop.
- Start disabled; require explicit opt-in and per-order confirmation.

## Acceptance criteria

- Live price freshness and stream connection status are visible in the app.
- A dropped WebSocket reconnects with bounded exponential backoff and backfills missing candles via REST.
- No malformed, duplicate, or out-of-order candle is allowed to corrupt analysis state.
- Scan speed is benchmarked against the current sequential baseline; no unmeasured speed claims.
- Paper, demo, and live results are stored and displayed separately.
- A live order cannot be submitted without user confirmation and risk-gate approval.
- All new features have automated tests; CI must pass before merge.

## Exchange and regional eligibility

BingX API documentation describes public REST/WebSocket market data, Spot and USDⓢ-M Futures APIs, and a VST simulated environment for USDⓢ-M Futures. Product availability and account eligibility can vary by jurisdiction and service. The application must not attempt to bypass geographic, identity, sanctions, or platform restrictions. Confirm the user's account eligibility and applicable product availability directly with BingX before enabling private account or order endpoints.

## Official references

- https://developers.bingx.com/
- https://bingx.com/en/support/articles/18616918524175
- https://github.com/BingX-API/api-ai-skills
