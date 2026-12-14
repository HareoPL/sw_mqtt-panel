"""Wspólne atrapy portu MQTT i klienta zgodnego z podzbiorem API 2.x."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACT_PATH = REPO_ROOT / "contracts" / "topics.json"


@dataclass(frozen=True, slots=True)
class PublishedMessage:
    """Zarejestrowana publikacja MQTT."""

    topic: str
    payload: str
    qos: int
    retain: bool


@dataclass(frozen=True, slots=True)
class SubscribedTopic:
    """Zarejestrowana subskrypcja MQTT."""

    topic: str
    qos: int


@dataclass(frozen=True, slots=True)
class WillSpec:
    """Zarejestrowana konfiguracja Last Will."""

    topic: str
    payload: str
    qos: int
    retain: bool


class FakeMqttPort:
    """Atrapa portu MqttPort rejestrująca kolejność subskrypcji i publikacji."""

    def __init__(self) -> None:
        self.events: list[tuple[str, object]] = []
        self.published: list[PublishedMessage] = []
        self.subscriptions: list[SubscribedTopic] = []

    def publish(self, topic: str, payload: str, qos: int, retain: bool) -> None:
        message = PublishedMessage(topic=topic, payload=payload, qos=qos, retain=retain)
        self.published.append(message)
        self.events.append(("publish", message))

    def subscribe(self, topic: str, qos: int) -> None:
        subscription = SubscribedTopic(topic=topic, qos=qos)
        self.subscriptions.append(subscription)
        self.events.append(("subscribe", subscription))


class FakeDeviceHandler:
    """Atrapa odbiorcy zdarzeń domenowych do testów adaptera klienta."""

    def __init__(self) -> None:
        self.connect_count = 0
        self.messages: list[tuple[str, bytes]] = []

    def on_connect(self) -> None:
        self.connect_count += 1

    def on_message(self, topic: str, payload: bytes) -> None:
        self.messages.append((topic, payload))


@dataclass(frozen=True, slots=True)
class FakeReasonCode:
    """Atrapa kodu przyczyny callbacków VERSION2."""

    is_failure: bool
    label: str = "Success"

    def __str__(self) -> str:
        return self.label


@dataclass(frozen=True, slots=True)
class FakeMqttMessage:
    """Atrapa obiektu wiadomości przekazywanego do on_message."""

    topic: str
    payload: bytes


class FakePublishInfo:
    """Atrapa uchwytu potwierdzenia publikacji."""

    def __init__(self, calls: list[str], wait_timeouts: list[float | None]) -> None:
        self._calls = calls
        self._wait_timeouts = wait_timeouts

    def wait_for_publish(self, timeout: float | None = None) -> None:
        self._calls.append("wait_for_publish")
        self._wait_timeouts.append(timeout)


class FakePahoClient:
    """Atrapa klienta MQTT 2.x bez użycia sieci."""

    def __init__(self, client_id: str, auto_connect_on_loop_start: bool = False) -> None:
        self.client_id = client_id
        self.auto_connect_on_loop_start = auto_connect_on_loop_start
        self.on_connect: Callable[..., None] | None = None
        self.on_disconnect: Callable[..., None] | None = None
        self.on_message: Callable[..., None] | None = None
        self.calls: list[str] = []
        self.credentials: tuple[str, str | None] | None = None
        self.will: WillSpec | None = None
        self.reconnect_delay: tuple[int, int] | None = None
        self.connect_args: tuple[str, int, int] | None = None
        self.published: list[PublishedMessage] = []
        self.subscriptions: list[SubscribedTopic] = []
        self.wait_timeouts: list[float | None] = []

    def username_pw_set(self, username: str, password: str | None = None) -> None:
        self.calls.append("username_pw_set")
        self.credentials = (username, password)

    def will_set(
        self,
        topic: str,
        payload: str | bytes | None = None,
        qos: int = 0,
        retain: bool = False,
    ) -> None:
        self.calls.append("will_set")
        text_payload = payload.decode("utf-8") if isinstance(payload, bytes) else str(payload)
        self.will = WillSpec(topic=topic, payload=text_payload, qos=qos, retain=retain)

    def reconnect_delay_set(self, min_delay: int = 1, max_delay: int = 120) -> None:
        self.calls.append("reconnect_delay_set")
        self.reconnect_delay = (min_delay, max_delay)

    def connect_async(self, host: str, port: int = 1883, keepalive: int = 60) -> None:
        self.calls.append("connect_async")
        self.connect_args = (host, port, keepalive)

    def loop_start(self) -> int:
        self.calls.append("loop_start")
        if self.auto_connect_on_loop_start:
            self.simulate_connect()
        return 0

    def publish(
        self,
        topic: str,
        payload: str | bytes | None = None,
        qos: int = 0,
        retain: bool = False,
    ) -> FakePublishInfo:
        self.calls.append("publish")
        text_payload = payload.decode("utf-8") if isinstance(payload, bytes) else str(payload)
        self.published.append(
            PublishedMessage(topic=topic, payload=text_payload, qos=qos, retain=retain)
        )
        return FakePublishInfo(self.calls, self.wait_timeouts)

    def subscribe(self, topic: str, qos: int = 0) -> tuple[int, int]:
        self.calls.append("subscribe")
        self.subscriptions.append(SubscribedTopic(topic=topic, qos=qos))
        return (0, len(self.subscriptions))

    def disconnect(self) -> int:
        self.calls.append("disconnect")
        return 0

    def loop_stop(self) -> int:
        self.calls.append("loop_stop")
        return 0

    def simulate_connect(self, is_failure: bool = False, label: str = "Success") -> None:
        """Wywołuje zarejestrowany callback on_connect z sygnaturą VERSION2."""
        assert self.on_connect is not None
        self.on_connect(self, None, None, FakeReasonCode(is_failure=is_failure, label=label), None)

    def simulate_disconnect(self, label: str = "Normal disconnection") -> None:
        """Wywołuje zarejestrowany callback on_disconnect z sygnaturą VERSION2."""
        assert self.on_disconnect is not None
        self.on_disconnect(self, None, None, FakeReasonCode(is_failure=False, label=label), None)

    def simulate_message(self, topic: str, payload: bytes) -> None:
        """Wywołuje zarejestrowany callback on_message."""
        assert self.on_message is not None
        self.on_message(self, None, FakeMqttMessage(topic=topic, payload=payload))
