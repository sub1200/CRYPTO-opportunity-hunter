"""Tests for shared BingX upstream stream fan-out."""
import asyncio

from hunter import stream_hub


def test_identical_subscribers_share_one_upstream_and_receive_updates(monkeypatch):
    class FakeStream:
        instances = 0

        def __init__(self, market_type, channels):
            type(self).instances += 1
            self.market_type = market_type
            self.channels = channels

        async def messages(self):
            yield {"dataType": self.channels[0], "data": {"lastPrice": "123"}}
            await asyncio.Event().wait()

    monkeypatch.setattr(stream_hub, "BingXMarketStream", FakeStream)

    async def scenario():
        hub = stream_hub.BingXStreamHub()
        key1, queue1 = await hub.subscribe("spot", ["BTC-USDT@ticker"])
        key2, queue2 = await hub.subscribe("spot", ["BTC-USDT@ticker"])

        assert key1 == key2
        assert hub.active_groups == 1
        assert hub.active_subscribers == 2

        event1 = await asyncio.wait_for(queue1.get(), timeout=1)
        event2 = await asyncio.wait_for(queue2.get(), timeout=1)
        assert event1 == event2
        assert event1["data"]["lastPrice"] == "123"
        assert FakeStream.instances == 1

        await hub.unsubscribe(key1, queue1)
        assert hub.active_groups == 1
        assert hub.active_subscribers == 1
        await hub.unsubscribe(key2, queue2)
        await asyncio.sleep(0)
        assert hub.active_groups == 0
        assert hub.active_subscribers == 0

    asyncio.run(scenario())


def test_slow_subscriber_queue_discards_oldest_update(monkeypatch):
    class FakeStream:
        def __init__(self, market_type, channels):
            pass

        async def messages(self):
            yield {"sequence": 1}
            yield {"sequence": 2}
            await asyncio.Event().wait()

    monkeypatch.setattr(stream_hub, "BingXMarketStream", FakeStream)

    async def scenario():
        hub = stream_hub.BingXStreamHub(queue_size=1)
        key, queue = await hub.subscribe("swap", ["BTC-USDT@ticker"])
        event = await asyncio.wait_for(queue.get(), timeout=1)
        assert event == {"sequence": 2}
        await hub.unsubscribe(key, queue)
        await asyncio.sleep(0)

    asyncio.run(scenario())


def test_upstream_end_notifies_subscribers(monkeypatch):
    class EndedStream:
        def __init__(self, market_type, channels):
            pass

        async def messages(self):
            yield {"sequence": 1}

    monkeypatch.setattr(stream_hub, "BingXMarketStream", EndedStream)

    async def scenario():
        hub = stream_hub.BingXStreamHub()
        key, queue = await hub.subscribe("spot", ["BTC-USDT@ticker"])
        first = await asyncio.wait_for(queue.get(), timeout=1)
        closed = await asyncio.wait_for(queue.get(), timeout=1)
        assert first == {"sequence": 1}
        assert closed is None
        await hub.unsubscribe(key, queue)
        await asyncio.sleep(0)
        assert hub.active_groups == 0

    asyncio.run(scenario())
