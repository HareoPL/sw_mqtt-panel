"""Testy domeny symulatora urządzenia LED (sim_device/domain/device.py)."""

from __future__ import annotations

import logging

import pytest

from sim_device.adapters.contract_file import load_device_topics
from sim_device.domain.device import (
    INITIAL_LED_STATE,
    MAX_REJECTED_PAYLOAD_LOG_BYTES,
    LedDevice,
)
from sim_device.ports.mqtt import DeviceTopics, TopicSpec
from sim_device.tests.fakes import (
    CONTRACT_PATH,
    FakeMqttPort,
    PublishedMessage,
    SubscribedTopic,
)


@pytest.fixture
def sim_topics() -> DeviceTopics:
    return load_device_topics(CONTRACT_PATH, "sim-01")


def test_on_connect_subscribes_and_announces_status_and_initial_state(
    sim_topics: DeviceTopics,
) -> None:
    mqtt = FakeMqttPort()
    device = LedDevice(sim_topics, mqtt)

    device.on_connect()

    assert device.led_state == INITIAL_LED_STATE == "OFF"
    assert mqtt.events == [
        ("subscribe", SubscribedTopic(topic="iot/sim-01/led/set", qos=1)),
        (
            "publish",
            PublishedMessage(topic="iot/sim-01/status", payload="online", qos=1, retain=True),
        ),
        (
            "publish",
            PublishedMessage(topic="iot/sim-01/led/state", payload="OFF", qos=1, retain=True),
        ),
    ]


def test_on_message_applies_on_and_off_commands_and_logs_transitions(
    sim_topics: DeviceTopics,
    caplog: pytest.LogCaptureFixture,
) -> None:
    mqtt = FakeMqttPort()
    device = LedDevice(sim_topics, mqtt)

    with caplog.at_level(logging.INFO):
        device.on_message("iot/sim-01/led/set", b"ON")
        device.on_message("iot/sim-01/led/set", b"ON")
        device.on_message("iot/sim-01/led/set", b"OFF")

    assert device.led_state == "OFF"
    assert mqtt.published == [
        PublishedMessage(topic="iot/sim-01/led/state", payload="ON", qos=1, retain=True),
        PublishedMessage(topic="iot/sim-01/led/state", payload="ON", qos=1, retain=True),
        PublishedMessage(topic="iot/sim-01/led/state", payload="OFF", qos=1, retain=True),
    ]
    assert "OFF -> ON" in caplog.text
    assert "ON -> ON" in caplog.text
    assert "ON -> OFF" in caplog.text


@pytest.mark.parametrize(
    "bad_payload",
    [
        b"on",
        b"",
        b"1",
        b"ON ",
        b"\xff",
        b'{"led":"ON"}',
        b"X" * 100,
    ],
)
def test_on_message_rejects_payload_outside_contract_without_state_change(
    sim_topics: DeviceTopics,
    bad_payload: bytes,
    caplog: pytest.LogCaptureFixture,
) -> None:
    mqtt = FakeMqttPort()
    device = LedDevice(sim_topics, mqtt)

    with caplog.at_level(logging.WARNING):
        device.on_message("iot/sim-01/led/set", bad_payload)

    assert device.led_state == "OFF"
    assert mqtt.published == []
    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "iot/sim-01/led/set" in warnings[0].getMessage()
    if len(bad_payload) > MAX_REJECTED_PAYLOAD_LOG_BYTES:
        assert "X" * (MAX_REJECTED_PAYLOAD_LOG_BYTES + 1) not in warnings[0].getMessage()


def test_on_message_ignores_other_topic_without_publish(sim_topics: DeviceTopics) -> None:
    mqtt = FakeMqttPort()
    device = LedDevice(sim_topics, mqtt)

    device.on_message("iot/sim-01/other/topic", b"ON")

    assert device.led_state == "OFF"
    assert mqtt.published == []


def test_reconnect_announces_current_led_state(sim_topics: DeviceTopics) -> None:
    mqtt = FakeMqttPort()
    device = LedDevice(sim_topics, mqtt)

    device.on_connect()
    device.on_message("iot/sim-01/led/set", b"ON")
    mqtt.events.clear()

    device.on_connect()

    assert mqtt.events == [
        ("subscribe", SubscribedTopic(topic="iot/sim-01/led/set", qos=1)),
        (
            "publish",
            PublishedMessage(topic="iot/sim-01/status", payload="online", qos=1, retain=True),
        ),
        (
            "publish",
            PublishedMessage(topic="iot/sim-01/led/state", payload="ON", qos=1, retain=True),
        ),
    ]


def test_on_shutdown_publishes_last_will_with_contract_flags(sim_topics: DeviceTopics) -> None:
    mqtt = FakeMqttPort()
    device = LedDevice(sim_topics, mqtt)

    device.on_shutdown()

    assert mqtt.published == [
        PublishedMessage(topic="iot/sim-01/status", payload="offline", qos=1, retain=True),
    ]


def test_constructor_rejects_initial_state_outside_contract(sim_topics: DeviceTopics) -> None:
    mqtt = FakeMqttPort()

    with pytest.raises(ValueError):
        LedDevice(sim_topics, mqtt, initial_state="BLINK")


@pytest.mark.parametrize(
    "status_values",
    [
        ("offline",),
        ("online", "idle", "offline"),
    ],
)
def test_constructor_rejects_status_without_single_presence_value(
    sim_topics: DeviceTopics,
    status_values: tuple[str, ...],
) -> None:
    mqtt = FakeMqttPort()
    broken_topics = DeviceTopics(
        led_set=sim_topics.led_set,
        led_state=sim_topics.led_state,
        status=TopicSpec(
            topic=sim_topics.status.topic,
            values=status_values,
            qos=sim_topics.status.qos,
            retain=sim_topics.status.retain,
        ),
        last_will="offline",
    )

    with pytest.raises(ValueError):
        LedDevice(broken_topics, mqtt)
