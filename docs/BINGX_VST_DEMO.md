# BingX USDT-M VST Demo Trading

This integration is deliberately restricted to BingX's virtual-funds (VST) USDT-M perpetual demo environment. It does not expose a production/live trading destination.

## Safety boundary

- Fixed REST host: https://open-api-vst.bingx.com
- Fixed product: USDT-M perpetual demo only. This does not enable Spot demo trading.
- Initial symbol allowlist: BTC-USDT and ETH-USDT.
- Hard maximum order notional: 25 USDT, checked against the current mark price on the VST host.
- Market orders only in the first pilot.
- Every claim/order requires an exact confirmation phrase.
- Every private endpoint also requires the backend access token in X-Hunter-VST-Token.
- Write requests are never automatically retried. A timeout is reported as an unknown outcome and must be reconciled before another attempt.
- The backend stores API credentials in environment variables only. Never put them in the Flutter app, repository, issue, or chat.
- No live trading endpoint, fallback host, withdrawals, transfers, or live order functionality is present in this module.

## Backend environment

Create a private .env file from .env.example and set:

~~~dotenv
HUNTER_BINGX_VST_ENABLED=true
BINGX_VST_API_KEY=your_bingx_api_key
BINGX_VST_SECRET_KEY=your_bingx_secret_key
HUNTER_VST_ACCESS_TOKEN=generate_a_long_random_secret
~~~

The BingX API key must be created by the account owner. Use only Read + Professional Futures permissions if required by the account/API. Do not enable Withdraw or transfer permissions. The API key and secret must remain on the backend host. A dedicated demo-only sub-account/key is preferable where BingX supports it.

Do not send credentials to ChatGPT or commit .env. Use a strong random backend access token and transmit it only over a trusted network. Do not expose this API publicly without TLS, user authentication, request throttling, and secret rotation.

## API endpoints

All private routes require X-Hunter-VST-Token: the value of HUNTER_VST_ACCESS_TOKEN.

| Method | Path | Purpose |
|---|---|---|
| GET | /api/v1/vst/status | Public capability status; never returns secrets |
| GET | /api/v1/vst/balance | VST demo balance |
| GET | /api/v1/vst/positions | VST demo positions |
| POST | /api/v1/vst/claim | Claim virtual funds |
| POST | /api/v1/vst/orders | Submit a VST demo market order |
| GET | /api/v1/vst/orders/{order_id}?symbol=BTC-USDT | Query one order status |
| GET | /api/v1/vst/orders?symbol=BTC-USDT&limit=50 | Query recent order history for one allowed symbol (up to 100) |
| POST | /api/v1/vst/positions/close | Close one specific demo position by numeric position ID |

Claim body example:

~~~json
{
  "amount": 10000,
  "confirmation": "CLAIM VST DEMO FUNDS"
}
~~~

Demo order body example:

~~~json
{
  "symbol": "BTC-USDT",
  "side": "BUY",
  "quantity": 0.0001,
  "confirmation": "PLACE VST DEMO ORDER"
}
~~~

The exact order confirmation is intentionally required. The server independently checks the mark price and rejects orders above 25 USDT notional. The first pilot only accepts BTC-USDT and ETH-USDT to constrain test coverage.

## First-time setup

1. Confirm that the BingX account is eligible to use USDT-M Perpetual Demo Trading in the user's jurisdiction and account.
2. Create the API key in BingX. Keep it on the backend only; no key is needed for public market-data scans.
3. Configure the four environment variables above on the backend machine.
4. Start the API server and open /api/v1/vst/status.
5. Check balance and positions before claiming virtual funds.
6. Claim VST only after the user explicitly confirms.
7. Test a tiny order and query its status. An HTTP 200 response alone is not proof of a fill; check the business response and order status.

## Known limitations in this first backend milestone

- The Flutter VST screen provides status, balance, positions, VST claim, market orders, order status, recent order history, and single-position close.
- Order history is symbol-scoped to BTC-USDT or ETH-USDT and uses BingX's default recent-history window (normally seven days); the app caps the returned list at 100.
- Position close targets one numeric positionId only; there is deliberately no close-all endpoint. Confirm the position ID against the latest positions response before submitting.
- A successful close request must still be reconciled against the refreshed positions and order status; an HTTP 200 response does not itself prove the position is fully closed.
- No order book execution simulation, limit orders, TP/SL attachment, funding reconciliation, or multi-user account isolation is implemented.
- No AI-driven order placement is connected.
- No live-trading endpoint exists in this module.
- BingX demo account eligibility and API permissions must be verified by the account owner. The integration does not bypass regional restrictions.
- The close-position API endpoint is selected from BingX's USDT-M perpetual API reference and sent only to the VST host; actual availability/behavior for the user's VST account still needs a controlled account-side test.
