"""News module tests: RSS parsing, deterministic classification, conflict detection."""
from hunter.news import classify, detect_conflicts, parse_feed, rank_news_item

SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Test</title>
<item>
  <title>Binance announces official listing of NEWTOKEN</title>
  <link>https://example.com/a</link>
  <pubDate>Mon, 01 Jan 2026 10:00:00 GMT</pubDate>
  <description>&lt;p&gt;Exchange confirmed the listing after review.&lt;/p&gt;</description>
</item>
<item>
  <title>Rumored: NEWTOKEN could be delisted next week, sources say</title>
  <link>https://example.com/b</link>
  <pubDate>Tue, 02 Jan 2026 11:00:00 GMT</pubDate>
  <description>Unconfirmed speculation about a ban.</description>
</item>
</channel></rss>"""


def test_parse_feed_extracts_items_with_timestamp_and_url():
    items = parse_feed(SAMPLE_RSS, "TestSource")
    assert len(items) == 2
    first = items[0]
    assert first["title"].startswith("Binance announces")
    assert first["url"] == "https://example.com/a"
    assert first["published_at"] == "2026-01-01T10:00:00Z"
    assert first["source"] == "TestSource"
    assert "<p>" not in first["summary"]


def test_parse_feed_handles_invalid_xml():
    assert parse_feed("not xml at all", "X") == []


def test_classify_confirmed_vs_rumor_vs_unverified():
    assert classify("Binance announces official listing of NEWTOKEN")["classification"] == "confirmed"
    assert classify("Rumored: token could be delisted, sources say")["classification"] == "rumor"
    assert classify("Weekly market roundup")["classification"] == "unverified"


def test_classify_sentiment_sign():
    assert classify("Token surges after partnership announcement")["sentiment"] > 0
    assert classify("Exchange hacked, token plunges")["sentiment"] < 0
    assert classify("Weekly roundup")["sentiment"] == 0.0


def test_rank_news_item_adds_stable_id():
    item = {"title": "Test", "url": "https://example.com/x", "summary": ""}
    ranked = rank_news_item(item)
    assert len(ranked["id"]) == 16
    assert ranked["classification"] in ("confirmed", "rumor", "unverified")


def test_detect_conflicts_flags_opposite_sentiment():
    items = [
        {"title": "Token surges on adoption news", "summary": "", "url": "u1", "source": "A",
         "symbols": ["ABC"], "sentiment": 0.8},
        {"title": "Token plunges after exploit", "summary": "", "url": "u2", "source": "B",
         "symbols": ["ABC"], "sentiment": -0.8},
    ]
    conflicts = detect_conflicts(items)
    assert len(conflicts) == 1
    assert conflicts[0]["symbol"] == "ABC"
