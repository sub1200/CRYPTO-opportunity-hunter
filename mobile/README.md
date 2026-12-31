# Crypto Opportunity Hunter AI — Android client (Flutter)

Dark, Arabic/English (RTL) Android app for the Crypto Opportunity Hunter engine.

## Quick build

```bash
# from mobile/
bash scripts/bootstrap_android.sh   # generates android/ + patches desugaring & permissions
flutter pub get
flutter build apk --release
# → build/app/outputs/flutter-apk/app-release.apk
```

Requires Flutter (stable) + Android SDK + JDK 17. See `../docs/ANDROID_BUILD.md` for full setup.

## Data sources (Settings tab)

1. **GitHub artifacts** (default, no server): reads JSON published by the GitHub Actions scan from
   `https://raw.githubusercontent.com/SUB1200/crypto-opportunity-hunter/main/docs/data/latest.json`.
2. **Analysis engine API**: point to your Kali server, e.g. `http://192.168.1.20:8000`
   (Android emulator: `http://10.0.2.2:8000`).

## Screens

- **Dashboard** — market condition (BTC trend, volatility, risk-off), data connection status,
  strongest opportunities, active signals, signal quality, quick access.
- **Opportunities** — tabs: All / LONG / SHORT, sorted by score.
- **Scanner** — searchable market list (price, 24h change, volume), exchange filter, sort toggle.
- **Coin details** — interactive candlestick chart (tap/drag/pinch), multi-timeframe analysis
  (structure, BOS/CHOCH/sweep, RSI/ADX/RVOL), score breakdown, derivatives, BTC regime, news.
- **Signal details** — full trade plan, reasons, reasons it may fail, invalidation conditions,
  score breakdown, BTC condition, news.
- **Watchlist**, **Signal history**, **Backtesting statistics** (paper + walk-forward + equity curve),
  **Risk management** (position-size calculator), **Alert settings** (threshold + history),
  **Exchange settings** (local exchange filter), **Settings** (language, data source, URLs, refresh
  interval), **Notifications**.

## Structure

```
lib/
  main.dart · app.dart
  core/      config.dart · theme.dart · i18n.dart · format.dart
  models/    models.dart
  services/  prefs.dart · repository.dart · notifier.dart
  state/     app_state.dart
  widgets/   common.dart · signal_card.dart · opportunity_tile.dart · candle_chart.dart · line_chart.dart
  screens/   root_shell · dashboard · opportunities · coin_detail · signal_detail · scanner ·
             exchange_settings · alert_settings · watchlist · history · performance ·
             risk_management · settings · notifications
```

## Notes

- Analysis only — the app never trades, never asks for exchange keys.
- System notifications are local (`flutter_local_notifications`); no push server is required.
- The app shows honest empty states when data is missing (no placeholder signals or fake charts).
