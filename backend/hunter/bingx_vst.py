"""Isolated BingX USDT-M VST demo client.

This module has a fixed VST-only destination. It deliberately exposes no live
trading URL and never falls back from demo to production.
"""
from __future__ import annotations

import hashlib
import hmac
import math
import os
import re
import time
from typing import Any, Mapping
from decimal import Decimal, InvalidOperation

import httpx

VST_BASE_URL = "https://open-api-vst.bingx.com"
VST_CONFIRM_ORDER = "PLACE VST DEMO ORDER"
VST_CONFIRM_CLAIM = "CLAIM VST DEMO FUNDS"
MAX_DEMO_NOTIONAL_USDT = 25.0
ALLOWED_SYMBOLS = {"BTC-USDT", "ETH-USDT"}
_API_PATH = re.compile(r"^/openApi/[A-Za-z0-9/_-]+$")


class BingXVSTError(RuntimeError):
    """Safe, user-displayable VST API error."""


class BingXVSTClient:
    def __init__(
        self,
        api_key: str,
        secret_key: str,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        if not api_key or not secret_key:
            raise ValueError("BingX VST API credentials are required")
        self._api_key = api_key
        self._secret_key = secret_key
        self._client = httpx.Client(
            base_url=VST_BASE_URL,
            transport=transport,
            timeout=timeout,
            follow_redirects=False,
        )

    @classmethod
    def from_env(cls) -> "BingXVSTClient":
        if os.getenv("HUNTER_BINGX_VST_ENABLED", "").lower() not in {"1", "true", "yes"}:
            raise BingXVSTError("BingX VST demo mode is disabled")
        api_key = os.getenv("BINGX_VST_API_KEY", "").strip()
        secret_key = os.getenv("BINGX_VST_SECRET_KEY", "").strip()
        if not api_key or not secret_key:
            raise BingXVSTError("VST API credentials are not configured on the backend")
        return cls(api_key, secret_key)

    @staticmethod
    def _canonical(params: Mapping[str, Any]) -> str:
        for key, value in params.items():
            raw = str(value)
            if any(char in raw for char in "&=?#\r\n"):
                raise ValueError(f"Invalid parameter value: {key}")
        return "&".join(f"{key}={params[key]}" for key in sorted(params))

    def _request(self, method: str, path: str, params: Mapping[str, Any] | None = None) -> Any:
        if not _API_PATH.fullmatch(path):
            raise ValueError("Invalid BingX API path")
        if method not in {"GET", "POST"}:
            raise ValueError("Unsupported BingX VST method")
        signed_params = dict(params or {})
        signed_params["timestamp"] = int(time.time() * 1000)
        canonical = self._canonical(signed_params)
        signature = hmac.new(
            self._secret_key.encode("utf-8"),
            canonical.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        payload = f"{canonical}&signature={signature}"
        headers = {
            "X-BX-APIKEY": self._api_key,
            "X-SOURCE-KEY": "BX-AI-SKILL",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        try:
            if method == "GET":
                response = self._client.get(f"{path}?{payload}", headers=headers)
            else:
                # Never retry writes: a timeout can leave the outcome unknown.
                response = self._client.post(path, content=payload, headers=headers)
            response.raise_for_status()
            body = response.json()
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            if method == "POST":
                raise BingXVSTError(
                    "VST write outcome unknown; check demo order/account status before retrying"
                ) from exc
            raise BingXVSTError("BingX VST connection timed out or failed") from exc
        except httpx.HTTPStatusError as exc:
            raise BingXVSTError(f"BingX VST HTTP error {exc.response.status_code}") from exc
        except ValueError as exc:
            raise BingXVSTError("BingX VST returned an invalid response") from exc

        if not isinstance(body, dict) or body.get("code") != 0:
            code = body.get("code", "unknown") if isinstance(body, dict) else "unknown"
            message = body.get("msg", "Invalid response") if isinstance(body, dict) else "Invalid response"
            raise BingXVSTError(f"BingX VST error {code}: {message}")
        return body.get("data")

    def account_balance(self) -> Any:
        return self._request("GET", "/openApi/swap/v3/user/balance")

    def positions(self) -> Any:
        return self._request("GET", "/openApi/swap/v2/user/positions")

    def order_status(self, symbol: str, order_id: str) -> Any:
        if symbol not in ALLOWED_SYMBOLS or not order_id.isdigit() or len(order_id) > 24:
            raise ValueError("Invalid VST order lookup")
        return self._request(
            "GET",
            "/openApi/swap/v2/trade/order",
            {"symbol": symbol, "orderId": order_id},
        )

    def order_history(self, symbol: str, limit: int = 50) -> Any:
        if symbol not in ALLOWED_SYMBOLS:
            raise ValueError("Only BTC-USDT and ETH-USDT order history is enabled")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("Order history limit must be between 1 and 100")
        return self._request(
            "GET",
            "/openApi/swap/v2/trade/allOrders",
            {"symbol": symbol, "limit": limit},
        )

    def close_position(self, position_id: str, confirmation: str) -> Any:
        if confirmation != "CLOSE VST DEMO POSITION":
            raise ValueError("Explicit VST position close confirmation is required")
        if not isinstance(position_id, str) or not position_id.isdigit() or len(position_id) > 24:
            raise ValueError("Invalid VST position ID")
        return self._request(
            "POST",
            "/openApi/swap/v1/trade/closePosition",
            {"positionId": position_id},
        )

    def claim_vst(self, amount: int, confirmation: str) -> Any:
        if confirmation != VST_CONFIRM_CLAIM:
            raise ValueError("Explicit VST funds confirmation is required")
        if not isinstance(amount, int) or amount < 1_000 or amount > 100_000:
            raise ValueError("VST claim amount must be between 1,000 and 100,000")
        return self._request(
            "POST",
            "/openApi/swap/v2/trade/getVst",
            {"adjustType": "0", "amount": amount},
        )

    def _mark_price(self, symbol: str) -> Decimal:
        # The public quote endpoint is read-only and uses the VST host.
        try:
            response = self._client.get(
                "/openApi/swap/v2/quote/premiumIndex",
                params={"symbol": symbol},
                headers={"X-SOURCE-KEY": "BX-AI-SKILL"},
            )
            response.raise_for_status()
            body = response.json()
        except (httpx.TimeoutException, httpx.NetworkError, httpx.HTTPStatusError, ValueError) as exc:
            raise BingXVSTError("Unable to verify current VST contract price") from exc
        if not isinstance(body, dict) or body.get("code") != 0:
            raise BingXVSTError("Unable to verify current VST contract price")
        data = body.get("data") or {}
        try:
            price = Decimal(str(data.get("markPrice") or "0"))
        except InvalidOperation as exc:
            raise BingXVSTError("BingX returned an invalid mark price") from exc
        if not price.is_finite() or price <= 0:
            raise BingXVSTError("BingX returned an invalid mark price")
        return price

    def place_demo_market_order(
        self,
        *,
        symbol: str,
        side: str,
        quantity: float,
        confirmation: str,
    ) -> Any:
        if confirmation != VST_CONFIRM_ORDER:
            raise ValueError("Explicit VST demo order confirmation is required")
        if symbol not in ALLOWED_SYMBOLS:
            raise ValueError("Only BTC-USDT and ETH-USDT are enabled for the initial VST pilot")
        if side not in {"BUY", "SELL"}:
            raise ValueError("side must be BUY or SELL")
        if isinstance(quantity, bool) or not isinstance(quantity, (int, float)) or not math.isfinite(float(quantity)) or quantity <= 0:
            raise ValueError("quantity must be a finite positive number")
        mark_price = self._mark_price(symbol)
        notional = Decimal(str(quantity)) * mark_price
        if notional > Decimal(str(MAX_DEMO_NOTIONAL_USDT)):
            raise ValueError(
                f"Demo order exceeds the fixed {MAX_DEMO_NOTIONAL_USDT:.0f} USDT notional limit"
            )
        return self._request(
            "POST",
            "/openApi/swap/v2/trade/order",
            {
                "symbol": symbol,
                "side": side,
                "positionSide": "BOTH",
                "type": "MARKET",
                "quantity": format(float(quantity), ".12g"),
                "recvWindow": 5000,
            },
        )

    def close(self) -> None:
        self._client.close()
