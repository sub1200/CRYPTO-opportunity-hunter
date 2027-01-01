"""Scheduled scan orchestration: discovery -> analysis -> signals -> alerts -> artifacts."""
from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from threading import local
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__, db
from .config import Settings, get_settings
from .engine import analyze_symbol, build_regime
from .exchanges import ExchangeManager
from .models import SignalDocument, utcnow_iso
from .news import attach_symbols, detect_conflicts, fetch_news
from .paper import open_from_signal, paper_stats, update_open_trades
from .signals import evaluate_signal
from .telegram import TelegramNotifier

logger = logging.getLogger(__name__)

LIMITATIONS = [
    "Analysis is public-data only (no trading credentials, no order execution).",
    "GitHub Actions scheduled jobs are not a 24/7 server; runs may be delayed or skipped.",
    "Derivatives fields depend on venue support and may be unavailable.",
    "Scores reflect evidence strength, not probability of profit.",
    "Backtest and paper-trading metrics are historical simulations, not guarantees.",
]


def _key(exchange: str, market_type: str, symbol: str) -> str:
    return f"{exchange}:{market_type}:{symbol}"


def load_state(conn, settings: Optional[Settings] = None) -> None:
    """Restore signals + notification dedup keys from state.json.

    GitHub Actions runners are ephemeral, so state is carried between runs through
    the published JSON artifact instead of relying on a local database file.
    """
    settings = settings or get_settings()
    path = Path(settings.artifact_dir) / "state.json"
    if not path.is_file():
        return
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    for sig in state.get("signals", []):
        try:
            if not db.get_signal(conn, sig["id"]):
                db.save_signal(conn, SignalDocument(**sig))
        except Exception:
            continue
    for n in state.get("notifications", []):
        try:
            db.record_notification(conn, n["dedup_key"], n.get("event", "unknown"),
                                   n.get("signal_id"), n.get("chat_id"), bool(n.get("ok", True)))
        except Exception:
            continue
    bt = state.get("backtest")
    if bt:
        try:
            db.save_backtest(conn, bt.get("id", "latest"), bt.get("symbol", ""), bt.get("exchange", ""),
                             bt.get("timeframe", ""), bt.get("params") or {}, bt.get("metrics") or {},
                             bt.get("equity_curve") or [])
        except Exception:
            pass


def save_state(conn, settings: Optional[Settings] = None) -> None:
    settings = settings or get_settings()
    out_dir = Path(settings.artifact_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = conn.execute(
        "SELECT dedup_key, signal_id, event, chat_id, ok FROM notifications ORDER BY id DESC LIMIT 500"
    ).fetchall()
    state = {
        "saved_at": utcnow_iso(),
        "signals": db.active_signals(conn)[:100],
        "notifications": [dict(r) for r in rows],
        "backtest": db.latest_backtest(conn),
    }
    (out_dir / "state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


def run_scan(
    settings: Optional[Settings] = None,
    manager: Optional[ExchangeManager] = None,
    conn=None,
    notify: bool = True,
    publish: bool = True,
    symbols_limit: Optional[int] = None,
    with_news: bool = True,
) -> Dict[str, Any]:
    settings = settings or get_settings()
    injected_manager = manager is not None
    manager = manager or ExchangeManager(settings)
    conn = conn or db.init_db()
    load_state(conn, settings)
    started = time.time()
    profile_started = time.perf_counter()
    phase_timings: Dict[str, Any] = {}
    symbol_timings: List[Dict[str, Any]] = []
    started_at = utcnow_iso()
    scan_id = db.start_scan(conn, ",".join(settings.exchanges))
    errors: List[str] = []
    notifier = TelegramNotifier(settings, conn) if notify else None

    # ------------------------------------------------------------ discovery
    phase_started = time.perf_counter()
    discovery_timings: Dict[str, float] = {}
    candidates: List[Dict[str, Any]] = []
    for pair in manager.configured_pairs():
        pair_started = time.perf_counter()
        try:
            rows = manager.top_symbols(
                pair["exchange"], pair["market_type"],
                limit=settings.max_symbols, min_quote_volume=settings.min_quote_volume,
            )
            candidates.extend(rows)
        except Exception as exc:  # pragma: no cover - network dependent
            errors.append(f"discovery {pair['exchange']}:{pair['market_type']}: {type(exc).__name__}")
        finally:
            discovery_timings[f"{pair['exchange']}:{pair['market_type']}"] = round(time.perf_counter() - pair_started, 3)
    candidates.sort(key=lambda r: r.get("quote_volume_24h") or 0, reverse=True)
    limit = symbols_limit or settings.max_symbols
    selected = candidates[:limit]
    phase_timings["discovery_sec"] = round(time.perf_counter() - phase_started, 3)
    phase_timings["discovery_by_market_sec"] = discovery_timings

    # ------------------------------------------------------------ shared context
    phase_started = time.perf_counter()
    regime = build_regime(manager, settings)
    phase_timings["regime_sec"] = round(time.perf_counter() - phase_started, 3)
    news_items: List[Dict[str, Any]] = []
    phase_started = time.perf_counter()
    if with_news:
        try:
            bases = sorted({c["symbol"].split("/")[0] for c in selected})[:8]
            news_items = fetch_news(bases, max_items=60)
            attach_symbols(news_items, [c["symbol"].split("/")[0] for c in selected])
            for it in news_items:
                db.upsert_news(conn, it)
        except Exception as exc:  # pragma: no cover
            errors.append(f"news: {type(exc).__name__}")
    phase_timings["news_sec"] = round(time.perf_counter() - phase_started, 3)

    opportunities: List[Dict[str, Any]] = []
    new_signals: List[Dict[str, Any]] = []
    analyses: Dict[str, Any] = {}
    now = utcnow_iso()

    phase_started = time.perf_counter()
    analysis_local = local()

    def analyze_candidate(candidate):
        symbol = candidate["symbol"]
        exchange = candidate["exchange"]
        market_type = candidate["market_type"]
        symbol_started = time.perf_counter()
        worker_manager = manager if injected_manager else getattr(analysis_local, "manager", None)
        if worker_manager is None:
            # Each worker owns its CCXT clients; do not share mutable exchange sessions
            # across threads. Market metadata is cached per worker by ExchangeManager.
            worker_manager = ExchangeManager(settings)
            analysis_local.manager = worker_manager
        try:
            result = analyze_symbol(
                worker_manager, exchange, market_type, symbol,
                settings=settings, regime=regime, news_items=[
                    n for n in news_items if symbol.split("/")[0] in (n.get("symbols") or [])
                ][:5],
                created_at=now,
            )
            return candidate, result, round(time.perf_counter() - symbol_started, 3), None
        except Exception as exc:  # pragma: no cover - network dependent
            return candidate, None, round(time.perf_counter() - symbol_started, 3), f"{type(exc).__name__}: {exc}"

    # Keep DB writes and signal lifecycle on the main thread. In production each
    # analysis worker owns its own exchange clients; tests may inject a fake manager.
    for c in selected:
        db.upsert_market(conn, {**c, "updated_at": utcnow_iso()})

    workers = 1 if injected_manager else max(1, min(16, int(settings.analysis_workers)))
    if workers == 1:
        analyzed = [analyze_candidate(c) for c in selected]
    else:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="hunter-analysis") as pool:
            analyzed = list(pool.map(analyze_candidate, selected))

    for c, res, duration, error in analyzed:
        symbol, exchange, market_type = c["symbol"], c["exchange"], c["market_type"]
        key = _key(exchange, market_type, symbol)
        if error:
            errors.append(f"{exchange}:{market_type}:{symbol}: {error}")
            symbol_timings.append({"market": key, "duration_sec": duration, "result": "exception"})
            continue
        if res.get("error"):
            errors.append(f"{exchange}:{market_type}:{symbol}: {res['error']}")
            symbol_timings.append({"market": key, "duration_sec": duration, "result": res["error"]})
            continue
        analyses[key] = res
        symbol_timings.append({"market": key, "duration_sec": duration, "result": "ok"})
        db.save_analysis(conn, symbol, exchange, market_type, float(res.get("score") or 0),
                         res.get("direction") or "NEUTRAL", res)

        sig = res.get("signal")
        opportunities.append(
            {
                "symbol": symbol,
                "exchange": exchange,
                "market_type": market_type,
                "price": res.get("price"),
                "score": res.get("score"),
                "category": res.get("category"),
                "confidence": res.get("confidence"),
                "direction": res.get("direction"),
                "state": res.get("state"),
                "has_signal": bool(sig),
                "timeframes_supported": (sig or {}).get("timeframes_supported", []),
                "score_breakdown": res.get("score_breakdown"),
                "generated_at": now,
            }
        )
        if sig:
            existing = db.get_signal(conn, sig["id"])
            doc = SignalDocument(**sig)
            if existing:
                doc.status = existing.get("status", "ACTIVE")
            already_tracking = db.find_active_signal(
                conn, sig["exchange"], sig["market_type"], sig["symbol"], sig["direction"], exclude_id=sig["id"]
            )
            if not existing and already_tracking:
                # Same setup is already being tracked (different hour bucket) — skip
                # the duplicate; the lifecycle loop below keeps its price fresh.
                continue
            db.save_signal(conn, doc)
            if not existing:
                new_signals.append(sig)
                if notifier:
                    notifier.notify_signal(sig)
                open_from_signal(conn, sig)

    phase_timings["analysis_workers"] = workers
    phase_timings["analysis_sec"] = round(time.perf_counter() - phase_started, 3)
    phase_timings["symbols_sec"] = round(sum(x["duration_sec"] for x in symbol_timings), 3)
    slowest_symbols = sorted(symbol_timings, key=lambda x: x["duration_sec"], reverse=True)[:10]

    # ------------------------------------------------------------ signal lifecycle
    phase_started = time.perf_counter()
    active = db.active_signals(conn)
    prices: Dict[str, float] = {}
    for key, res in analyses.items():
        if res.get("price"):
            prices[key] = float(res["price"])
    ticker_cache: Dict[str, Dict[str, Any]] = {}

    def price_for(exchange: str, market_type: str, symbol: str) -> Optional[float]:
        k = _key(exchange, market_type, symbol)
        if k in prices:
            return prices[k]
        tk = f"{exchange}:{market_type}"
        if tk not in ticker_cache:
            ticker_cache[tk] = manager.fetch_tickers(exchange, market_type)
        t = (ticker_cache[tk] or {}).get(symbol)
        if t and t.get("last"):
            prices[k] = float(t["last"])
            return prices[k]
        return None

    updated_signals: List[Dict[str, Any]] = []
    now_iso = utcnow_iso()
    ttl_hours = float(getattr(settings, "signal_ttl_hours", 48) or 0)
    configured = {str(e).lower() for e in settings.exchanges}
    for sig in active:
        # Expire signals older than the TTL, or from venues we no longer scan, so the
        # ACTIVE list never fills up with rows whose price can never move again.
        expired = False
        if configured and str(sig.get("exchange", "")).lower() not in configured:
            expired = True
        elif ttl_hours > 0:
            try:
                created = datetime.fromisoformat(str(sig.get("created_at", "")).replace("Z", "+00:00"))
                age_h = (datetime.now(timezone.utc) - created).total_seconds() / 3600.0
                expired = age_h > ttl_hours
            except (ValueError, TypeError):
                expired = False
        if expired:
            sig["status"] = "EXPIRED"
            sig["updated_at"] = now_iso
            try:
                db.save_signal(conn, SignalDocument(**sig))
            except Exception:
                db.update_signal_status(conn, sig["id"], "EXPIRED")
            updated_signals.append({"id": sig["id"], "symbol": sig["symbol"], "status": "EXPIRED", "events": ["expired"]})
            continue

        price = price_for(sig["exchange"], sig["market_type"], sig["symbol"])
        if price is None:
            continue
        res = analyses.get(_key(sig["exchange"], sig["market_type"], sig["symbol"]))
        opposite = False
        if res:
            opp_bos = "bearish" if sig["direction"] == "LONG" else "bullish"
            for tf in ("4h", "1h"):
                view = (res.get("timeframes") or {}).get(tf) or {}
                st = view.get("structure") or {}
                if st.get("bos") == opp_bos or st.get("choch") == opp_bos:
                    opposite = True
                    break
        result = evaluate_signal(sig, price, opposite_structure=opposite)
        events = result["events"]
        price_changed = sig.get("price") != price
        status_changed = result["status"] != sig.get("status")
        if price_changed:
            sig["price"] = price
        if status_changed:
            sig["status"] = result["status"]
            if result["status"] == "INVALIDATED":
                sig["state"] = "INVALIDATED"
        if price_changed or status_changed:
            sig["updated_at"] = now_iso
            try:
                db.save_signal(conn, SignalDocument(**sig))
            except Exception:
                db.update_signal_status(conn, sig["id"], result["status"])
        if status_changed:
            updated_signals.append({"id": sig["id"], "symbol": sig["symbol"], "status": result["status"], "events": events})
        for ev in events:
            if notifier:
                if ev == "tp_hit":
                    notifier.notify_event(sig, "tp_hit", extra=f"Status now {result['status']}")
                else:
                    notifier.notify_event(sig, ev)

    phase_timings["signal_lifecycle_sec"] = round(time.perf_counter() - phase_started, 3)

    # ------------------------------------------------------------ paper trading
    phase_started = time.perf_counter()
    try:
        paper_events = update_open_trades(conn, prices)
    except Exception as exc:  # pragma: no cover
        paper_events = []
        errors.append(f"paper: {type(exc).__name__}")
    phase_timings["paper_trading_sec"] = round(time.perf_counter() - phase_started, 3)

    opportunities.sort(key=lambda o: o.get("score") or 0, reverse=True)
    status = "ok" if not errors else ("partial" if analyses else "failed")
    duration = round(time.time() - started, 2)
    phase_timings["pre_publish_sec"] = round(time.perf_counter() - profile_started, 3)
    meta = {"duration_sec": duration, "phase_timings": phase_timings, "slowest_symbols": slowest_symbols,
            "weights": settings.weights, "thresholds": {"min_score": settings.min_score}}
    db.finish_scan(conn, scan_id, status, len(analyses), len(opportunities), len(new_signals), errors[:30], meta)
    db.set_kv(conn, "last_opportunities", opportunities[:80])
    db.set_kv(conn, "last_regime", regime)
    db.set_kv(conn, "last_scan_meta", {"scan_id": scan_id, "finished_at": utcnow_iso(), "status": status,
                                       "duration_sec": duration, "symbols_scanned": len(analyses),
                                       "phase_timings": phase_timings, "slowest_symbols": slowest_symbols})

    result = {
        "scan_id": scan_id,
        "started_at": started_at,
        "finished_at": utcnow_iso(),
        "status": status,
        "duration_sec": duration,
        "symbols_scanned": len(analyses),
        "opportunities": opportunities,
        "new_signals": new_signals,
        "updated_signals": updated_signals,
        "paper_events": paper_events,
        "errors": errors[:30],
        "market_condition": regime,
        "news_conflicts": detect_conflicts(news_items) if news_items else [],
        "performance": {"phase_timings": phase_timings, "slowest_symbols": slowest_symbols},
    }
    if publish:
        publish_started = time.perf_counter()
        result["artifacts"] = publish_artifacts(conn, result, settings, analyses=analyses, manager=manager)
        phase_timings["publish_sec"] = round(time.perf_counter() - publish_started, 3)
        result["performance"]["phase_timings"] = phase_timings
    return result


def publish_artifacts(conn, scan_result: Dict[str, Any], settings: Optional[Settings] = None,
                      analyses: Optional[Dict[str, Any]] = None,
                      manager: Optional[ExchangeManager] = None) -> Dict[str, str]:
    """Write JSON artifacts for the Android app (GitHub Pages friendly)."""
    settings = settings or get_settings()
    out_dir = Path(settings.artifact_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    generated = utcnow_iso()

    active = db.list_signals(conn, status="ACTIVE", limit=50)
    active_full: List[Dict[str, Any]] = []
    for s in active[:30]:
        full = db.get_signal(conn, s["id"])
        if full:
            active_full.append(full)
    history = db.list_signals(conn, limit=120)

    def write(name: str, payload: Any) -> str:
        path = out_dir / name
        path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        return str(path)

    # Slim analyses map for the "multi-timeframe analysis" screen (top 20 by score).
    analyses_map: Dict[str, Any] = {}
    if analyses:
        ranked = sorted(analyses.items(), key=lambda kv: float(kv[1].get("score") or 0), reverse=True)[:20]
        for key, res in ranked:
            analyses_map[key] = {
                "symbol": res.get("symbol"),
                "exchange": res.get("exchange"),
                "market_type": res.get("market_type"),
                "generated_at": res.get("generated_at"),
                "price": res.get("price"),
                "direction": res.get("direction"),
                "score": res.get("score"),
                "category": res.get("category"),
                "confidence": res.get("confidence"),
                "state": res.get("state"),
                "score_breakdown": res.get("score_breakdown"),
                "aggregation": res.get("aggregation"),
                "timeframes": res.get("timeframes"),
                "derivatives": res.get("derivatives"),
                "btc_regime": res.get("btc_regime"),
                "news": res.get("news") or [],
            }
    write("analyses.json", {"generated_at": generated, "items": analyses_map})

    # Real OHLCV candles for the interactive chart (top 10 symbols, 1h, 200 bars).
    charts: Dict[str, Any] = {}
    if manager is not None and scan_result.get("opportunities"):
        for opp in scan_result["opportunities"][:10]:
            try:
                df = manager.fetch_ohlcv(opp["exchange"], opp["market_type"], opp["symbol"], "1h", limit=200)
                if df is not None and len(df) > 10:
                    candles = [
                        [int(r.ts), float(r.open), float(r.high), float(r.low), float(r.close), float(r.volume)]
                        for r in df.itertuples()
                    ]
                    charts[f"{opp['exchange']}:{opp['market_type']}:{opp['symbol']}"] = {
                        "timeframe": "1h", "candles": candles,
                    }
            except Exception:  # pragma: no cover - network dependent
                continue
    write("charts.json", {"generated_at": generated, "items": charts})

    backtest_payload = db.latest_backtest(conn)
    if backtest_payload is None and (out_dir / "backtest.json").is_file():
        try:
            backtest_payload = json.loads((out_dir / "backtest.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            backtest_payload = None

    latest = {
        "generated_at": generated,
        "version": __version__,
        "scan": {
            "scan_id": scan_result.get("scan_id"),
            "finished_at": scan_result.get("finished_at"),
            "status": scan_result.get("status"),
            "duration_sec": scan_result.get("duration_sec"),
            "symbols_scanned": scan_result.get("symbols_scanned"),
            "errors": scan_result.get("errors", []),
            "performance": scan_result.get("performance", {}),
        },
        "market_condition": scan_result.get("market_condition"),
        "opportunities": scan_result.get("opportunities", [])[:60],
        "signals": active_full,
        "signal_history": history,
        "analyses": analyses_map,
        "markets": db.list_markets(conn, limit=200),
        "news": db.list_news(conn, limit=20),
        "news_conflicts": scan_result.get("news_conflicts", []),
        "performance": {"paper": paper_stats(conn), "backtest": backtest_payload},
        "limitations": LIMITATIONS,
        "disclaimer": "Analysis only. Not financial advice. No automatic trading. No trading API keys.",
    }
    save_state(conn, settings)
    paths = {
        "latest": write("latest.json", latest),
        "opportunities": write("opportunities.json", {"generated_at": generated, "items": latest["opportunities"]}),
        "signals": write("signals.json", {"generated_at": generated, "items": active_full, "history": history}),
        "markets": write("markets.json", {"generated_at": generated, "items": latest["markets"]}),
        "performance": write("performance.json", {"generated_at": generated, **latest["performance"]}),
        "health": write("health.json", {
            "status": scan_result.get("status"),
            "generated_at": generated,
            "version": __version__,
            "last_scan": latest["scan"],
            "disclaimer": latest["disclaimer"],
        }),
    }
    return paths
