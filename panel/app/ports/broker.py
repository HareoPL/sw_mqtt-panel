"""Typy kontraktu oraz porty komunikacji MQTT i strumienia zdarzeń panelu."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True)
class TopicSpec:
    """Specyfikacja pojedynczego tematu MQTT odczytana z kontraktu."""

    topic: str
    values: tuple[str, ...]
    qos: int
    retain: bool


@dataclass(frozen=True, slots=True)
class FreePublishPolicy:
    """Ograniczenia i parametry dowolnej publikacji MQTT z kontraktu."""

    topic_prefix: str
    max_topic_length: int
    forbidden_topic_chars: tuple[str, ...]
    max_payload_bytes: int
    payload_encoding: str
    qos: int
    retain: bool


@dataclass(frozen=True, slots=True)
class PanelContract:
    """Kompletny zestaw tematów i ograniczeń panelu dla jednego urządzenia."""

    device_id: str
    led_set: TopicSpec
    led_state: TopicSpec
    status: TopicSpec
    panel_subscription: str
    subscription_qos: int
    free_publish: FreePublishPolicy


@dataclass(frozen=True, slots=True)
class PanelEvent:
    """Zdarzenie rozgłaszane przez domenę panelu do odbiorców SSE."""

    event: str
    data: dict[str, object]


class MqttBrokerPort(Protocol):
    """Port wyjściowy klienta MQTT używany przez domenę panelu."""

    def is_connected(self) -> bool:
        """Informuje, czy klient ma aktywne połączenie z brokerem."""
        ...

    def publish(self, topic: str, payload: str, qos: int, retain: bool) -> None:
        """Publikuje wiadomość tekstową na wskazany temat MQTT."""
        ...

    def subscribe(self, topic: str, qos: int) -> None:
        """Subskrybuje wzorzec tematów MQTT z zadanym QoS."""
        ...


class BrokerEventHandler(Protocol):
    """Port wejściowy zdarzeń brokera odbieranych przez domenę panelu."""

    def on_connect(self) -> None:
        """Obsługuje nawiązanie lub odnowienie połączenia z brokerem."""
        ...

    def on_disconnect(self) -> None:
        """Obsługuje rozłączenie klienta z brokerem."""
        ...

    def on_message(self, topic: str, payload: bytes, retain: bool) -> None:
        """Obsługuje przychodzącą wiadomość z subskrypcji MQTT."""
        ...


class EventSink(Protocol):
    """Port wyjściowy rozgłaszania zdarzeń panelu."""

    def emit(self, event: PanelEvent) -> None:
        """Przekazuje zdarzenie domenowe do rozesłania odbiorcom."""
        ...
