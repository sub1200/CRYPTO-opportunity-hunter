"""BingX public market WebSocket transport for Spot and USDT-M Swap."""
from __future__ import annotations

import asyncio
import gzip
import json
import logging
import uuid
from typing import Any, AsyncIterator, Iterable, Optional

import websockets

logger = logging.getLogger(__name__)

ENDPOINTS = {
    "spot": "wss://open-api-ws.bingx.com/market",
    "swap": "wss://open-api-swap.bingx.com/swap-market",
}


def decode_frame(frame: str | bytes) -> str:
    """Decode BingX text or GZIP-compressed binary frames."""
    if isinstance(frame, str):
        return frame.strip()
    payload = bytes(frame)
    if payload[:2] == b"\x1f\x8b":
        payload = gzip.decompress(payload)
    return payload.decode("utf-8").strip()


def heartbeat_reply(message: str, market_type: str) -> Optional[str]:
    """Return the protocol-specific heartbeat response, if this is a ping."""
    if message == "Ping":
        return "Pong" if market_type == "swap" else None
    try:
        payload = json.loads(message)
    except (TypeError, ValueError):
        return None
    if isinstance(payload, dict) and "ping" in payload and market_type == "spot":
        reply: dict[str, Any] = {"pong": payload["ping"]}
        if "time" in payload:
            reply["time"] = payload["time"]
        return json.dumps(reply, separators=(",", ":"))
    return None


class BingXMarketStream:
    """Reconnectable public market stream. Each instance owns one WS connection."""

    def __init__(
        self,
        market_type: str,
        channels: Iterable[str],
        reconnect_min_seconds: float = 1.0,
        reconnect_max_seconds: float = 30.0,
    ) -> None:
        if market_type not in ENDPOINTS:
            raise ValueError("market_type must be 'spot' or 'swap'")
        self.market_type = market_type
        self.channels = tuple(dict.fromkeys(str(ch).strip() for ch in channels if str(ch).strip()))
        if not self.channels:
            raise ValueError("at least one BingX channel is required")
        if len(self.channels) > 200:
            raise ValueError("BingX allows at most 200 topics per connection")
        self.reconnect_min_seconds = max(0.1, float(reconnect_min_seconds))
        self.reconnect_max_seconds = max(self.reconnect_min_seconds, float(reconnect_max_seconds))

    async def messages(self) -> AsyncIterator[dict[str, Any]]:
        """Yield decoded event objects; reconnect with bounded exponential backoff."""
        delay = self.reconnect_min_seconds
        while True:
            try:
                async with websockets.connect(
                    ENDPOINTS[self.market_type],
                    ping_interval=None,
                    open_timeout=10,
                    close_timeout=5,
                    max_size=8 * 1024 * 1024,
                ) as socket:
                    for channel in self.channels:
                        request = {
                            "id": str(uuid.uuid4()),
                            "reqType": "sub",
                            "dataType": channel,
                        }
                        await socket.send(json.dumps(request, separators=(",", ":")))
                    delay = self.reconnect_min_seconds
                    async for frame in socket:
                        message = decode_frame(frame)
                        reply = heartbeat_reply(message, self.market_type)
                        if reply is not None:
                            await socket.send(reply)
                            continue
                        try:
                            payload = json.loads(message)
                        except (TypeError, ValueError):
                            logger.debug("Ignoring non-JSON BingX frame")
                            continue
                        if isinstance(payload, dict):
                            yield payload
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("BingX %s market stream disconnected: %s", self.market_type, type(exc).__name__)
                await asyncio.sleep(delay)
                delay = min(self.reconnect_max_seconds, delay * 2)
