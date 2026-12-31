# Scoring, confidence and signal specification

## 1. Opportunity score (0–100)

Configurable weights (`backend/config/weights.json`, env `HUNTER_*` for thresholds):

| Component key | Default weight | What it measures |
|---|---|---|
| `volume_liquidity` | 20 | Direction-aligned volume energy across timeframes (RVOL, acceleration, OBV slope, divergence) + order-book imbalance (20%) + CVD (15%) when available |
| `market_structure` | 20 | Weighted structure bias aligned with direction (trend HH/HL, BOS, CHOCH, sweep, false breakout); higher timeframes weigh more |
| `technicals` | 15 | EMA stack, RSI, MACD histogram, VWAP side, ADX/DI, momentum acceleration per timeframe |
| `derivatives` | 15 | OI change vs price, funding crowding, long/short ratio (only when the venue provides data) |
| `multi_timeframe` | 15 | Agreement ratio × 100, bonus when 4h and 1h agree, penalty when 4h opposes |
| `market_regime` | 10 | BTC trend, volatility regime, risk-off, correlation with BTC |
| `data_quality` | 5 | Timeframes present, history depth (≥200 bars), candle freshness, missing indicators |

Rules:

- Each component produces `score` (0–100), `reasons[]`, `warnings[]`, `metrics{}`, `available`.
- **Unavailable components are excluded** and the remaining weights are renormalised; the breakdown
  lists this explicitly (`"Técnica: excluded (data unavailable) — weights renormalised"`).
- `total = Σ(weight_i × score_i) / Σ(weight_i)` over available components, rounded to 1 decimal.
- Categories: **90–100 Exceptional · 80–89 Very Strong · 70–79 Strong · 60–69 Moderate · <60 No
  actionable signal.**
- The `ScoreBreakdown.disclaimer` states explicitly: *"Opportunity score measures evidence strength
  only. It is NOT a win probability."*

## 2. Model confidence (0–95)

Computed separately from the score:

```
confidence = 0.40 × data_quality_score
           + 0.35 × (timeframe_agreement × 100)
           + 0.25 × consistency
consistency = max(0, 100 − 1.2 × std(component scores))
```

- −10 if data is stale (freshness > 900 s).
- Capped at **95** (never claims certainty).
- Notes list unavailable inputs and stale data.

## 3. Timeframes

`5m, 15m, 30m, 1h, 2h, 4h`. Weights: 0.5, 0.75, 1.0, 1.25, 1.5, 2.0.

Per-timeframe signed score (−100…+100) = `0.40 × structure_bias + 0.30 × technical_bias + 0.30 × volume_bias`.
Bias thresholds: `≥ +15` bullish, `≤ −15` bearish, otherwise neutral.

Signal direction = sign of the weighted multi-timeframe net score. Agreement = supporting weight /
total weight. Defaults: `min_score = 65`, `min_agreement = 0.5` (both configurable).

## 4. Signal states

| State | Meaning |
|---|---|
| `EARLY` | Structure not yet broken on higher timeframes; early accumulation/momentum evidence with volume |
| `CONFIRMED` | Break of structure on 1h or 4h (or CHOCH with confirming structure for reversals) |
| `CONTINUATION` | Trend aligned across 4h and 1h without a fresh break |
| `REVERSAL` | CHOCH on 1h against the 4h trend (counter-trend candidate — flagged as riskier) |
| `INVALIDATED` | Lifecycle evaluation found an opposite break of structure |

Lifecycle statuses: `ACTIVE → TP1 → TP2 → TP3`, or `SL`, `INVALIDATED`, `EXPIRED`.

## 5. Trade plan construction

Using the planning timeframe (1h by default, fallback 15m):

- **Entry zone**: from current price back toward the nearest support (LONG) / resistance (SHORT)
  within 1 ATR, otherwise 0.6 ATR depth; minimum zone width 0.2 ATR.
- **Stop loss**: structural swing beyond the zone minus/plus 0.25 ATR, or 1.5 ATR below/above the
  zone edge — whichever is safer; capped so risk never exceeds 3 ATR or 6% of price.
- **Targets**: `entry_mid ± rr_target × risk` with default `rr_targets = [1.5, 2.5, 4.0]`.
- **Risk/reward**: reported for TP1 (`abs(tp1 − entry_mid) / risk`).
- **Holding period**: guidance from the dominant timeframe (e.g. 1h → 4–12 hours, 4h → 1–4 days).
- **Chase guard**: `price_extended()` flags prices that moved > 0.5 ATR beyond the entry zone
  (shown in the backtester and available to API consumers) — signals are not meant to be chased.

## 6. Signal document fields

`id, created_at, updated_at, symbol, exchange, market_type, direction, state, status,
opportunity_score, category, confidence, price, plan{entry_low, entry_high, entry_mid, stop_loss,
tp1, tp2, tp3, risk_reward, risk_pct, atr, rr_targets}, holding_period, timeframes_supported,
timeframe_bias, evidence{component → {score, reasons, warnings, metrics, available}},
score_breakdown{components, explanation, weights_used, confidence, confidence_notes, disclaimer},
btc_condition{...}, data_freshness_sec, invalidation_conditions[], reasons_for_signal[],
reasons_signal_may_fail[], news_items[]`.

`reasons_signal_may_fail` is always populated with real warnings from the evidence (divergences,
crowded funding, opposing timeframes, early-setup risk, etc.) — never a guarantee language.

## 7. Backtest methodology

- Signals evaluated on bar *i* using only data ≤ *i* (all indicators are causal; structure uses a
  rolling window).
- Pending order becomes active from bar *i+1*; limit fill inside the entry zone; if the bar opens
  far beyond the zone the trade is skipped (no chasing).
- Exits: conservative SL-first if stop and target share a bar; partial scale-out 40% TP1 / 30% TP2 /
  30% TP3; stop moves to breakeven after TP1; max holding bars timeout; fees (default 5 bps/side),
  slippage (3 bps) and funding (1 bp per 8h, swap only) applied.
- Metrics: sample size (+ `sample_adequate` flag at ≥30), win rate, profit factor, average return,
  expectancy, average win/loss, max drawdown, total return, average bars held.
- Walk-forward: `min_score` grid chosen on each training fold, evaluated only on the next fold
  (out-of-sample); OOS trades aggregated and reported separately.
