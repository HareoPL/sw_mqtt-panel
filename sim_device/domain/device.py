"""Domena symulowanego urządzenia LED bez bezpośredniego I/O."""

from __future__ import annotations

import logging
import threading

from sim_device.ports.mqtt import DeviceTopics, MqttPort

INITIAL_LED_STATE = "OFF"
MAX_REJECTED_PAYLOAD_LOG_BYTES = 64

logger = logging.getLogger(__name__)


def _extract_online_value(topics: DeviceTopics) -> str:
    """Wyznacza jedyną wartość obecności z kontraktu różną od last_will."""
    if topics.last_will not in topics.status.values:
        raise ValueError("Wartość last_will musi należeć do wartości tematu status.")
    presence_values = tuple(
        value for value in topics.status.values if value != topics.last_will
    )
    if len(presence_values) != 1:
        raise ValueError(
            "Temat status musi definiować dokładnie jedną wartość obecności różną od last_will."
        )
    return presence_values[0]


class LedDevice:
    """Stan i reguły zachowania urządzenia LED oparte wyłącznie o kontrakt tematów."""

    def __init__(
        self,
        topics: DeviceTopics,
        mqtt: MqttPort,
        initial_state: str = INITIAL_LED_STATE,
    ) -> None:
        if initial_state not in topics.led_state.values:
            raise ValueError(
                f"Stan początkowy {initial_state!r} nie należy do wartości kontraktu led_state."
            )
        self._online_value = _extract_online_value(topics)
        self._topics = topics
        self._mqtt = mqtt
        self._led_state = initial_state
        self._lock = threading.Lock()

    @property
    def led_state(self) -> str:
        """Bieżący potwierdzony stan diody."""
        with self._lock:
            return self._led_state

    def on_connect(self) -> None:
        """Odtwarza subskrypcję poleceń oraz ogłasza obecność i bieżący stan diody."""
        self._mqtt.subscribe(self._topics.led_set.topic, self._topics.led_set.qos)
        self._mqtt.publish(
            self._topics.status.topic,
            self._online_value,
            self._topics.status.qos,
            self._topics.status.retain,
        )
        current_state = self.led_state
        self._mqtt.publish(
            self._topics.led_state.topic,
            current_state,
            self._topics.led_state.qos,
            self._topics.led_state.retain,
        )

    def on_message(self, topic: str, payload: bytes) -> None:
        """Przetwarza przychodzącą wiadomość MQTT zgodnie z kontraktem."""
        if topic != self._topics.led_set.topic:
            return

        command = self._decode_command(topic, payload)
        if command is None:
            return

        with self._lock:
            previous_state = self._led_state
            self._led_state = command

        logger.info("Zmiana stanu LED: %s -> %s", previous_state, command)
        self._mqtt.publish(
            self._topics.led_state.topic,
            command,
            self._topics.led_state.qos,
            self._topics.led_state.retain,
        )

    def on_shutdown(self) -> None:
        """Ogłasza rozłączenie urządzenia przed czystym zamknięciem połączenia."""
        self._mqtt.publish(
            self._topics.status.topic,
            self._topics.last_will,
            self._topics.status.qos,
            self._topics.status.retain,
        )

    def _decode_command(self, topic: str, payload: bytes) -> str | None:
        """Dekoduje ładunek UTF-8 i sprawdza jego zgodność z wartościami led_set."""
        try:
            command = payload.decode("utf-8")
        except UnicodeDecodeError:
            self._log_rejected(topic, payload)
            return None

        if command not in self._topics.led_set.values:
            self._log_rejected(topic, payload)
            return None
        return command

    def _log_rejected(self, topic: str, payload: bytes) -> None:
        """Loguje odrzucony ładunek z przycięciem do limitu bajtów."""
        sample = payload[:MAX_REJECTED_PAYLOAD_LOG_BYTES]
        logger.warning(
            "Odrzucono niepoprawny ładunek na temacie %s (pierwsze %d B): %r",
            topic,
            len(sample),
            sample,
        )
