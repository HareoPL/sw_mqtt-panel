"""Testy wejścia uruchomieniowego i konfiguracji (sim_device/api/main.py)."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import pytest

from sim_device.api.main import (
    DEFAULT_DEVICE_ID,
    DEFAULT_MQTT_HOST,
    DEFAULT_MQTT_PORT,
    DEFAULT_TOPICS_CONTRACT,
    EXIT_CONFIG_ERROR,
    EXIT_OK,
    load_config,
    run,
)
from sim_device.tests.fakes import CONTRACT_PATH, FakePahoClient, PublishedMessage

TEST_PASSWORD = "test-pw"


def test_load_config_uses_defaults_when_optional_vars_omitted() -> None:
    config = load_config({"MQTT_PASSWORD": TEST_PASSWORD})

    assert config.device_id == DEFAULT_DEVICE_ID == "sim-01"
    assert config.mqtt_host == DEFAULT_MQTT_HOST == "localhost"
    assert config.mqtt_port == DEFAULT_MQTT_PORT == 1883
    assert config.mqtt_password == TEST_PASSWORD
    assert config.topics_contract == Path(DEFAULT_TOPICS_CONTRACT)


@pytest.mark.parametrize(
    "bad_env",
    [
        {"TOPICS_CONTRACT": str(CONTRACT_PATH)},
        {"MQTT_PASSWORD": "", "TOPICS_CONTRACT": str(CONTRACT_PATH)},
        {
            "MQTT_PASSWORD": TEST_PASSWORD,
            "DEVICE_ID": "Sim/01",
            "TOPICS_CONTRACT": str(CONTRACT_PATH),
        },
        {
            "MQTT_PASSWORD": TEST_PASSWORD,
            "MQTT_PORT": "not-a-port",
            "TOPICS_CONTRACT": str(CONTRACT_PATH),
        },
        {
            "MQTT_PASSWORD": TEST_PASSWORD,
            "TOPICS_CONTRACT": "/nonexistent/topics.json",
        },
    ],
)
def test_run_returns_exit_code_2_without_creating_client_on_bad_config(
    bad_env: dict[str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    factory_called = False

    def factory(client_id: str) -> FakePahoClient:
        nonlocal factory_called
        factory_called = True
        return FakePahoClient(client_id)

    stop_event = threading.Event()
    stop_event.set()
    with caplog.at_level(logging.ERROR):
        exit_code = run(env=bad_env, client_factory=factory, stop_event=stop_event)

    assert exit_code == EXIT_CONFIG_ERROR == 2
    assert factory_called is False
    assert any(record.levelno == logging.ERROR for record in caplog.records)
    assert TEST_PASSWORD not in caplog.text


def test_run_full_lifecycle_uses_device_id_as_account_and_publishes_last_will_on_stop(
    caplog: pytest.LogCaptureFixture,
) -> None:
    created: list[FakePahoClient] = []

    def factory(client_id: str) -> FakePahoClient:
        client = FakePahoClient(client_id, auto_connect_on_loop_start=True)
        created.append(client)
        return client

    stop_event = threading.Event()
    stop_event.set()
    env = {
        "DEVICE_ID": "sim-01",
        "MQTT_HOST": "mqtt.local",
        "MQTT_PORT": "1883",
        "MQTT_PASSWORD": TEST_PASSWORD,
        "TOPICS_CONTRACT": str(CONTRACT_PATH),
    }

    with caplog.at_level(logging.INFO):
        exit_code = run(env=env, client_factory=factory, stop_event=stop_event)

    assert exit_code == EXIT_OK == 0
    assert len(created) == 1
    client = created[0]
    assert client.client_id == "sim-01"
    assert client.credentials == ("sim-01", TEST_PASSWORD)
    assert client.published[-1] == PublishedMessage(
        topic="iot/sim-01/status",
        payload="offline",
        qos=1,
        retain=True,
    )
    assert client.calls[-3:] == ["wait_for_publish", "disconnect", "loop_stop"]
    assert TEST_PASSWORD not in caplog.text
