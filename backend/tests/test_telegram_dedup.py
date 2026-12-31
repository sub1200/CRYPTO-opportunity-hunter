"""Telegram notification formatting and duplicate prevention tests."""
from hunter import db
from hunter.config import Settings
from hunter.models import SignalDocument
from hunter.signals import build_trade_plan
from hunter.telegram import TelegramNotifier


def _signal_doc():
    plan = build_trade_plan("LONG", 100.0, 2.0, {"support": 98.0}, Settings(db_path=":memory:"))
    return SignalDocument(
        id="tg001",
        created_at="2026-01-01T00:00:00Z",
        symbol="BTC/USDT",
        exchange="binance",
        market_type="spot",
        direction="LONG",
        state="EARLY",
        opportunity_score=82.0,
        category="Very Strong",
        confidence=70.0,
        price=100.0,
        plan=plan,
        holding_period="4-12 hours",
        timeframes_supported=["1h", "4h"],
        reasons_for_signal=["BOS on 1h"],
        btc_condition={"available": True, "btc_trend": "bullish", "market_condition": "risk-on"},
    ).model_dump()


def test_notify_prevents_duplicates():
    conn = db.init_db(db.connect(":memory:"))
    settings = Settings(db_path=":memory:", telegram_enabled=True,
                        telegram_bot_token="TEST_TOKEN", telegram_chat_id="123")
    notifier = TelegramNotifier(settings, conn)
    sent = []

    def fake_post(text):
        sent.append(text)
        return True, None

    notifier._post = fake_post
    sig = _signal_doc()
    assert notifier.notify_signal(sig) is True
    assert notifier.notify_signal(sig) is False  # duplicate suppressed
    assert len(sent) == 1
    assert "BTC/USDT" in sent[0]
    assert "Signal ID: tg001" in sent[0]

    assert notifier.notify_event(sig, "entry_reached") is True
    assert notifier.notify_event(sig, "entry_reached") is False
    assert len(sent) == 2


def test_disabled_notifier_does_nothing():
    conn = db.init_db(db.connect(":memory:"))
    settings = Settings(db_path=":memory:", telegram_enabled=False)
    notifier = TelegramNotifier(settings, conn)
    assert notifier.enabled is False
    assert notifier.notify_signal(_signal_doc()) is False


def test_format_signal_contains_required_levels():
    settings = Settings(db_path=":memory:")
    notifier = TelegramNotifier(settings, None)
    text = notifier.format_signal(_signal_doc())
    for token in ("Score", "Entry zone", "Stop:", "TP1", "TP2", "TP3", "R/R", "Timeframes"):
        assert token in text
