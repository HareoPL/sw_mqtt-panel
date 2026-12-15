"""Testy warstwy HTTP FastAPI: polecenia 202/422/503, SSE, OpenAPI, CORS i pliki statyczne."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from panel.app.adapters.event_hub import EventHub
from panel.app.api.http import create_app
from panel.app.domain.panel import PanelService
from panel.tests.fakes import FakeBrokerPort, PublishedCall, fixed_clock, load_real_contract


def _make_http_stack(
    *,
    connected: bool = True,
    static_dir: Path | None = None,
) -> tuple[TestClient, FakeBrokerPort, PanelService, EventHub]:
    contract = load_real_contract("sim-01")
    broker = FakeBrokerPort(connected=connected)
    event_hub = EventHub()
    panel = PanelService(contract=contract, broker=broker, events=event_hub, clock=fixed_clock())
    app = create_app(panel, event_hub, static_dir=static_dir)
    return TestClient(app), broker, panel, event_hub


def _parse_sse_events(lines: Iterator[str]) -> list[tuple[str | None, dict[str, object]]]:
    """Parsuje zdarzenia SSE (event + JSON data) ze strumienia linii."""
    events: list[tuple[str | None, dict[str, object]]] = []
    current_event: str | None = None
    data_lines: list[str] = []

    for line in lines:
        if line == "":
            if data_lines:
                events.append((current_event, json.loads("\n".join(data_lines))))
            current_event = None
            data_lines = []
        elif line.startswith("event:"):
            current_event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].strip())
    return events


def test_post_led_returns_202_and_publishes_to_broker() -> None:
    client, broker, _, _ = _make_http_stack(connected=True)

    response = client.post("/api/led", json={"state": "ON"})

    assert response.status_code == 202
    assert response.json() == {"accepted": True}
    assert broker.published == [
        PublishedCall(topic="iot/sim-01/led/set", payload="ON", qos=1, retain=False)
    ]


def test_post_publish_returns_202_and_publishes_to_broker() -> None:
    client, broker, _, _ = _make_http_stack(connected=True)

    response = client.post("/api/publish", json={"topic": "iot/sim-01/note", "payload": "hej"})

    assert response.status_code == 202
    assert response.json() == {"accepted": True}
    assert broker.published == [
        PublishedCall(topic="iot/sim-01/note", payload="hej", qos=0, retain=False)
    ]


@pytest.mark.parametrize(
    ("path", "content", "headers"),
    [
        ("/api/led", b'{"state": "on"}', {"Content-Type": "application/json"}),
        ("/api/led", b'{"state": "ON", "extra": 1}', {"Content-Type": "application/json"}),
        ("/api/led", b'{"state": 1}', {"Content-Type": "application/json"}),
        ("/api/led", b"{not-json", {"Content-Type": "application/json"}),
        ("/api/led", b'{"state": "ON"}', {"Content-Type": "text/plain"}),
        ("/api/led", b'{"state": "ON"}', {}),
        (
            "/api/publish",
            b'{"topic": "iot/#", "payload": "x"}',
            {"Content-Type": "application/json"},
        ),
        (
            "/api/publish",
            b'{"topic": "iot/a", "payload": "x", "retain": true}',
            {"Content-Type": "application/json"},
        ),
        (
            "/api/publish",
            b'{"topic": "iot/a", "payload": 123}',
            {"Content-Type": "application/json"},
        ),
        (
            "/api/publish",
            b'{"topic": "iot/a", "payload": "\\ud800"}',
            {"Content-Type": "application/json"},
        ),
        ("/api/publish", b'{"topic": "iot/a", "payload": "x"}', {"Content-Type": "text/plain"}),
        ("/api/publish", b'{"topic": "iot/a", "payload": "x"}', {}),
    ],
)
def test_invalid_requests_return_422_with_string_detail_and_never_publish(
    path: str,
    content: bytes,
    headers: dict[str, str],
) -> None:
    client, broker, _, _ = _make_http_stack(connected=True)

    response = client.post(path, content=content, headers=headers)

    assert response.status_code == 422
    body = response.json()
    assert isinstance(body.get("detail"), str)
    assert body["detail"]
    assert broker.published == []


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        ("/api/led", {"state": "ON"}),
        ("/api/publish", {"topic": "iot/sim-01/ping", "payload": "1"}),
    ],
)
def test_disconnected_broker_returns_503_with_string_detail_and_never_publishes(
    path: str,
    payload: dict[str, str],
) -> None:
    client, broker, _, _ = _make_http_stack(connected=False)

    response = client.post(path, json=payload)

    assert response.status_code == 503
    body = response.json()
    assert isinstance(body.get("detail"), str)
    assert body["detail"]
    assert broker.published == []


def _collect_sse_lines(
    client: TestClient,
    snapshot_received: threading.Event,
    live_received: threading.Event,
) -> list[str]:
    """Otwiera /api/events, sprawdza nagłówki SSE i sygnalizuje odebranie 1. oraz 3. zdarzenia."""
    captured_lines: list[str] = []
    completed_events = 0
    with client.stream("GET", "/api/events") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert "no-cache" in response.headers.get("cache-control", "")
        assert response.headers.get("x-accel-buffering") == "no"
        for line in response.iter_lines():
            captured_lines.append(line)
            if line != "":
                continue
            completed_events += 1
            if completed_events == 1:
                snapshot_received.set()
            elif completed_events == 3:
                live_received.set()
    return captured_lines


def test_sse_events_sends_initial_snapshot_first_then_live_events() -> None:
    client, _, panel, event_hub = _make_http_stack(connected=True)
    panel.on_connect()
    snapshot_received = threading.Event()
    live_received = threading.Event()
    snapshot_timed_out = False

    def trigger_live_events() -> None:
        nonlocal snapshot_timed_out
        try:
            if not snapshot_received.wait(timeout=1.0):
                snapshot_timed_out = True
                return
            panel.on_message("iot/sim-01/led/state", b"ON", retain=True)
            live_received.wait(timeout=1.0)
        finally:
            event_hub.close()

    worker = threading.Thread(target=trigger_live_events)
    worker.start()
    captured_lines = _collect_sse_lines(client, snapshot_received, live_received)
    worker.join(timeout=2.0)

    assert not worker.is_alive()
    assert snapshot_timed_out is False

    parsed = _parse_sse_events(iter(captured_lines))
    assert [name for name, _ in parsed] == ["state", "message", "state"]
    assert parsed[0][1] == {
        "device_id": "sim-01",
        "broker_connected": True,
        "status": None,
        "led_state": None,
    }
    assert parsed[1][1]["topic"] == "iot/sim-01/led/state"
    assert parsed[1][1]["payload"] == "ON"
    assert parsed[2][1]["led_state"] == "ON"
    assert event_hub.subscriber_count == 0


def test_sse_client_disconnecting_during_snapshot_unregisters_queue() -> None:
    contract = load_real_contract("sim-01")
    broker = FakeBrokerPort(connected=True)
    event_hub = EventHub()
    panel = PanelService(contract=contract, broker=broker, events=event_hub, clock=fixed_clock())
    app = create_app(panel, event_hub)
    saw_snapshot_chunk = False
    registered_during_snapshot = 0

    async def run_aborted_stream() -> None:
        nonlocal saw_snapshot_chunk, registered_during_snapshot
        disconnect_gate = asyncio.Event()

        async def receive() -> dict[str, object]:
            await disconnect_gate.wait()
            return {"type": "http.disconnect"}

        async def send(message: dict[str, object]) -> None:
            nonlocal saw_snapshot_chunk, registered_during_snapshot
            if message["type"] == "http.response.body":
                saw_snapshot_chunk = True
                registered_during_snapshot = event_hub.subscriber_count
                disconnect_gate.set()

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/api/events",
            "raw_path": b"/api/events",
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        await asyncio.wait_for(app(scope, receive, send), timeout=1.0)

    asyncio.run(run_aborted_stream())

    assert saw_snapshot_chunk is True
    assert registered_during_snapshot == 1
    assert event_hub.subscriber_count == 0


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_openapi_and_docs_endpoints_return_404(path: str) -> None:
    client, _, _, _ = _make_http_stack(connected=True)

    response = client.get(path)

    assert response.status_code == 404


def test_cors_headers_are_absent_even_with_origin_header() -> None:
    client, _, _, _ = _make_http_stack(connected=True)

    response = client.post(
        "/api/led",
        json={"state": "ON"},
        headers={"Origin": "https://obca-strona.example"},
    )

    assert response.status_code == 202
    assert "access-control-allow-origin" not in response.headers


def test_root_returns_404_when_static_dir_missing(tmp_path: Path) -> None:
    missing_dir = tmp_path / "nonexistent-static"
    client, _, _, _ = _make_http_stack(connected=True, static_dir=missing_dir)

    response = client.get("/")

    assert response.status_code == 404


def test_root_serves_index_html_when_static_dir_exists(tmp_path: Path) -> None:
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    (static_dir / "index.html").write_text("<h1>Panel MQTT</h1>", encoding="utf-8")
    client, _, _, _ = _make_http_stack(connected=True, static_dir=static_dir)

    response = client.get("/")

    assert response.status_code == 200
    assert "Panel MQTT" in response.text
