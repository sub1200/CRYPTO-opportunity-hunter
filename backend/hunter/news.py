"""Optional news research module (free public RSS feeds, deterministic rules).

No paid AI APIs. Classification and sentiment use keyword rules and are clearly
labelled as automated heuristics. Every item keeps its source URL and timestamp.
"""
from __future__ import annotations

import hashlib
import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

import httpx

RSS_FEEDS = [
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Cointelegraph", "https://cointelegraph.com/rss"),
    ("Decrypt", "https://decrypt.co/feed"),
    ("CryptoSlate", "https://cryptoslate.com/feed/"),
]

CONFIRMED_WORDS = [
    "announces", "announced", "launches", "launched", "confirms", "confirmed", "official",
    "partnership", "integrates", "integration", "lists", "listing", "approved", "approval",
    "mainnet", "upgrade", "airdrop", "filing", "signed", "completes", "acquires",
]
RUMOR_WORDS = [
    "rumor", "rumour", "reportedly", "allegedly", "unconfirmed", "speculation", "speculate",
    "sources say", "leak", "leaked", "could", "may", "might", "hinted", "teaser",
]
POSITIVE_WORDS = [
    "surge", "rally", "soars", "jumps", "gains", "bullish", "partnership", "adoption",
    "approval", "approved", "upgrade", "record high", "inflows", "accumulat", "breakout",
    "buys", "invests", "expands",
]
NEGATIVE_WORDS = [
    "crash", "plunge", "hack", "hacked", "exploit", "lawsuit", "ban", "bearish", "dump",
    "fraud", "liquidat", "delist", "outflows", "slump", "tumbles", "sec sues", "investigation",
]

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


def _strip_html(text: Optional[str]) -> str:
    if not text:
        return ""
    return WS_RE.sub(" ", html.unescape(TAG_RE.sub(" ", text))).strip()


def _parse_date(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None


def classify(title: str, summary: str = "") -> Dict[str, Any]:
    text = f"{title} {summary}".lower()
    confirm_hits = sum(1 for w in CONFIRMED_WORDS if w in text)
    rumor_hits = sum(1 for w in RUMOR_WORDS if w in text)
    if rumor_hits > 0 and rumor_hits >= confirm_hits:
        classification = "rumor"
    elif confirm_hits > 0:
        classification = "confirmed"
    else:
        classification = "unverified"

    pos = sum(1 for w in POSITIVE_WORDS if w in text)
    neg = sum(1 for w in NEGATIVE_WORDS if w in text)
    total = pos + neg
    sentiment = 0.0 if total == 0 else round((pos - neg) / total, 3)
    return {"classification": classification, "sentiment": sentiment, "positive_hits": pos, "negative_hits": neg}


def parse_feed(xml_text: str, source: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items
    entries = root.findall(".//item")
    if not entries:
        # Atom feeds
        ns = {"a": "http://www.w3.org/2005/Atom"}
        entries = root.findall(".//a:entry", ns)
    for entry in entries[:40]:
        title = _strip_html(entry.findtext("title"))
        link = entry.findtext("link") or ""
        if not link:
            link_el = entry.find("{http://www.w3.org/2005/Atom}link")
            if link_el is not None:
                link = link_el.get("href", "")
        pub = entry.findtext("pubDate") or entry.findtext("{http://www.w3.org/2005/Atom}published")
        summary = _strip_html(entry.findtext("description") or entry.findtext("{http://www.w3.org/2005/Atom}summary"))
        if not title or not link:
            continue
        items.append(
            {
                "title": title,
                "url": link.strip(),
                "source": source,
                "published_at": _parse_date(pub),
                "summary": summary[:400],
            }
        )
    return items


def fetch_feed(url: str, source: str, timeout: float = 10.0) -> List[Dict[str, Any]]:
    try:
        resp = httpx.get(url, timeout=timeout, follow_redirects=True, headers={"User-Agent": "CryptoOpportunityHunter/1.0"})
        if resp.status_code != 200:
            return []
        return parse_feed(resp.text, source)
    except (httpx.HTTPError, ValueError):
        return []


def fetch_symbol_news(symbols: List[str], timeout: float = 10.0, per_symbol: int = 5) -> List[Dict[str, Any]]:
    """Google News RSS search per symbol (free, no key)."""
    items: List[Dict[str, Any]] = []
    for sym in symbols[:8]:
        base = sym.split("/")[0].upper()
        if base in ("USDT", "USDC", "BUSD"):
            continue
        query = quote_plus(f'"{base}" crypto')
        url = f"https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
        feed_items = fetch_feed(url, f"GoogleNews:{base}", timeout)
        for it in feed_items[:per_symbol]:
            it["symbols"] = [base]
            items.append(it)
    return items


def rank_news_item(item: Dict[str, Any]) -> Dict[str, Any]:
    cls = classify(item.get("title", ""), item.get("summary", ""))
    item.update(cls)
    item["id"] = hashlib.sha1(item["url"].encode("utf-8")).hexdigest()[:16]
    return item


def fetch_news(symbols: Optional[List[str]] = None, max_items: int = 60, timeout: float = 10.0) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for source, url in RSS_FEEDS:
        for it in fetch_feed(url, source, timeout)[:15]:
            it.setdefault("symbols", [])
            items.append(it)
    if symbols:
        items.extend(fetch_symbol_news(symbols, timeout=timeout))
    ranked = [rank_news_item(it) for it in items]
    seen = set()
    unique: List[Dict[str, Any]] = []
    for it in sorted(ranked, key=lambda x: x.get("published_at") or "", reverse=True):
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        unique.append(it)
    return unique[:max_items]


def attach_symbols(items: List[Dict[str, Any]], symbol_bases: List[str]) -> None:
    """Best-effort tagging of news with coin tickers found in the text."""
    for it in items:
        text = f"{it.get('title', '')} {it.get('summary', '')}".upper()
        found = set(it.get("symbols") or [])
        for base in symbol_bases:
            if backtick_free_contains(text, base.upper()):
                found.add(base.upper())
        it["symbols"] = sorted(found)


def backtick_free_contains(text: str, needle: str) -> bool:
    if not needle:
        return False
    return re.search(rf"(?<![A-Z0-9]){re.escape(needle)}(?![A-Z0-9])", text) is not None


def detect_conflicts(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Flag pairs of recent items with opposite sentiment about the same symbol."""
    conflicts: List[Dict[str, Any]] = []
    by_symbol: Dict[str, List[Dict[str, Any]]] = {}
    for it in items:
        for sym in it.get("symbols") or []:
            by_symbol.setdefault(sym, []).append(it)
    for sym, group in by_symbol.items():
        pos = [i for i in group if (i.get("sentiment") or 0) > 0.2]
        neg = [i for i in group if (i.get("sentiment") or 0) < -0.2]
        if pos and neg:
            conflicts.append(
                {
                    "symbol": sym,
                    "positive": {"title": pos[0]["title"], "url": pos[0]["url"], "source": pos[0].get("source")},
                    "negative": {"title": neg[0]["title"], "url": neg[0]["url"], "source": neg[0].get("source")},
                }
            )
    return conflicts[:10]
