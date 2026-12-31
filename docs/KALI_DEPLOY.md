# Kali Linux deployment (local fallback mode)

This runs the analysis engine and API on your own Kali machine — useful when GitHub Actions is
delayed or you want live `/api/v1/analysis/{symbol}` access from the phone on the same LAN.

## 1. Prerequisites

- Kali Linux with Python 3.10+ (`python3 --version`)
- Internet access to public exchange APIs (Binance, Bybit, OKX, …)
- Optional: Flutter SDK (only if you want to build the APK on Kali)

```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip git
```

## 2. Install

```bash
git clone https://github.com/SUB1200/crypto-opportunity-hunter.git
cd crypto-opportunity-hunter/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 3. Configure (optional)

```bash
cp ../.env.example ../.env
nano ../.env
```

Useful values for local use:

```dotenv
HUNTER_EXCHANGES=binance,bybit
HUNTER_MARKET_TYPES=spot,swap
HUNTER_MAX_SYMBOLS=25
HUNTER_TIMEFRAMES=15m,1h,4h
HUNTER_MIN_SCORE=65
HUNTER_API_HOST=0.0.0.0
HUNTER_API_PORT=8000
# TELEGRAM_BOT_TOKEN=...
# TELEGRAM_CHAT_ID=...
# TELEGRAM_ENABLED=true
```

## 4. First scan + API

```bash
python scripts/init_db.py
python scripts/run_scan.py --limit 15 --no-notify
python scripts/serve.py
```

Open `http://127.0.0.1:8000/docs` for the interactive OpenAPI documentation.

Useful calls:

```bash
curl -s http://127.0.0.1:8000/health | jq
curl -s "http://127.0.0.1:8000/api/v1/opportunities?limit=10" | jq
curl -s "http://127.0.0.1:8000/api/v1/signals?direction=LONG&min_score=65" | jq
curl -s "http://127.0.0.1:8000/api/v1/analysis/BTCUSDT?exchange=binance&market_type=spot" | jq '.score, .signal.plan'
```

## 5. Scheduled scanning on Kali

### Option A — cron (simplest)

```bash
crontab -e
```

Add (adjust paths):

```cron
*/5 * * * * cd /home/kali/crypto-opportunity-hunter/backend && /home/kali/crypto-opportunity-hunter/backend/.venv/bin/python scripts/run_scan.py >> /home/kali/hunter-scan.log 2>&1
```

### Option B — systemd timers

`/etc/systemd/system/hunter-scan.service`

```ini
[Unit]
Description=Crypto Opportunity Hunter scan
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
WorkingDirectory=/home/kali/crypto-opportunity-hunter/backend
ExecStart=/home/kali/crypto-opportunity-hunter/backend/.venv/bin/python scripts/run_scan.py
User=kali
```

`/etc/systemd/system/hunter-scan.timer`

```ini
[Unit]
Description=Run Crypto Opportunity Hunter every 5 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
Unit=hunter-scan.service

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now hunter-scan.timer
systemctl list-timers | grep hunter
```

### API as a service (optional)

`/etc/systemd/system/hunter-api.service`

```ini
[Unit]
Description=Crypto Opportunity Hunter API
After=network-online.target

[Service]
WorkingDirectory=/home/kali/crypto-opportunity-hunter/backend
ExecStart=/home/kali/crypto-opportunity-hunter/backend/.venv/bin/python scripts/serve.py
Restart=always
User=kali

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now hunter-api.service
```

## 6. Connect the Android app to your Kali API

1. Find Kali's LAN IP: `ip -4 addr show | grep inet` (e.g. `192.168.1.20`).
2. Start the API bound to all interfaces: `HUNTER_API_HOST=0.0.0.0 python scripts/serve.py`
   (or set `HUNTER_API_HOST=0.0.0.0` in `.env`).
3. Allow port 8000 in the firewall if enabled:
   `sudo ufw allow 8000/tcp` (only on your trusted LAN).
4. In the app: **Settings → Data source → Analysis engine API → Server URL** = `http://192.168.1.20:8000`.
5. Emulator on the same machine? Use `http://10.0.2.2:8000`.

Note: the Android app speaks plain HTTP to a local server. For remote access use a VPN/tunnel of
your choice; do not expose the API openly to the internet (it is read-only but has no auth).

## 7. Backtests on Kali

```bash
python scripts/backtest_cli.py --symbol BTC/USDT --timeframe 1h --bars 1500 --walk-forward --save
```

The result is printed, stored in SQLite (`backtests` table) and written to `docs/data/backtest.json`
(plus `backtest_BTC_USDT_1h.json`), which the app's *Performance* screen reads.

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `ModuleNotFoundError: ccxt` | activate the venv: `source .venv/bin/activate` then `pip install -r requirements.txt` |
| Exchange calls fail / timeouts | try another venue: `HUNTER_EXCHANGES=bybit,okx`; check your network; some networks block Binance |
| Scan is slow | lower `HUNTER_MAX_SYMBOLS`, reduce `HUNTER_TIMEFRAMES` (e.g. `15m,1h,4h`), or `HUNTER_SKIP_ORDERBOOK=true` |
| `402`/rate-limit from an exchange | wait a minute, reduce `HUNTER_MAX_SYMBOLS`, keep `enableRateLimit` (always on) |
| Phone can't reach API | ensure `HUNTER_API_HOST=0.0.0.0`, same Wi-Fi, firewall allows 8000 |
| `address already in use` | change `HUNTER_API_PORT` or stop the other process |

## 9. Updating

```bash
cd crypto-opportunity-hunter
git pull
cd backend && source .venv/bin/activate && pip install -r requirements.txt
```
