"""API endpoint tests using an in-memory DB and a deterministic fake exchange manager."""
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from conftest import FakeExchangeManager
from hunter import db
from hunter.api import create_app
from hunter.config import Settings
from hunter.models import SignalDocument
from hunter.signals import build_trade_plan


def _make_client():
    settings = Settings(
        db_path=":memory:",
        exchanges=["binance"],
        market_types=["spot"],
        timeframes=["15m", "1h", "4h"],
        min_score=60.0,
        min_agreement=0.4,
        rate_limit_per_min=1000,
        skip_orderbook=True,
        telegram_enabled=False,
    )
    conn = db.init_db(db.connect(":memory:"))
    manager = FakeExchangeManager(trend=0.0006)
    app = create_app(settings=settings, conn=conn, manager=manager)
    return TestClient(app), conn


def _seed_signal(conn):
    settings = Settings(db_path=":memory:")
    plan = build_trade_plan("LONG", 100.0, 2.0, {"support": 98.0}, settings)
    doc = SignalDocument(
        id="testsig001",
        created_at="2026-01-01T00:00:00Z",
        symbol="BTC/USDT",
        exchange="binance",
        market_type="spot",
        direction="LONG",
        state="EARLY",
        status="ACTIVE",
        opportunity_score=77.5,
        category="Strong",
        confidence=68.0,
        price=100.0,
        plan=plan,
        holding_period="4-12 hours",
        timeframes_supported=["15m", "1h", "4h"],
        reasons_for_signal=["BOS on 1h"],
    )
    db.save_signal(conn, doc)
    return doc


def test_health():
    client, _ = _make_client()
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert "version" in body
    assert "not financial advice" in body["disclaimer"].lower()


def test_root_and_openapi():
    client, _ = _make_client()
    assert client.get("/").status_code == 200
    spec = client.get("/openapi.json").json()
    assert "/api/v1/signals" in spec["paths"]
    assert "/api/v1/analysis/{symbol}" in spec["paths"]
    assert "/api/v1/vst/orders" in spec["paths"]
    assert "/api/v1/vst/orders/{order_id}" in spec["paths"]
    assert "/api/v1/vst/orders" in spec["paths"]
    assert "/api/v1/vst/positions/close" in spec["paths"]


def test_signals_list_and_detail():
    client, conn = _make_client()
    doc = _seed_signal(conn)
    resp = client.get("/api/v1/signals?direction=LONG&status=ACTIVE")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == doc.id
    detail = client.get(f"/api/v1/signals/{doc.id}")
    assert detail.status_code == 200
    assert detail.json()["plan"]["stop_loss"] == doc.plan.stop_loss
    missing = client.get("/api/v1/signals/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["error"] == "signal_not_found"


def test_validation_errors():
    client, _ = _make_client()
    assert client.get("/api/v1/signals?limit=9999").status_code == 422
    assert client.get("/api/v1/signals?min_score=500").status_code == 422


def test_markets_and_opportunities():
    client, conn = _make_client()
    db.upsert_market(conn, {"symbol": "BTC/USDT", "exchange": "binance", "market_type": "spot",
                            "price": 100000.0, "change_24h": 1.5, "quote_volume_24h": 2e9})
    db.set_kv(conn, "last_opportunities", [
        {"symbol": "BTC/USDT", "exchange": "binance", "market_type": "spot", "score": 71.0,
         "direction": "LONG", "category": "Strong", "confidence": 60.0},
        {"symbol": "ETH/USDT", "exchange": "binance", "market_type": "spot", "score": 55.0,
         "direction": "SHORT", "category": "No actionable signal", "confidence": 40.0},
    ])
    markets = client.get("/api/v1/markets").json()
    assert markets["count"] == 1
    opps = client.get("/api/v1/opportunities?direction=LONG&min_score=60").json()
    assert opps["count"] == 1
    assert opps["items"][0]["symbol"] == "BTC/USDT"


def test_market_detail_and_404():
    client, _ = _make_client()
    resp = client.get("/api/v1/market/BTCUSDT?exchange=binance&market_type=spot")
    assert resp.status_code == 200
    body = resp.json()
    assert body["symbol"] == "BTC/USDT"
    assert body["price"] == 100000.0
    missing = client.get("/api/v1/market/NOPEUSDT?exchange=binance&market_type=spot")
    assert missing.status_code == 404


def test_analysis_endpoint_live_and_cached():
    client, _ = _make_client()
    resp = client.get("/api/v1/analysis/BTCUSDT?exchange=binance&market_type=spot&live=true")
    assert resp.status_code == 200
    body = resp.json()
    assert body["symbol"] == "BTC/USDT"
    assert "score_breakdown" in body
    assert "timeframes" in body
    assert body["score"] >= 0
    cached = client.get("/api/v1/analysis/BTCUSDT?exchange=binance&market_type=spot&live=true")
    assert cached.status_code == 200
    assert cached.json()["generated_at"] == body["generated_at"]


def test_analysis_stored_fallback():
    client, conn = _make_client()
    db.save_analysis(conn, "BTC/USDT", "binance", "spot", 66.0, "LONG", {"score": 66.0, "marker": "stored"})
    resp = client.get("/api/v1/analysis/BTCUSDT?exchange=binance&market_type=spot&live=false")
    assert resp.status_code == 200
    assert resp.json()["marker"] == "stored"


def test_performance_and_settings():
    client, conn = _make_client()
    db.save_backtest(conn, "bt1", "BTC/USDT", "binance", "1h", {"min_score": 65},
                     {"sample_size": 12, "win_rate": 0.5}, [1000.0, 1010.0])
    perf = client.get("/api/v1/performance").json()
    assert perf["backtest"]["metrics"]["sample_size"] == 12
    assert "paper" in perf
    settings_body = client.get("/api/v1/settings").json()
    assert settings_body["analysis_only"] is True
    assert settings_body["automatic_trading"] is False
    assert "weights" in settings_body
    # secrets are never returned
    assert "telegram_bot_token" not in settings_body



@pytest.mark.parametrize(
    "path",
    [
        "/ws/v1/market?market_type=spot&channels=BTC-USDT%40invalid",
        "/ws/v1/market?market_type=unknown&channels=BTC-USDT%40trade",
        "/ws/v1/market?market_type=spot&channels=",
    ],
)
def test_live_market_stream_rejects_invalid_subscriptions(path):
    client, _ = _make_client()
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(path):
            pass
    assert exc.value.code == 1008



def test_vst_status_is_explicitly_demo_only(monkeypatch):
    client, _ = _make_client()
    monkeypatch.setenv("HUNTER_BINGX_VST_ENABLED", "true")
    monkeypatch.setenv("BINGX_VST_API_KEY", "demo-key")
    monkeypatch.setenv("BINGX_VST_SECRET_KEY", "demo-secret")
    body = client.get("/api/v1/vst/status").json()
    assert body["enabled"] is True
    assert body["live_trading"] is False
    assert body["environment"] == "BingX USDT-M VST demo only"
    assert body["max_order_notional_usdt"] == 25.0


def test_vst_private_routes_require_backend_token(monkeypatch):
    client, _ = _make_client()
    monkeypatch.setenv("HUNTER_VST_ACCESS_TOKEN", "test-access-token")
    monkeypatch.setenv("HUNTER_BINGX_VST_ENABLED", "true")
    monkeypatch.setenv("BINGX_VST_API_KEY", "demo-key")
    monkeypatch.setenv("BINGX_VST_SECRET_KEY", "demo-secret")
    response = client.get("/api/v1/vst/balance")
    assert response.status_code == 401
    assert response.json()["error"] == "vst_unauthorized"


def test_vst_private_routes_fail_closed_without_access_token(monkeypatch):
    client, _ = _make_client()
    monkeypatch.delenv("HUNTER_VST_ACCESS_TOKEN", raising=False)
    response = client.get("/api/v1/vst/positions")
    assert response.status_code == 503
    assert response.json()["error"] == "vst_access_not_configured"


def test_vst_order_requires_exact_confirmation_before_auth(monkeypatch):
    client, _ = _make_client()
    response = client.post(
        "/api/v1/vst/orders",
        json={
            "symbol": "BTC-USDT",
            "side": "BUY",
            "quantity": 0.0001,
            "confirmation": "yes",
        },
    )
    assert response.status_code == 400
    assert response.json()["error"] == "confirmation_required"



def test_vst_order_status_route_rejects_bad_order_id_before_upstream(monkeypatch):
    client, _ = _make_client()
    monkeypatch.setenv("HUNTER_VST_ACCESS_TOKEN", "test-access-token")
    response = client.get(
        "/api/v1/vst/orders/not-a-number?symbol=BTC-USDT",
        headers={"X-Hunter-VST-Token": "test-access-token"},
    )
    assert response.status_code == 422
    assert response.json()["error"] == "invalid_order_id"



def test_vst_close_position_requires_confirmation_before_auth():
    client, _ = _make_client()
    response = client.post(
        "/api/v1/vst/positions/close",
        json={"position_id": "123", "confirmation": "yes"},
    )
    assert response.status_code == 400
    assert response.json()["error"] == "confirmation_required"


def test_vst_close_position_rejects_malformed_position_id():
    client, _ = _make_client()
    response = client.post(
        "/api/v1/vst/positions/close",
        json={"position_id": "123&x=1", "confirmation": "CLOSE VST DEMO POSITION"},
    )
    assert response.status_code == 422



def test_vst_order_history_endpoint_is_authenticated_and_symbol_scoped(monkeypatch):
    from hunter import api as api_module

    class FakeVST:
        def order_history(self, symbol, limit):
            assert symbol == "BTC-USDT"
            assert limit == 25
            return [{"orderId": "123"}]
        def close(self):
            pass

    monkeypatch.setenv("HUNTER_VST_ACCESS_TOKEN", "test-token")
    monkeypatch.setattr(api_module.BingXVSTClient, "from_env", classmethod(lambda cls: FakeVST()))
    client, _ = _make_client()
    response = client.get(
        "/api/v1/vst/orders?symbol=BTC-USDT&limit=25",
        headers={"X-Hunter-VST-Token": "test-token"},
    )
    assert response.status_code == 200
    assert response.json()["orders"][0]["orderId"] == "123"


def test_vst_close_position_endpoint_submits_only_selected_id(monkeypatch):
    from hunter import api as api_module

    class FakeVST:
        def close_position(self, position_id, confirmation):
            assert position_id == "123456"
            assert confirmation == "CLOSE VST DEMO POSITION"
            return {"orderId": 999, "positionId": position_id}
        def close(self):
            pass

    monkeypatch.setenv("HUNTER_VST_ACCESS_TOKEN", "test-token")
    monkeypatch.setattr(api_module.BingXVSTClient, "from_env", classmethod(lambda cls: FakeVST()))
    client, _ = _make_client()
    response = client.post(
        "/api/v1/vst/positions/close",
        headers={"X-Hunter-VST-Token": "test-token"},
        json={"position_id": "123456", "confirmation": "CLOSE VST DEMO POSITION"},
    )
    assert response.status_code == 200
    assert response.json()["result"]["positionId"] == "123456"
