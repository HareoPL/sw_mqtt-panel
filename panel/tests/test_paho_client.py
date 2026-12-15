"""Testy adaptera klienta paho-mqtt 2.x dla panelu."""

from __future__ import annotations

import logging

import paho.mqtt.client as paho_mqtt_client
import pytest

from panel.app.adapters.paho_client import (
    MQTT_KEEPALIVE_S,
    RECONNECT_MAX_DELAY_S,
    RECONNECT_MIN_DELAY_S,
    PahoBrokerAdapter,
    default_client_factory,
)
from panel.app.domain.panel import PanelService
from panel.tests.fakes import (
    FakePahoClient,
    RecordingEventSink,
    SubscribedCall,
    fixed_clock,
    load_real_contract,
)


def _wire_adapter_and_panel() -> tuple[PahoBrokerAdapter, FakePahoClient, RecordingEventSink]:
    fake = FakePahoClient()
    adapter = PahoBrokerAdapter(client_factory=lambda: fake)
    sink = RecordingEventSink()
    contract = load_real_contract("sim-01")
    panel = PanelService(contract=contract, broker=adapter, events=sink, clock=fixed_clock())
    adapter.set_handler(panel)
    return adapter, fake, sink


def test_start_configures_credentials_reconnect_and_keepalive_before_loop_start() -> None:
    adapter, fake, _ = _wire_adapter_and_panel()

    assert adapter.is_connected() is False
    adapter.start(host="broker.local", port=1883, username="panel", password="tajne")

    assert fake.call_order == [
        "username_pw_set",
        "reconnect_delay_set",
        "connect_async",
        "loop_start",
    ]
    assert fake.credentials == ("panel", "tajne")
    assert fake.reconnect_delay == (RECONNECT_MIN_DELAY_S, RECONNECT_MAX_DELAY_S)
    assert fake.reconnect_delay == (1, 30)
    assert fake.connect_args == ("broker.local", 1883, MQTT_KEEPALIVE_S)
    assert fake.connect_args[2] == 10
    assert fake.on_connect is not None
    assert fake.on_disconnect is not None
    assert fake.on_message is not None


def test_on_connect_subscribes_on_every_successful_connection() -> None:
    adapter, fake, sink = _wire_adapter_and_panel()
    adapter.start(host="localhost", port=1883, username="panel", password="tajne")

    fake.simulate_connect()
    assert adapter.is_connected() is True
    fake.simulate_disconnect()
    assert adapter.is_connected() is False
    fake.simulate_connect()
    assert adapter.is_connected() is True

    assert fake.subscribed == [
        SubscribedCall(topic="iot/#", qos=1),
        SubscribedCall(topic="iot/#", qos=1),
    ]
    assert [ev.data["broker_connected"] for ev in sink.events] == [True, False, True]


def test_on_connect_failure_logs_error_and_does_not_subscribe(
    caplog: pytest.LogCaptureFixture,
) -> None:
    adapter, fake, sink = _wire_adapter_and_panel()
    adapter.start(host="localhost", port=1883, username="panel", password="tajne")

    with caplog.at_level(logging.ERROR):
        fake.simulate_connect(is_failure=True, label="Not authorized")

    assert fake.subscribed == []
    assert sink.events == []
    assert adapter.is_connected() is False
    errors = [rec.getMessage() for rec in caplog.records if rec.levelno == logging.ERROR]
    assert len(errors) == 1
    assert "Not authorized" in errors[0]


def test_stop_disconnects_and_stops_network_loop() -> None:
    adapter, fake, _ = _wire_adapter_and_panel()
    adapter.start(host="localhost", port=1883, username="panel", password="tajne")
    fake.simulate_connect()

    adapter.stop()

    assert fake.call_order[-2:] == ["disconnect", "loop_stop"]
    assert fake.disconnected_called is True
    assert fake.loop_stopped is True
    assert adapter.is_connected() is False


def test_on_message_forwards_topic_payload_and_retain() -> None:
    adapter, fake, sink = _wire_adapter_and_panel()
    adapter.start(host="localhost", port=1883, username="panel", password="tajne")
    fake.simulate_connect()
    sink.events.clear()

    fake.simulate_message("iot/sim-01/led/state", b"ON", retain=True)

    assert [ev.event for ev in sink.events] == ["message", "state"]
    assert sink.events[0].data["retain"] is True
    assert sink.events[1].data["led_state"] == "ON"


def test_default_client_factory_creates_real_paho_version2_client_without_client_id() -> None:
    client = default_client_factory()

    assert isinstance(client, paho_mqtt_client.Client)
    assert client.callback_api_version == paho_mqtt_client.CallbackAPIVersion.VERSION2
    assert client._client_id == b""
