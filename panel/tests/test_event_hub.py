"""Testy rozgłaszania zdarzeń EventHub między wątkiem MQTT a pętlą asyncio."""

from __future__ import annotations

import asyncio
import threading

from panel.app.adapters.event_hub import DEFAULT_QUEUE_SIZE, EventHub
from panel.app.ports.broker import PanelEvent
from panel.tests.fakes import FakeEventLoop


def test_default_queue_size_is_256() -> None:
    assert DEFAULT_QUEUE_SIZE == 256


def test_emit_uses_call_soon_threadsafe_on_bound_loop() -> None:
    fake_loop = FakeEventLoop()
    hub = EventHub(loop=fake_loop)
    event = PanelEvent(event="state", data={"broker_connected": True})

    hub.emit(event)

    assert len(fake_loop.scheduled) == 1
    callback, args = fake_loop.scheduled[0]
    assert callable(callback)
    assert args == (event,)


def test_emit_from_other_thread_delivers_events_in_order_to_two_streams() -> None:
    async def scenario() -> tuple[list[PanelEvent], list[PanelEvent]]:
        hub = EventHub()
        q1 = hub.register()
        q2 = hub.register()
        expected = [
            PanelEvent(event="message", data={"seq": 1}),
            PanelEvent(event="state", data={"seq": 2}),
            PanelEvent(event="message", data={"seq": 3}),
        ]

        def producer() -> None:
            for item in expected:
                hub.emit(item)

        worker = threading.Thread(target=producer)
        worker.start()
        worker.join(timeout=2.0)
        assert not worker.is_alive()

        received_1 = [await asyncio.wait_for(q1.get(), timeout=2.0) for _ in expected]
        received_2 = [await asyncio.wait_for(q2.get(), timeout=2.0) for _ in expected]
        hub.unregister(q1)
        hub.unregister(q2)
        assert hub.subscriber_count == 0
        return [ev for ev in received_1 if ev is not None], [
            ev for ev in received_2 if ev is not None
        ]

    stream_1, stream_2 = asyncio.run(scenario())

    assert [ev.data["seq"] for ev in stream_1] == [1, 2, 3]
    assert [ev.data["seq"] for ev in stream_2] == [1, 2, 3]


def test_overflow_terminates_slow_stream_without_blocking_fast_stream() -> None:
    async def scenario() -> tuple[PanelEvent | None, list[int], int]:
        hub = EventHub(max_queue_size=2)
        slow_q = hub.register()
        fast_q = hub.register()
        fast_received: list[int] = []

        for seq in (1, 2, 3):
            hub.emit(PanelEvent(event="message", data={"seq": seq}))
            item = await asyncio.wait_for(fast_q.get(), timeout=2.0)
            assert item is not None
            fast_received.append(int(item.data["seq"]))

        slow_item = await asyncio.wait_for(slow_q.get(), timeout=2.0)
        count = hub.subscriber_count
        hub.unregister(fast_q)
        return slow_item, fast_received, count

    slow_item, fast_received, remaining = asyncio.run(scenario())

    assert slow_item is None
    assert fast_received == [1, 2, 3]
    assert remaining == 1


def test_close_terminates_active_and_future_streams() -> None:
    async def scenario() -> tuple[PanelEvent | None, PanelEvent | None, int]:
        hub = EventHub()
        active_q = hub.register()
        waiter = asyncio.create_task(active_q.get())

        closer = threading.Thread(target=hub.close)
        closer.start()
        closer.join(timeout=2.0)

        active_result = await asyncio.wait_for(waiter, timeout=2.0)
        later_q = hub.register()
        later_result = await asyncio.wait_for(later_q.get(), timeout=2.0)
        return active_result, later_result, hub.subscriber_count

    active_result, later_result, remaining = asyncio.run(scenario())

    assert active_result is None
    assert later_result is None
    assert remaining == 0
