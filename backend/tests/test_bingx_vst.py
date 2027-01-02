import hashlib
import hmac
from urllib.parse import parse_qs

import httpx
import pytest

from hunter.bingx_vst import (
    BingXVSTClient,
    BingXVSTError,
    MAX_DEMO_NOTIONAL_USDT,
    VST_BASE_URL,
    VST_CONFIRM_CLAIM,
    VST_CONFIRM_ORDER,
)


def _client(handler):
    return BingXVSTClient(
        "demo-api-key",
        "demo-secret",
        transport=httpx.MockTransport(handler),
    )


def test_vst_destination_is_fixed_and_signed_get():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        params = dict(request.url.params)
        signature = params.pop("signature")
        canonical = "&".join(f"{key}={params[key]}" for key in sorted(params))
        expected = hmac.new(b"demo-secret", canonical.encode(), hashlib.sha256).hexdigest()
        assert signature == expected
        return httpx.Response(200, json={"code": 0, "data": {"balance": "100000"}})

    client = _client(handler)
    result = client.account_balance()
    assert result == {"balance": "100000"}
    assert seen["url"].startswith(VST_BASE_URL + "/")
    assert seen["headers"]["X-BX-APIKEY"] == "demo-api-key"
    assert seen["headers"]["X-SOURCE-KEY"] == "BX-AI-SKILL"
    assert "open-api.bingx.com/" not in seen["url"].replace(VST_BASE_URL, "")
    client.close()


def test_vst_claim_requires_exact_confirmation_and_bounds():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"code": 0, "data": {"balance": "100000"}})

    client = _client(handler)
    with pytest.raises(ValueError):
        client.claim_vst(10000, "yes")
    with pytest.raises(ValueError):
        client.claim_vst(999, VST_CONFIRM_CLAIM)
    assert not calls
    assert client.claim_vst(10000, VST_CONFIRM_CLAIM) == {"balance": "100000"}
    assert len(calls) == 1
    assert calls[0].url.host == "open-api-vst.bingx.com"
    assert parse_qs(calls[0].content.decode())["adjustType"] == ["0"]
    client.close()


def test_demo_order_requires_confirmation_and_enforces_notional_cap():
    calls = []

    def handler(request):
        calls.append(request)
        if request.url.path.endswith("/quote/premiumIndex"):
            return httpx.Response(200, json={"code": 0, "data": {"markPrice": "100000"}})
        return httpx.Response(200, json={"code": 0, "data": {"orderId": "123"}})

    client = _client(handler)
    with pytest.raises(ValueError):
        client.place_demo_market_order(
            symbol="BTC-USDT", side="BUY", quantity=0.0001, confirmation="go"
        )
    with pytest.raises(ValueError):
        client.place_demo_market_order(
            symbol="BTC-USDT", side="BUY", quantity=1, confirmation=VST_CONFIRM_ORDER
        )
    assert len(calls) == 1  # only the public mark-price check for the over-limit order
    result = client.place_demo_market_order(
        symbol="BTC-USDT", side="BUY", quantity=0.0001, confirmation=VST_CONFIRM_ORDER
    )
    assert result == {"orderId": "123"}
    assert calls[-1].url.host == "open-api-vst.bingx.com"
    assert calls[-1].url.path.endswith("/trade/order")
    assert "open-api.bingx.com" not in str(calls[-1].url)
    client.close()


def test_demo_order_rejects_symbols_outside_initial_allowlist():
    client = _client(lambda request: httpx.Response(200, json={"code": 0, "data": {}}))
    with pytest.raises(ValueError, match="Only BTC-USDT"):
        client.place_demo_market_order(
            symbol="SOL-USDT", side="BUY", quantity=0.01, confirmation=VST_CONFIRM_ORDER
        )
    client.close()


def test_vst_business_error_is_not_treated_as_success():
    client = _client(
        lambda request: httpx.Response(200, json={"code": 100413, "msg": "bad key", "data": {}})
    )
    with pytest.raises(BingXVSTError, match="100413"):
        client.account_balance()
    client.close()


def test_vst_post_timeout_is_not_retried_or_reported_as_success():
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout("timeout")

    client = _client(handler)
    with pytest.raises(BingXVSTError, match="outcome unknown"):
        client.claim_vst(10000, VST_CONFIRM_CLAIM)
    assert len(calls) == 1
    client.close()


def test_vst_order_history_is_symbol_scoped_and_limited():
    seen = []
    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"code": 0, "data": [{"orderId": "123"}]})
    client = _client(handler)
    assert client.order_history("BTC-USDT", 25) == [{"orderId": "123"}]
    assert seen[0].url.path.endswith("/trade/allOrders")
    assert seen[0].url.params["symbol"] == "BTC-USDT"
    assert seen[0].url.params["limit"] == "25"
    with pytest.raises(ValueError):
        client.order_history("SOL-USDT", 25)
    with pytest.raises(ValueError):
        client.order_history("BTC-USDT", 101)
    client.close()


def test_vst_close_position_is_single_id_scoped_and_confirmed():
    seen = []
    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"code": 0, "data": {"orderId": 456, "positionId": "123"}})
    client = _client(handler)
    with pytest.raises(ValueError):
        client.close_position("123", "yes")
    with pytest.raises(ValueError):
        client.close_position("123&symbol=ETH-USDT", "CLOSE VST DEMO POSITION")
    assert not seen
    result = client.close_position("123", "CLOSE VST DEMO POSITION")
    assert result["positionId"] == "123"
    assert seen[0].url.host == "open-api-vst.bingx.com"
    assert seen[0].url.path.endswith("/trade/closePosition")
    assert parse_qs(seen[0].content.decode())["positionId"] == ["123"]
    client.close()
