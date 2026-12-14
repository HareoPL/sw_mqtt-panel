"""Testy adaptera klienta MQTT 2.x (sim_device/adapters/paho_client.py)."""

from __future__ import annotations

import logging

import pytest

from sim_device.adapters.contract_file import load_device_topics
from sim_device.adapters.paho_client import (
    PUBLISH_WAIT_TIMEOUT_S,
    RECONNECT_MAX_DELAY_S,
    RECONNECT_MIN_DELAY_S,
    PahoMqttAdapter,
)
from sim_device.domain.device import LedDevice
from sim_device.ports.mqtt import DeviceTopics
from sim_device.tests.fakes import (
    CONTRACT_PATH,
    FakeDeviceHandler,
    FakePahoClient,
    WillSpec,
)

TEST_PASSWORD = "test-pw"


@pytest.fixture
def sim_topics() -> DeviceTopics:
    return load_device_topics(CONTRACT_PATH, "sim-01")


def test_start_sets_credentials_and_will_before_connect_async(sim_topics: DeviceTopics) -> None:
    created: list[FakePahoClient] = []

    def factory(client_id: str) -> FakePahoClient:
        client = FakePahoClient(client_id)
        created.append(client)
        return client

    adapter = PahoMqttAdapter("sim-01", sim_topics, client_factory=factory)
    adapter.start("broker.local", 1883, "sim-01", TEST_PASSWORD)

    assert len(created) == 1
    client = created[0]
    assert client.client_id == "sim-01"
    assert client.credentials == ("sim-01", TEST_PASSWORD)
    assert client.will == WillSpec(
        topic="iot/sim-01/status",
        payload="offline",
        qos=1,
        retain=True,
    )
    assert client.reconnect_delay == (RECONNECT_MIN_DELAY_S, RECONNECT_MAX_DELAY_S)
    assert client.connect_args is not None
    assert client.connect_args[:2] == ("broker.local", 1883)
    assert client.calls.index("will_set") < client.calls.index("connect_async")
    assert client.calls.index("connect_async") < client.calls.index("loop_start")


def test_on_connect_success_twice_announces_twice(sim_topics: DeviceTopics) -> None:
    client = FakePahoClient("sim-01")
    adapter = PahoMqttAdapter("sim-01", sim_topics, client_factory=lambda _cid: client)
    device = LedDevice(sim_topics, adapter)
    adapter.set_handler(device)
    adapter.start("localhost", 1883, "sim-01", TEST_PASSWORD)

    client.simulate_connect()
    client.simulate_connect()

    assert len(client.subscriptions) == 2
    assert len(client.published) == 4
    assert [msg.topic for msg in client.published] == [
        "iot/sim-01/status",
        "iot/sim-01/led/state",
        "iot/sim-01/status",
        "iot/sim-01/led/state",
    ]


def test_on_connect_failure_logs_error_and_does_not_announce(
    sim_topics: DeviceTopics,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakePahoClient("sim-01")
    handler = FakeDeviceHandler()
    adapter = PahoMqttAdapter(
        "sim-01",
        sim_topics,
        handler=handler,
        client_factory=lambda _cid: client,
    )
    adapter.start("localhost", 1883, "sim-01", TEST_PASSWORD)

    with caplog.at_level(logging.ERROR):
        client.simulate_connect(is_failure=True, label="Not authorized")

    assert handler.connect_count == 0
    assert client.subscriptions == []
    assert client.published == []
    assert any(
        record.levelno == logging.ERROR and "Not authorized" in record.getMessage()
        for record in caplog.records
    )


def test_on_disconnect_logs_warning_and_on_message_forwards_bytes(
    sim_topics: DeviceTopics,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakePahoClient("sim-01")
    handler = FakeDeviceHandler()
    adapter = PahoMqttAdapter(
        "sim-01",
        sim_topics,
        handler=handler,
        client_factory=lambda _cid: client,
    )
    adapter.start("localhost", 1883, "sim-01", TEST_PASSWORD)

    with caplog.at_level(logging.WARNING):
        client.simulate_disconnect(label="Server shutting down")
    client.simulate_message("iot/sim-01/led/set", b"ON")

    assert handler.messages == [("iot/sim-01/led/set", b"ON")]
    assert any(
        record.levelno == logging.WARNING and "Server shutting down" in record.getMessage()
        for record in caplog.records
    )


def test_stop_waits_for_last_publish_then_disconnects_and_stops_loop(
    sim_topics: DeviceTopics,
) -> None:
    client = FakePahoClient("sim-01")
    adapter = PahoMqttAdapter("sim-01", sim_topics, client_factory=lambda _cid: client)
    adapter.start("localhost", 1883, "sim-01", TEST_PASSWORD)
    adapter.publish("iot/sim-01/status", "offline", qos=1, retain=True)
    client.calls.clear()

    adapter.stop()

    assert client.calls == ["wait_for_publish", "disconnect", "loop_stop"]
    assert client.wait_timeouts == [PUBLISH_WAIT_TIMEOUT_S]
