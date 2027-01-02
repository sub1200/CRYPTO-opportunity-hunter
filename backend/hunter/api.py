"""FastAPI analysis service with isolated BingX VST demo endpoints; no live trading."""
from __future__ import annotations

import logging
import os
import re
import secrets
import time
from collections import deque
from typing import Any, Dict, Optional

from fastapi import FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, db
from .bingx_vst import ALLOWED_SYMBOLS, MAX_DEMO_NOTIONAL_USDT, VST_CONFIRM_CLAIM, VST_CONFIRM_ORDER, BingXVSTClient, BingXVSTError
from .stream_hub import BingXStreamHub
from .config import Settings, get_settings
from .engine import analyze_symbol
from .exchanges import ExchangeManager
from .models import utcnow_iso
from .paper import paper_stats

logger = logging.getLogger(__name__)

DISCLAIMER = "Analysis only. Not financial advice. VST demo trading is isolated from live trading. No live orders."


class VSTClaimRequest(BaseModel):
    amount: int = Field(ge=1000, le=100000)
    confirmation: str = Field(max_length=64)


class VSTOrderRequest(BaseModel):
    symbol: str = Field(pattern=r"^(BTC|ETH)-USDT$")
    side: str = Field(pattern=r"^(BUY|SELL)$")
    quantity: float = Field(gt=0, le=10)
    confirmation: str = Field(max_length=64)


class VSTClosePositionRequest(BaseModel):
    position_id: str = Field(pattern=r"^[0-9]{1,24}$")
    confirmation: str = Field(max_length=64)


def _normalise_symbol(symbol: str, quote: str) -> str:
    s = symbol.strip().upper()
    if "/" in s:
        return s
    if s.endswith(quote) and len(s) > len(quote):
        return f"{s[:-len(quote)]}/{quote}"
    return s


def create_app(
    settings: Optional[Settings] = None,
    conn=None,
    manager: Optional[ExchangeManager] = None,
) -> FastAPI:
    settings = settings or get_settings()
    shared: Dict[str, Any] = {
        "conn": conn,
        "manager": manager,
        "analysis_cache": {},
        "rate": {},
        "stream_hub": BingXStreamHub(),
    }

    app = FastAPI(
        title="Crypto Opportunity Hunter AI",
        version=__version__,
        description=(
            "Market analysis API with isolated BingX USDT-M VST demo trading. No live trading endpoints."
        ),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )
    app.state.shared = shared

    def get_conn():
        if shared["conn"] is None:
            shared["conn"] = db.init_db()
        return shared["conn"]

    def get_manager() -> ExchangeManager:
        if shared["manager"] is None:
            shared["manager"] = ExchangeManager(settings)
        return shared["manager"]


    def get_vst_client(access_token: Optional[str]) -> BingXVSTClient:
        expected = os.getenv("HUNTER_VST_ACCESS_TOKEN", "").strip()
        if not expected:
            raise HTTPException(status_code=503, detail={
                "error": "vst_access_not_configured",
                "detail": "Configure HUNTER_VST_ACCESS_TOKEN on the backend before enabling demo endpoints",
            })
        if not access_token or not secrets.compare_digest(access_token, expected):
            raise HTTPException(status_code=401, detail={"error": "vst_unauthorized", "detail": "Invalid VST access token"})
        try:
            return BingXVSTClient.from_env()
        except BingXVSTError as exc:
            raise HTTPException(status_code=503, detail={"error": "vst_unavailable", "detail": str(exc)}) from exc

    @app.middleware("http")
    async def rate_limit(request: Request, call_next):
        if settings.rate_limit_per_min > 0:
            ip = request.client.host if request.client else "unknown"
            now = time.time()
            bucket = shared["rate"].setdefault(ip, deque())
            while bucket and now - bucket[0] > 60.0:
                bucket.popleft()
            if len(bucket) >= settings.rate_limit_per_min:
                return JSONResponse(
                    status_code=429,
                    content={"error": "rate_limited", "detail": "Too many requests", "time": utcnow_iso()},
                )
            bucket.append(now)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException):
        detail = exc.detail
        if isinstance(detail, dict) and "error" in detail:
            content = {"error": detail["error"], "detail": detail.get("detail"), "time": utcnow_iso()}
        else:
            content = {"error": "http_error", "detail": str(detail), "time": utcnow_iso()}
        return JSONResponse(status_code=exc.status_code, content=content)

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception):
        logger.exception("unhandled API error on %s", request.url.path)
        return JSONResponse(
            status_code=500,
            content={"error": "internal_error", "detail": type(exc).__name__, "time": utcnow_iso()},
        )

    # ------------------------------------------------------------------ public live market stream
    @app.websocket("/ws/v1/market")
    async def live_market_stream(websocket: WebSocket):
        market_type = (websocket.query_params.get("market_type") or "spot").lower()
        raw_channels = websocket.query_params.get("channels") or ""
        channels = list(dict.fromkeys(x.strip() for x in raw_channels.split(",") if x.strip()))
        if market_type not in ("spot", "swap") or not channels or len(channels) > 200:
            await websocket.close(code=1008, reason="Invalid market_type or channel count")
            return

        spot_pattern = re.compile(
            r"^[A-Z0-9]{2,20}-USDT@(trade|ticker|lastPrice|bookTicker|depth(5|10|20|50)|"
            r"kline_(1min|5min|15min|30min|60min|4hour|1day))$"
        )
        swap_pattern = re.compile(
            r"^[A-Z0-9]{2,20}-USDT@(trade|ticker|lastPrice|markPrice|bookTicker|"
            r"depth(5|10|20|50|100)@(200ms|500ms)|"
            r"kline_(1m|3m|5m|15m|30m|1h|2h|4h|6h|8h|12h|1d|3d|1w))$"
        )
        pattern = spot_pattern if market_type == "spot" else swap_pattern
        if any(not pattern.fullmatch(channel) for channel in channels):
            await websocket.close(code=1008, reason="Unsupported BingX channel")
            return

        await websocket.accept()
        hub: BingXStreamHub = shared["stream_hub"]
        subscription, queue = await hub.subscribe(market_type, channels)
        try:
            while True:
                event = await queue.get()
                if event is None:
                    await websocket.close(code=1012, reason="Upstream market stream ended")
                    return
                await websocket.send_json(event)
        except WebSocketDisconnect:
            return
        except Exception as exc:
            logger.warning("BingX WebSocket client disconnected: %s", type(exc).__name__)
            try:
                await websocket.close(code=1011, reason="Market stream unavailable")
            except Exception:
                pass
        finally:
            await hub.unsubscribe(subscription, queue)

    # Isolated BingX USDT-M VST demo trading endpoints
    @app.get("/api/v1/vst/status")
    def vst_status():
        enabled = os.getenv("HUNTER_BINGX_VST_ENABLED", "").lower() in {"1", "true", "yes"}
        configured = bool(os.getenv("BINGX_VST_API_KEY") and os.getenv("BINGX_VST_SECRET_KEY"))
        return {
            "enabled": enabled and configured,
            "environment": "BingX USDT-M VST demo only",
            "live_trading": False,
            "allowed_symbols": sorted(ALLOWED_SYMBOLS),
            "max_order_notional_usdt": MAX_DEMO_NOTIONAL_USDT,
            "requires_backend_access_token": True,
            "disclaimer": "Virtual funds only. Demo fills do not predict live execution or profitability.",
        }

    @app.get("/api/v1/vst/balance")
    def vst_balance(x_hunter_vst_token: Optional[str] = Header(None, alias="X-Hunter-VST-Token")):
        client = get_vst_client(x_hunter_vst_token)
        try:
            return {"environment": "VST_DEMO", "balance": client.account_balance()}
        except BingXVSTError as exc:
            raise HTTPException(status_code=502, detail={"error": "vst_upstream_error", "detail": str(exc)}) from exc
        finally:
            client.close()

    @app.get("/api/v1/vst/positions")
    def vst_positions(x_hunter_vst_token: Optional[str] = Header(None, alias="X-Hunter-VST-Token")):
        client = get_vst_client(x_hunter_vst_token)
        try:
            return {"environment": "VST_DEMO", "positions": client.positions()}
        except BingXVSTError as exc:
            raise HTTPException(status_code=502, detail={"error": "vst_upstream_error", "detail": str(exc)}) from exc
        finally:
            client.close()

    @app.get("/api/v1/vst/orders/{order_id}")
    def vst_order_status(
        order_id: str,
        symbol: str = Query(..., pattern=r"^(BTC|ETH)-USDT$"),
        x_hunter_vst_token: Optional[str] = Header(None, alias="X-Hunter-VST-Token"),
    ):
        if not order_id.isdigit() or len(order_id) > 24:
            raise HTTPException(status_code=422, detail={"error": "invalid_order_id", "detail": "Order ID must be numeric"})
        client = get_vst_client(x_hunter_vst_token)
        try:
            return {"environment": "VST_DEMO", "order": client.order_status(symbol, order_id)}
        except (BingXVSTError, ValueError) as exc:
            raise HTTPException(status_code=502, detail={"error": "vst_order_query_failed", "detail": str(exc)}) from exc
        finally:
            client.close()

    @app.get("/api/v1/vst/orders")
    def vst_order_history(
        symbol: str = Query(..., pattern=r"^(BTC|ETH)-USDT$"),
        limit: int = Query(50, ge=1, le=100),
        x_hunter_vst_token: Optional[str] = Header(None, alias="X-Hunter-VST-Token"),
    ):
        client = get_vst_client(x_hunter_vst_token)
        try:
            return {"environment": "VST_DEMO", "symbol": symbol, "orders": client.order_history(symbol, limit)}
        except (BingXVSTError, ValueError) as exc:
            raise HTTPException(status_code=502, detail={"error": "vst_order_history_failed", "detail": str(exc)}) from exc
        finally:
            client.close()

    @app.post("/api/v1/vst/positions/close")
    def vst_close_position(
        payload: VSTClosePositionRequest,
        x_hunter_vst_token: Optional[str] = Header(None, alias="X-Hunter-VST-Token"),
    ):
        if payload.confirmation != "CLOSE VST DEMO POSITION":
            raise HTTPException(status_code=400, detail={"error": "confirmation_required", "detail": "CLOSE VST DEMO POSITION"})
        client = get_vst_client(x_hunter_vst_token)
        try:
            return {
                "environment": "VST_DEMO",
                "accepted": True,
                "result": client.close_position(payload.position_id, payload.confirmation),
                "note": "Close request submitted for the specified demo position only. Verify position and order status.",
            }
        except (BingXVSTError, ValueError) as exc:
            raise HTTPException(status_code=502, detail={"error": "vst_position_close_failed", "detail": str(exc)}) from exc
        finally:
            client.close()

    @app.post("/api/v1/vst/claim")
    def vst_claim(payload: VSTClaimRequest, x_hunter_vst_token: Optional[str] = Header(None, alias="X-Hunter-VST-Token")):
        if payload.confirmation != VST_CONFIRM_CLAIM:
            raise HTTPException(status_code=400, detail={"error": "confirmation_required", "detail": VST_CONFIRM_CLAIM})
        client = get_vst_client(x_hunter_vst_token)
        try:
            return {"environment": "VST_DEMO", "result": client.claim_vst(payload.amount, payload.confirmation)}
        except (BingXVSTError, ValueError) as exc:
            raise HTTPException(status_code=502, detail={"error": "vst_claim_failed", "detail": str(exc)}) from exc
        finally:
            client.close()

    @app.post("/api/v1/vst/orders")
    def vst_place_order(payload: VSTOrderRequest, x_hunter_vst_token: Optional[str] = Header(None, alias="X-Hunter-VST-Token")):
        if payload.confirmation != VST_CONFIRM_ORDER:
            raise HTTPException(status_code=400, detail={"error": "confirmation_required", "detail": VST_CONFIRM_ORDER})
        client = get_vst_client(x_hunter_vst_token)
        try:
            result = client.place_demo_market_order(
                symbol=payload.symbol, side=payload.side, quantity=payload.quantity,
                confirmation=payload.confirmation,
            )
            return {
                "environment": "VST_DEMO",
                "accepted": True,
                "result": result,
                "note": "Accepted by BingX demo API; query order status and positions to verify fills.",
            }
        except (BingXVSTError, ValueError) as exc:
            raise HTTPException(status_code=502, detail={"error": "vst_order_failed", "detail": str(exc)}) from exc
        finally:
            client.close()

    # ------------------------------------------------------------------ routes
    @app.get("/")
    def root():
        return {
            "name": "Crypto Opportunity Hunter AI",
            "version": __version__,
            "docs": "/docs",
            "openapi": "/openapi.json",
            "disclaimer": DISCLAIMER,
        }

    @app.get("/health")
    def health():
        conn_ = get_conn()
        db_status = "ok"
        try:
            conn_.execute("SELECT 1").fetchone()
        except Exception:
            db_status = "error"
        last_scan = None
        try:
            last_scan = db.latest_scan(conn_)
        except Exception:
            last_scan = None
        return {
            "status": "ok" if db_status == "ok" else "degraded",
            "version": __version__,
            "time": utcnow_iso(),
            "database": db_status,
            "last_scan": last_scan,
            "exchanges_configured": settings.exchanges,
            "market_types": settings.market_types,
            "timeframes": settings.timeframes,
            "telegram_enabled": bool(settings.telegram_enabled and settings.telegram_bot_token),
            "disclaimer": DISCLAIMER,
        }

    @app.get("/api/v1/markets")
    def markets(
        exchange: Optional[str] = Query(None),
        market_type: Optional[str] = Query(None),
        limit: int = Query(50, ge=1, le=500),
        sort: str = Query("quote_volume_24h"),
    ):
        rows = db.list_markets(get_conn(), exchange=exchange, market_type=market_type, limit=limit, sort=sort)
        return {"count": len(rows), "generated_at": utcnow_iso(), "items": rows}

    @app.get("/api/v1/opportunities")
    def opportunities(
        direction: Optional[str] = Query(None),
        min_score: Optional[float] = Query(None, ge=0, le=100),
        limit: int = Query(50, ge=1, le=200),
    ):
        conn_ = get_conn()
        items = db.get_kv(conn_, "last_opportunities", None)
        if not items:
            items = db.list_signals(conn_, direction=direction, status="ACTIVE",
                                    min_score=min_score, limit=limit)
            for it in items:
                it.setdefault("score", it.get("opportunity_score"))
                it.setdefault("has_signal", True)
        if direction:
            items = [i for i in items if (i.get("direction") or "").upper() == direction.upper()]
        if min_score is not None:
            items = [i for i in items if (i.get("score") or 0) >= min_score]
        items = sorted(items, key=lambda i: i.get("score") or 0, reverse=True)[:limit]
        return {"count": len(items), "generated_at": utcnow_iso(), "items": items}

    @app.get("/api/v1/signals")
    def signals(
        direction: Optional[str] = Query(None),
        status: Optional[str] = Query(None),
        state: Optional[str] = Query(None),
        symbol: Optional[str] = Query(None),
        min_score: Optional[float] = Query(None, ge=0, le=100),
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
    ):
        conn_ = get_conn()
        sym = _normalise_symbol(symbol, settings.quote) if symbol else None
        rows = db.list_signals(conn_, direction=direction, status=status, state=state, symbol=sym,
                               min_score=min_score, limit=limit, offset=offset)
        total = db.count_signals(conn_, direction=direction, status=status, state=state, symbol=sym)
        return {"count": len(rows), "total": total, "limit": limit, "offset": offset, "items": rows}

    @app.get("/api/v1/signals/{signal_id}")
    def signal_detail(signal_id: str):
        doc = db.get_signal(get_conn(), signal_id)
        if not doc:
            raise HTTPException(status_code=404, detail={"error": "signal_not_found", "detail": signal_id})
        return doc

    @app.get("/api/v1/regime")
    def regime():
        data = db.get_kv(get_conn(), "last_regime", None)
        return {"generated_at": utcnow_iso(), "regime": data}

    @app.get("/api/v1/news")
    def news(symbol: Optional[str] = Query(None), limit: int = Query(20, ge=1, le=100)):
        items = db.list_news(get_conn(), symbol=symbol, limit=limit)
        return {"count": len(items), "items": items}

    @app.get("/api/v1/candles/{symbol:path}")
    def candles(
        symbol: str,
        exchange: Optional[str] = Query(None),
        market_type: Optional[str] = Query(None),
        timeframe: str = Query("1h"),
        limit: int = Query(200, ge=20, le=500),
    ):
        if timeframe not in ("5m", "15m", "30m", "1h", "2h", "4h"):
            raise HTTPException(status_code=422, detail={"error": "bad_timeframe", "detail": timeframe})
        sym = _normalise_symbol(symbol, settings.quote)
        ex = (exchange or settings.exchanges[0]).lower()
        mt = (market_type or settings.market_types[0]).lower()
        try:
            df = get_manager().fetch_ohlcv(ex, mt, sym, timeframe, limit=limit)
        except Exception as exc:
            raise HTTPException(status_code=502, detail={"error": "exchange_unavailable", "detail": type(exc).__name__})
        if df is None or df.empty:
            raise HTTPException(status_code=404, detail={"error": "candles_not_found", "detail": sym})
        rows = [
            [int(r.ts), float(r.open), float(r.high), float(r.low), float(r.close), float(r.volume)]
            for r in df.itertuples()
        ]
        return {"symbol": sym, "exchange": ex, "market_type": mt, "timeframe": timeframe,
                "generated_at": utcnow_iso(), "candles": rows}

    @app.get("/api/v1/market/{symbol:path}")
    def market_detail(
        symbol: str,
        exchange: Optional[str] = Query(None),
        market_type: Optional[str] = Query(None),
    ):
        sym = _normalise_symbol(symbol, settings.quote)
        ex = (exchange or settings.exchanges[0]).lower()
        mt = (market_type or ("swap" if "swap" in settings.market_types and sym.endswith(":USDT") else settings.market_types[0])).lower()
        try:
            tickers = get_manager().fetch_tickers(ex, mt)
        except Exception:
            raise HTTPException(status_code=502, detail={"error": "exchange_unavailable", "detail": f"{ex}:{mt}"})
        ticker = tickers.get(sym)
        if not ticker:
            raise HTTPException(status_code=404, detail={"error": "market_not_found", "detail": f"{sym} on {ex}:{mt}"})
        stored = db.latest_analysis(get_conn(), sym, ex)
        summary = None
        if stored:
            summary = {
                "score": stored.get("score"),
                "category": stored.get("category"),
                "direction": stored.get("direction"),
                "confidence": stored.get("confidence"),
                "state": stored.get("state"),
                "generated_at": stored.get("generated_at"),
            }
        return {
            "symbol": sym,
            "exchange": ex,
            "market_type": mt,
            "price": ticker.get("last"),
            "change_24h": ticker.get("percentage"),
            "high_24h": ticker.get("high"),
            "low_24h": ticker.get("low"),
            "quote_volume_24h": ticker.get("quoteVolume"),
            "updated_at": utcnow_iso(),
            "analysis_summary": summary,
        }

    @app.get("/api/v1/analysis/{symbol:path}")
    def analysis_detail(
        symbol: str,
        exchange: Optional[str] = Query(None),
        market_type: Optional[str] = Query(None),
        live: bool = Query(True),
    ):
        sym = _normalise_symbol(symbol, settings.quote)
        ex = (exchange or settings.exchanges[0]).lower()
        mt = (market_type or ("swap" if sym.endswith(":USDT") else settings.market_types[0])).lower()
        key = f"{ex}:{mt}:{sym}"
        cache = shared["analysis_cache"]
        now = time.time()
        if live and key in cache and now - cache[key][0] < 60:
            return cache[key][1]
        if live:
            try:
                res = analyze_symbol(get_manager(), ex, mt, sym, settings=settings)
            except Exception as exc:
                raise HTTPException(status_code=502, detail={"error": "analysis_failed", "detail": type(exc).__name__})
            if res.get("error"):
                raise HTTPException(status_code=404, detail={"error": res["error"], "detail": sym})
            cache[key] = (now, res)
            return res
        stored = db.latest_analysis(get_conn(), sym, ex)
        if not stored:
            raise HTTPException(status_code=404, detail={"error": "no_stored_analysis", "detail": sym})
        return stored

    @app.get("/api/v1/performance")
    def performance():
        conn_ = get_conn()
        return {
            "generated_at": utcnow_iso(),
            "paper": paper_stats(conn_),
            "backtest": db.latest_backtest(conn_),
            "disclaimer": "Backtest and paper metrics are historical simulations. Small samples are not meaningful.",
        }

    @app.get("/api/v1/settings")
    def settings_view():
        return {
            "version": __version__,
            "timeframes": settings.timeframes,
            "exchanges": settings.exchanges,
            "quote": settings.quote,
            "market_types": settings.market_types,
            "max_symbols": settings.max_symbols,
            "min_quote_volume": settings.min_quote_volume,
            "thresholds": {"min_score": settings.min_score, "min_agreement": settings.min_agreement},
            "weights": settings.weights,
            "timeframe_weights": settings.tf_weights,
            "rr_targets": settings.rr_targets,
            "costs": {"fee_bps": settings.fee_bps, "slippage_bps": settings.slippage_bps,
                      "funding_bps_per_8h": settings.funding_bps_per_8h},
            "telegram_enabled": bool(settings.telegram_enabled and settings.telegram_bot_token),
            "analysis_only": True,
            "automatic_trading": False,
            "vst_demo_enabled": os.getenv("HUNTER_BINGX_VST_ENABLED", "").lower() in {"1", "true", "yes"},
            "live_trading": False,
            "disclaimer": DISCLAIMER,
        }

    return app


app = None  # populated lazily by `hunter.api:create_app` (see scripts/serve.py)
