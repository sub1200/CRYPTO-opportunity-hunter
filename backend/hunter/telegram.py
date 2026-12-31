"""Telegram alerts. Credentials come from environment variables only and are never logged."""
from __future__ import annotations

import logging
import sqlite3
from typing import Any, Dict, Optional

import httpx

from .config import Settings, get_settings
from .db import notification_exists, record_notification

logger = logging.getLogger(__name__)
API_BASE = "https://api.telegram.org"


def _fmt(value: Any, digits: int = 6) -> str:
    try:
        f = float(value)
        if abs(f) >= 100:
            return f"{f:,.2f}"
        if abs(f) >= 1:
            return f"{f:,.4f}"
        return f"{f:.6f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return "n/a"


class TelegramNotifier:
    def __init__(self, settings: Optional[Settings] = None, conn: Optional[sqlite3.Connection] = None):
        self.settings = settings or get_settings()
        self.conn = conn
        self.enabled = bool(
            self.settings.telegram_enabled
            and self.settings.telegram_bot_token
            and self.settings.telegram_chat_id
        )

    def _post(self, text: str) -> tuple[bool, Optional[str]]:
        if not self.enabled:
            return False, "telegram disabled"
        url = f"{API_BASE}/bot{self.settings.telegram_bot_token}/sendMessage"
        try:
            resp = httpx.post(
                url,
                json={
                    "chat_id": self.settings.telegram_chat_id,
                    "text": text,
                    "disable_web_page_preview": True,
                },
                timeout=15.0,
            )
            if resp.status_code == 200 and resp.json().get("ok"):
                return True, None
            # Never include the URL (it contains the bot token) in logs/errors.
            return False, f"telegram_http_{resp.status_code}"
        except httpx.HTTPError as exc:
            return False, f"telegram_request_error:{type(exc).__name__}"

    def notify(self, event: str, dedup_key: str, text: str, signal_id: Optional[str] = None) -> bool:
        if not self.enabled:
            return False
        if self.conn is not None and notification_exists(self.conn, dedup_key):
            return False
        ok, err = self._post(text)
        if self.conn is not None:
            record_notification(self.conn, dedup_key, event, signal_id, self.settings.telegram_chat_id, ok, err)
        if not ok:
            logger.warning("telegram notify failed event=%s err=%s", event, err)
        return ok

    # ------------------------------------------------------------------ formatting
    def format_signal(self, signal: Dict[str, Any]) -> str:
        plan = signal.get("plan", {})
        direction = signal.get("direction", "?")
        arrow = "🟢 LONG" if direction == "LONG" else "🔴 SHORT"
        lines = [
            f"🎯 {arrow} — {signal.get('symbol')} [{signal.get('exchange')} · {signal.get('market_type')}]",
            f"Score {signal.get('opportunity_score')} ({signal.get('category')}) · Confidence {signal.get('confidence')} · {signal.get('state')}",
            f"Price: {_fmt(signal.get('price'))}",
            f"Entry zone: {_fmt(plan.get('entry_low'))} – {_fmt(plan.get('entry_high'))}",
            f"Stop: {_fmt(plan.get('stop_loss'))} · TP1 {_fmt(plan.get('tp1'))} · TP2 {_fmt(plan.get('tp2'))} · TP3 {_fmt(plan.get('tp3'))}",
            f"R/R (TP1): {plan.get('risk_reward')} · ATR {_fmt(plan.get('atr'))} · Hold: {signal.get('holding_period')}",
            f"Timeframes: {', '.join(signal.get('timeframes_supported') or []) or 'n/a'}",
        ]
        reasons = signal.get("reasons_for_signal") or []
        if reasons:
            lines.append("Why: " + " | ".join(reasons[:3]))
        btc = signal.get("btc_condition") or {}
        if btc.get("available"):
            lines.append(f"BTC: {btc.get('btc_trend')} · market {btc.get('market_condition')}")
        lines.append(f"Signal ID: {signal.get('id')}")
        lines.append("Analysis only — not financial advice.")
        return "\n".join(lines)

    def notify_signal(self, signal: Dict[str, Any]) -> bool:
        return self.notify("new_signal", f"{signal['id']}:new_signal", self.format_signal(signal), signal["id"])

    def notify_event(self, signal: Dict[str, Any], event: str, extra: Optional[str] = None) -> bool:
        titles = {
            "entry_reached": "📍 Entry zone reached",
            "sl_hit": "🛑 Stop loss reached",
            "tp_hit": "✅ Take profit reached",
            "invalidated": "⚠️ Signal invalidated",
            "structure_change": "🔄 Significant market structure change",
            "risk_warning": "⚠️ Risk warning",
        }
        title = titles.get(event, f"Update: {event}")
        plan = signal.get("plan", {})
        text = "\n".join(
            [
                f"{title} — {signal.get('symbol')} [{signal.get('exchange')}] {signal.get('direction')}",
                f"Price now: {_fmt(signal.get('price'))} · Entry {_fmt(plan.get('entry_low'))}–{_fmt(plan.get('entry_high'))}",
                f"Stop {_fmt(plan.get('stop_loss'))} · TP1 {_fmt(plan.get('tp1'))} · TP2 {_fmt(plan.get('tp2'))} · TP3 {_fmt(plan.get('tp3'))}",
                (extra or ""),
                f"Signal ID: {signal.get('id')}",
            ]
        ).strip()
        return self.notify(event, f"{signal['id']}:{event}", text, signal["id"])
