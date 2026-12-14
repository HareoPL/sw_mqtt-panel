"""Niemutowalne typy kontraktu tematów i porty MQTT warstwy domeny."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class TopicSpec:
    """Skonkretyzowana specyfikacja pojedynczego tematu MQTT z kontraktu."""

    topic: str
    values: tuple[str, ...]
    qos: int
    retain: bool


@dataclass(frozen=True, slots=True)
class DeviceTopics:
    """Komplet tematów MQTT urządzenia wczytany z kontraktu."""

    led_set: TopicSpec
    led_state: TopicSpec
    status: TopicSpec
    last_will: str


class MqttPort(Protocol):
    """Port wyjściowy publikacji i subskrypcji MQTT (DIP dla warstwy domeny)."""

    def publish(self, topic: str, payload: str, qos: int, retain: bool) -> None:
        """Publikuje ładunek tekstowy na wskazanym temacie."""
        ...

    def subscribe(self, topic: str, qos: int) -> None:
        """Subskrybuje wskazany temat z zadanym QoS."""
        ...


class DeviceEventHandler(Protocol):
    """Port wejściowy zdarzeń z adaptera MQTT przekazywanych do domeny."""

    def on_connect(self) -> None:
        """Obsługuje udane (także ponowne) połączenie z brokerem."""
        ...

    def on_message(self, topic: str, payload: bytes) -> None:
        """Obsługuje surową wiadomość przychodzącą z brokera."""
        ...
