"""Wspólne atrapy klienta MQTT, portu brokera, pętli zdarzeń i zegara dla testów pr-safe."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from panel.app.adapters.contract_file import load_panel_contract
from panel.app.ports.broker import PanelContract, PanelEvent

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACT_PATH = REPO_ROOT / "contracts" / "topics.json"


@dataclass(frozen=True, slots=True)
class FakeReasonCode:
    """Atrapa obiektu ReasonCode z API VERSION2 paho-mqtt."""

    is_failure: bool = False
    label: str = "Success"

    def __str__(self) -> str:
        return self.label


@dataclass(frozen=True, slots=True)
class FakeMqttMessage:
    """Atrapa przychodzącej wiadomości MQTT z paho-mqtt."""

    topic: str
    payload: bytes
    retain: bool = False


@dataclass(frozen=True, slots=True)
class PublishedCall:
    """Zapisane wywołanie publikacji MQTT."""

    topic: str
    payload: str
    qos: int
    retain: bool


@dataclass(frozen=True, slots=True)
class SubscribedCall:
    """Zapisane wywołanie subskrypcji MQTT."""

    topic: str
    qos: int


class FakePahoClient:
    """Atrapa klienta paho-mqtt 2.x rejestrująca kolejność wywołań bez sieci."""

    def __init__(self) -> None:
        self.on_connect: Callable[..., None] | None = None
        self.on_disconnect: Callable[..., None] | None = None
        self.on_message: Callable[..., None] | None = None
        self.call_order: list[str] = []
        self.credentials: tuple[str, str | None] | None = None
        self.reconnect_delay: tuple[int, int] | None = None
        self.connect_args: tuple[str, int, int] | None = None
        self.published: list[PublishedCall] = []
        self.subscribed: list[SubscribedCall] = []
        self.connected = False
        self.loop_started = False
        self.disconnected_called = False
        self.loop_stopped = False

    def username_pw_set(self, username: str, password: str | None = None) -> None:
        self.call_order.append("username_pw_set")
        self.credentials = (username, password)

    def reconnect_delay_set(self, min_delay: int = 1, max_delay: int = 120) -> None:
        self.call_order.append("reconnect_delay_set")
        self.reconnect_delay = (min_delay, max_delay)

    def connect_async(self, host: str, port: int = 1883, keepalive: int = 60) -> None:
        self.call_order.append("connect_async")
        self.connect_args = (host, port, keepalive)

    def loop_start(self) -> None:
        self.call_order.append("loop_start")
        self.loop_started = True

    def publish(
        self,
        topic: str,
        payload: str | bytes | None = None,
        qos: int = 0,
        retain: bool = False,
    ) -> None:
        self.call_order.append("publish")
        text = payload.decode("utf-8") if isinstance(payload, bytes) else str(payload or "")
        self.published.append(PublishedCall(topic=topic, payload=text, qos=qos, retain=retain))

    def subscribe(self, topic: str, qos: int = 0) -> None:
        self.call_order.append("subscribe")
        self.subscribed.append(SubscribedCall(topic=topic, qos=qos))

    def is_connected(self) -> bool:
        return self.connected

    def disconnect(self) -> None:
        self.call_order.append("disconnect")
        self.disconnected_called = True
        self.connected = False

    def loop_stop(self) -> None:
        self.call_order.append("loop_stop")
        self.loop_stopped = True

    def simulate_connect(self, *, is_failure: bool = False, label: str = "Success") -> None:
        """Wywołuje callback on_connect z zadanym kodem przyczyny."""
        self.connected = not is_failure
        if self.on_connect is not None:
            self.on_connect(
                self,
                None,
                {},
                FakeReasonCode(is_failure=is_failure, label=label),
                None,
            )

    def simulate_disconnect(self, *, label: str = "Normal disconnection") -> None:
        """Wywołuje callback on_disconnect i oznacza brak połączenia."""
        self.connected = False
        if self.on_disconnect is not None:
            self.on_disconnect(
                self,
                None,
                {},
                FakeReasonCode(is_failure=False, label=label),
                None,
            )

    def simulate_message(self, topic: str, payload: bytes, *, retain: bool = False) -> None:
        """Dostarcza wiadomość MQTT do zarejestrowanego callbacku on_message."""
        if self.on_message is not None:
            self.on_message(self, None, FakeMqttMessage(topic=topic, payload=payload, retain=retain))


@dataclass
class FakeBrokerPort:
    """Prosta atrapa portu MqttBrokerPort do testów czystej domeny."""

    connected: bool = False
    published: list[PublishedCall] = field(default_factory=list)
    subscribed: list[SubscribedCall] = field(default_factory=list)

    def is_connected(self) -> bool:
        return self.connected

    def publish(self, topic: str, payload: str, qos: int, retain: bool) -> None:
        self.published.append(PublishedCall(topic=topic, payload=payload, qos=qos, retain=retain))

    def subscribe(self, topic: str, qos: int) -> None:
        self.subscribed.append(SubscribedCall(topic=topic, qos=qos))


@dataclass
class RecordingEventSink:
    """Atrapa EventSink zbierająca wszystkie wyemitowane zdarzenia w kolejności."""

    events: list[PanelEvent] = field(default_factory=list)

    def emit(self, event: PanelEvent) -> None:
        self.events.append(event)


class FakeEventLoop:
    """Atrapa pętli asyncio rejestrująca użycie call_soon_threadsafe."""

    def __init__(self, *, closed: bool = False, execute_immediately: bool = False) -> None:
        self._closed = closed
        self._execute_immediately = execute_immediately
        self.scheduled: list[tuple[Callable[..., object], tuple[object, ...]]] = []

    def is_closed(self) -> bool:
        return self._closed

    def call_soon_threadsafe(
        self,
        callback: Callable[..., object],
        *args: object,
    ) -> object:
        if self._closed:
            raise RuntimeError("Event loop is closed")
        self.scheduled.append((callback, args))
        if self._execute_immediately:
            return callback(*args)
        return None


def load_real_contract(device_id: str = "sim-01") -> PanelContract:
    """Wczytuje bieżący kontrakt z repozytorium dla podanego identyfikatora urządzenia."""
    return load_panel_contract(CONTRACT_PATH, device_id)


def fixed_clock(moment: datetime | None = None) -> Callable[[], datetime]:
    """Zwraca deterministyczny zegar UTC do testów."""
    fixed = moment or datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)
    return lambda: fixed
