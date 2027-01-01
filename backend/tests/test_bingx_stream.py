import gzip
import json

import pytest

from hunter.bingx_stream import BingXMarketStream, decode_frame, heartbeat_reply


def test_decode_bingx_plain_and_gzip_frames():
    payload = '{"dataType":"BTC-USDT@ticker","data":{"c":"65000"}}'
    assert decode_frame(payload) == payload
    assert decode_frame(gzip.compress(payload.encode())) == payload


def test_spot_heartbeat_preserves_ping_id_and_time():
    reply = heartbeat_reply('{"ping":12345,"time":67890}', "spot")
    assert json.loads(reply) == {"pong": 12345, "time": 67890}


def test_swap_heartbeat_uses_plain_pong():
    assert heartbeat_reply("Ping", "swap") == "Pong"


def test_invalid_stream_market_type_is_rejected():
    with pytest.raises(ValueError):
        BingXMarketStream("coinm", ["BTC-USD@trade"])


def test_empty_or_oversized_subscriptions_are_rejected():
    with pytest.raises(ValueError):
        BingXMarketStream("spot", [])
    with pytest.raises(ValueError):
        BingXMarketStream("spot", [f"BTC{i}-USDT@ticker" for i in range(201)])
