"""Testy konfiguracji, składania cyklu życia i zamknięcia serwera w panel/app/api/main.py."""

from __future__ import annotations

import asyncio
import logging
import signal
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from panel.app.api.main import (
    EXIT_CONFIG_ERROR,
    EXIT_OK,
    GRACEFUL_SHUTDOWN_TIMEOUT_S,
    PanelServer,
    build_runtime,
    build_server,
    load_config,
    run,
)
from panel.tests.fakes import CONTRACT_PATH, FakePahoClient, PublishedCall, fixed_clock


def test_load_config_applies_expected_defaults() -> None:
    config = load_config({"MQTT_PASSWORD": "tajne"})

    assert config.device_id == "sim-01"
    assert config.mqtt_host == "localhost"
    assert config.mqtt_port == 1883
    assert config.mqtt_username == "panel"
    assert config.mqtt_password == "tajne"
    assert config.topics_contract == Path("contracts/topics.json")
    assert config.panel_host == "127.0.0.1"
    assert config.panel_port == 8000
    assert "tajne" not in repr(config)


@pytest.mark.parametrize(
    "empty_var",
    [
        "DEVICE_ID",
        "MQTT_HOST",
        "MQTT_PORT",
        "MQTT_USERNAME",
        "MQTT_PASSWORD",
        "TOPICS_CONTRACT",
        "PANEL_HOST",
        "PANEL_PORT",
    ],
)
def test_load_config_rejects_empty_env_vars_instead_of_falling_back(empty_var: str) -> None:
    env = {"MQTT_PASSWORD": "tajne", empty_var: ""}

    with pytest.raises(ValueError, match=empty_var):
        load_config(env)


@pytest.mark.parametrize(
    ("var_name", "bad_port"),
    [
        ("MQTT_PORT", "0"),
        ("MQTT_PORT", "65536"),
        ("MQTT_PORT", "abc"),
        ("PANEL_PORT", "0"),
        ("PANEL_PORT", "70000"),
        ("PANEL_PORT", "xyz"),
    ],
)
def test_load_config_rejects_invalid_ports(var_name: str, bad_port: str) -> None:
    with pytest.raises(ValueError, match=var_name):
        load_config({"MQTT_PASSWORD": "tajne", var_name: bad_port})


@pytest.mark.parametrize(
    "bad_env",
    [
        {},
        {"MQTT_PASSWORD": "tajne", "MQTT_HOST": ""},
        {"MQTT_PASSWORD": "tajne", "DEVICE_ID": "BAD_ID"},
        {"MQTT_PASSWORD": "tajne", "TOPICS_CONTRACT": "/nieistniejacy/plik/topics.json"},
    ],
)
def test_run_returns_exit_code_2_and_logs_error_without_password(
    bad_env: dict[str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    server_started = False

    def fail_if_started(_server: PanelServer) -> None:
        nonlocal server_started
        server_started = True

    with caplog.at_level(logging.ERROR):
        code = run(bad_env, server_runner=fail_if_started)

    assert code == EXIT_CONFIG_ERROR
    assert server_started is False
    error_messages = [rec.getMessage() for rec in caplog.records if rec.levelno == logging.ERROR]
    assert len(error_messages) == 1
    assert "tajne" not in error_messages[0]


def test_build_runtime_full_composition_with_fake_mqtt_client() -> None:
    fake = FakePahoClient()
    config = load_config(
        {
            "MQTT_PASSWORD": "tajne",
            "TOPICS_CONTRACT": str(CONTRACT_PATH),
        }
    )
    runtime = build_runtime(config, client_factory=lambda: fake, clock=fixed_clock())

    with TestClient(runtime.app) as client:
        assert fake.loop_started is True
        assert fake.credentials == ("panel", "tajne")
        assert fake.connect_args == ("localhost", 1883, 10)

        before_connect = client.post("/api/led", json={"state": "ON"})
        assert before_connect.status_code == 503

        fake.simulate_connect()
        assert len(fake.subscribed) == 1
        assert fake.subscribed[0].topic == "iot/#"

        accepted = client.post("/api/led", json={"state": "ON"})
        assert accepted.status_code == 202
        assert fake.published == [
            PublishedCall(topic="iot/sim-01/led/set", payload="ON", qos=1, retain=False)
        ]

        fake.simulate_message("iot/sim-01/led/state", b"ON", retain=True)
        assert runtime.panel.snapshot()["led_state"] == "ON"

    assert runtime.event_hub.is_closed is True
    assert fake.disconnected_called is True
    assert fake.loop_stopped is True


def test_panel_server_handle_exit_closes_open_sse_stream_immediately() -> None:
    fake = FakePahoClient()
    config = load_config(
        {
            "MQTT_PASSWORD": "tajne",
            "TOPICS_CONTRACT": str(CONTRACT_PATH),
        }
    )
    runtime = build_runtime(config, client_factory=lambda: fake)
    server = build_server(config, runtime)

    assert server.config.timeout_graceful_shutdown == GRACEFUL_SHUTDOWN_TIMEOUT_S
    assert GRACEFUL_SHUTDOWN_TIMEOUT_S == 2

    async def scenario() -> object:
        queue = runtime.event_hub.register()
        waiter = asyncio.create_task(queue.get())
        server.handle_exit(signal.SIGTERM, None)
        return await asyncio.wait_for(waiter, timeout=1.0)

    end_marker = asyncio.run(scenario())

    assert end_marker is None
    assert runtime.event_hub.is_closed is True
    assert server.should_exit is True


def test_run_returns_exit_ok_when_server_runner_finishes() -> None:
    fake = FakePahoClient()
    captured: list[PanelServer] = []

    code = run(
        {"MQTT_PASSWORD": "tajne", "TOPICS_CONTRACT": str(CONTRACT_PATH)},
        client_factory=lambda: fake,
        server_runner=captured.append,
    )

    assert code == EXIT_OK
    assert len(captured) == 1
    assert captured[0].config.host == "127.0.0.1"
    assert captured[0].config.port == 8000
    assert captured[0].config.workers == 1
