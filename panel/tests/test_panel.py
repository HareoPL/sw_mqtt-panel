"""Testy warstwy domenowej panelu: walidacja, stan urządzenia i dziennik wiadomości."""

from __future__ import annotations

import logging

import pytest

from panel.app.domain.panel import (
    BrokerDisconnectedError,
    PanelService,
    ValidationError,
)
from panel.tests.fakes import (
    FakeBrokerPort,
    PublishedCall,
    RecordingEventSink,
    SubscribedCall,
    fixed_clock,
    load_real_contract,
)


def _make_service(
    *,
    connected: bool = True,
) -> tuple[PanelService, FakeBrokerPort, RecordingEventSink]:
    contract = load_real_contract("sim-01")
    broker = FakeBrokerPort(connected=connected)
    sink = RecordingEventSink()
    service = PanelService(contract=contract, broker=broker, events=sink, clock=fixed_clock())
    return service, broker, sink


def test_initial_snapshot_has_unknown_device_state() -> None:
    service, _, _ = _make_service(connected=False)

    assert service.snapshot() == {
        "device_id": "sim-01",
        "broker_connected": False,
        "status": None,
        "led_state": None,
    }


@pytest.mark.parametrize("state", ["ON", "OFF"])
def test_send_led_publishes_contract_values_without_local_state_mutation(state: str) -> None:
    service, broker, sink = _make_service(connected=True)

    service.send_led(state)

    assert broker.published == [
        PublishedCall(topic="iot/sim-01/led/set", payload=state, qos=1, retain=False)
    ]
    assert service.snapshot()["led_state"] is None
    assert sink.events == []


@pytest.mark.parametrize("bad_state", ["on", "", "ON ", "1", "off", "TRUE"])
def test_send_led_rejects_invalid_values(bad_state: str) -> None:
    service, broker, _ = _make_service(connected=True)

    with pytest.raises(ValidationError):
        service.send_led(bad_state)

    assert broker.published == []


def test_send_led_when_disconnected_raises_without_publishing() -> None:
    service, broker, _ = _make_service(connected=False)

    with pytest.raises(BrokerDisconnectedError):
        service.send_led("ON")

    assert broker.published == []


def test_publish_free_accepts_exact_boundaries_and_empty_payload() -> None:
    service, broker, _ = _make_service(connected=True)
    max_topic = "iot/" + "a" * (128 - 4)

    service.publish_free(max_topic, "")
    service.publish_free("iot/test/ascii", "x" * 1024)
    service.publish_free("iot/test/utf8", "ż" * 512)
    service.publish_free("iot/test/ctrl-in-payload", "linia1\n\x01\x7f\x85\ufffe")

    assert len(broker.published) == 4
    assert broker.published[0] == PublishedCall(topic=max_topic, payload="", qos=0, retain=False)
    assert broker.published[1].payload == "x" * 1024
    assert broker.published[2].payload == "ż" * 512


@pytest.mark.parametrize(
    "bad_topic",
    [
        "iot/",
        "iot",
        "other/topic",
        "iot/" + "a" * 125,
        "iot/sim-01/+/state",
        "iot/#",
        "iot/sim-01\x00/led",
        "iot/surrogate/\ud800",
        "iot/ctrl/line\nbreak",
        "iot/ctrl/\x01soh",
        "iot/ctrl/\x7fdel",
        "iot/ctrl/\x85nel",
        "iot/nonchar/\ufdd0",
        "iot/nonchar/\ufdef",
        "iot/nonchar/\ufffe",
        "iot/nonchar/\U0001ffff",
    ],
)
def test_publish_free_rejects_invalid_topics(bad_topic: str) -> None:
    service, broker, _ = _make_service(connected=True)

    with pytest.raises(ValidationError):
        service.publish_free(bad_topic, "ok")

    assert broker.published == []


@pytest.mark.parametrize(
    "bad_payload",
    [
        "x" * 1025,
        "ż" * 513,
        "bad-\ud800-surrogate",
    ],
)
def test_publish_free_rejects_invalid_payloads(bad_payload: str) -> None:
    service, broker, _ = _make_service(connected=True)

    with pytest.raises(ValidationError):
        service.publish_free("iot/sim-01/test", bad_payload)

    assert broker.published == []


def test_publish_free_when_disconnected_raises_without_publishing() -> None:
    service, broker, _ = _make_service(connected=False)

    with pytest.raises(BrokerDisconnectedError):
        service.publish_free("iot/sim-01/test", "hello")

    assert broker.published == []


def test_on_connect_subscribes_and_emits_state_snapshot() -> None:
    service, broker, sink = _make_service(connected=True)

    service.on_connect()

    assert broker.subscribed == [SubscribedCall(topic="iot/#", qos=1)]
    assert len(sink.events) == 1
    assert sink.events[0].event == "state"
    assert sink.events[0].data == {
        "device_id": "sim-01",
        "broker_connected": True,
        "status": None,
        "led_state": None,
    }


def test_on_message_emits_message_then_state_and_repeats_unchanged_led_state() -> None:
    service, _, sink = _make_service(connected=True)
    service.on_connect()
    sink.events.clear()

    service.on_message("iot/sim-01/status", b"online", retain=True)
    service.on_message("iot/sim-01/led/state", b"ON", retain=True)
    service.on_message("iot/sim-01/led/state", b"ON", retain=False)

    assert [ev.event for ev in sink.events] == [
        "message",
        "state",
        "message",
        "state",
        "message",
        "state",
    ]
    assert sink.events[0].data == {
        "topic": "iot/sim-01/status",
        "payload": "online",
        "truncated": False,
        "retain": True,
        "received_at": "2026-12-15T12:00:00Z",
    }
    assert sink.events[1].data["status"] == "online"
    assert sink.events[3].data["led_state"] == "ON"
    assert sink.events[5].data["led_state"] == "ON"


def test_on_message_rejects_out_of_contract_state_payload_with_warning_but_keeps_journal(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service, _, sink = _make_service(connected=True)
    service.on_connect()
    service.on_message("iot/sim-01/led/state", b"OFF", retain=True)
    sink.events.clear()

    bad_payload = b"INVALID_" + b"X" * 100
    with caplog.at_level(logging.WARNING):
        service.on_message("iot/sim-01/led/state", bad_payload, retain=False)
        service.on_message("iot/sim-01/status", b"\xff\xfe", retain=False)

    assert [ev.event for ev in sink.events] == ["message", "message"]
    assert sink.events[1].data["payload"] == "\ufffd\ufffd"
    assert service.snapshot()["led_state"] == "OFF"
    assert service.snapshot()["status"] is None
    warnings = [rec.getMessage() for rec in caplog.records if rec.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert "64 B" in warnings[0]
    assert "X" * 80 not in warnings[0]


def test_on_message_truncates_large_journal_payload_at_max_bytes() -> None:
    service, _, sink = _make_service(connected=True)
    raw = b"A" * 1200

    service.on_message("iot/other/telemetry", raw, retain=False)

    assert len(sink.events) == 1
    assert sink.events[0].event == "message"
    assert sink.events[0].data["truncated"] is True
    assert len(str(sink.events[0].data["payload"]).encode("utf-8")) == 1024


def test_on_message_for_other_device_does_not_update_tracked_state() -> None:
    service, _, sink = _make_service(connected=True)
    service.on_connect()
    sink.events.clear()

    service.on_message("iot/sim-02/status", b"online", retain=True)
    service.on_message("iot/sim-02/led/state", b"ON", retain=True)

    assert [ev.event for ev in sink.events] == ["message", "message"]
    assert service.snapshot()["status"] is None
    assert service.snapshot()["led_state"] is None


def test_on_disconnect_clears_status_and_led_state_and_emits_state() -> None:
    service, _, sink = _make_service(connected=True)
    service.on_connect()
    service.on_message("iot/sim-01/status", b"online", retain=True)
    service.on_message("iot/sim-01/led/state", b"ON", retain=True)
    sink.events.clear()

    service.on_disconnect()

    assert len(sink.events) == 1
    assert sink.events[0].event == "state"
    assert sink.events[0].data == {
        "device_id": "sim-01",
        "broker_connected": False,
        "status": None,
        "led_state": None,
    }
    assert service.snapshot() == sink.events[0].data
