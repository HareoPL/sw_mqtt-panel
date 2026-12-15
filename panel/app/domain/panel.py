"""Logika domenowa panelu: walidacja poleceń, stan urządzenia i dziennik wiadomości."""

from __future__ import annotations

import logging
import threading
import unicodedata
from datetime import datetime, timezone

from panel.app.ports.broker import (
    Clock,
    EventSink,
    FreePublishPolicy,
    MqttBrokerPort,
    PanelContract,
    PanelEvent,
    TopicSpec,
)

EVENT_STATE = "state"
EVENT_MESSAGE = "message"
LOG_PAYLOAD_PREVIEW_BYTES = 64

UNICODE_CONTROL_CATEGORY = "Cc"
NONCHAR_RANGE_START = 0xFDD0
NONCHAR_RANGE_END = 0xFDEF
NONCHAR_PLANE_MASK = 0xFFFF
NONCHAR_PLANE_VALUES = (0xFFFE, 0xFFFF)

logger = logging.getLogger(__name__)


class ValidationError(ValueError):
    """Błąd walidacji danych wejściowych względem kontraktu tematów."""


class BrokerDisconnectedError(RuntimeError):
    """Błąd próby publikacji, gdy klient MQTT nie ma aktywnego połączenia."""


def _utc_now() -> datetime:
    """Zwraca bieżący czas UTC."""
    return datetime.now(timezone.utc)


def _format_utc_iso(moment: datetime) -> str:
    """Formatuje znacznik czasu jako ISO 8601 w strefie UTC."""
    utc_moment = (
        moment.astimezone(timezone.utc)
        if moment.tzinfo is not None
        else moment.replace(tzinfo=timezone.utc)
    )
    return utc_moment.isoformat().replace("+00:00", "Z")


def _encode_strict(value: str, encoding: str, field_label: str) -> bytes:
    """Koduje napis w podanym kodowaniu lub zgłasza ValidationError dla surogatów."""
    try:
        return value.encode(encoding)
    except UnicodeEncodeError as exc:
        raise ValidationError(
            f"{field_label} zawiera znaki niemożliwe do zakodowania w {encoding}."
        ) from exc


def _is_disallowed_mqtt_topic_char(char: str) -> bool:
    """Sprawdza zakazane w tekście MQTT znaki sterujące i nie-znaki Unicode."""
    if unicodedata.category(char) == UNICODE_CONTROL_CATEGORY:
        return True
    code_point = ord(char)
    if NONCHAR_RANGE_START <= code_point <= NONCHAR_RANGE_END:
        return True
    return (code_point & NONCHAR_PLANE_MASK) in NONCHAR_PLANE_VALUES


def _validate_free_topic(topic: str, policy: FreePublishPolicy) -> None:
    """Waliduje temat dowolnej wiadomości względem polityki z kontraktu i reguł MQTT."""
    _encode_strict(topic, policy.payload_encoding, "Temat")

    if not topic.startswith(policy.topic_prefix) or len(topic) <= len(policy.topic_prefix):
        raise ValidationError(
            f"Temat musi zaczynać się od prefiksu {policy.topic_prefix!r} i mieć dalszą część."
        )
    if len(topic) > policy.max_topic_length:
        raise ValidationError(
            f"Temat przekracza limit {policy.max_topic_length} znaków."
        )
    if any(forbidden in topic for forbidden in policy.forbidden_topic_chars):
        raise ValidationError("Temat zawiera niedozwolony znak z kontraktu.")
    if any(_is_disallowed_mqtt_topic_char(ch) for ch in topic):
        raise ValidationError(
            "Temat zawiera niedozwolony znak sterujący lub nie-znak Unicode."
        )


def _validate_free_payload(payload: str, policy: FreePublishPolicy) -> None:
    """Waliduje ładunek dowolnej wiadomości pod kątem kodowania i limitu bajtów."""
    encoded = _encode_strict(payload, policy.payload_encoding, "Ładunek")
    if len(encoded) > policy.max_payload_bytes:
        raise ValidationError(
            f"Ładunek przekracza limit {policy.max_payload_bytes} bajtów."
        )


def _decode_journal_payload(
    raw_payload: bytes,
    max_bytes: int,
    encoding: str,
) -> tuple[str, bool]:
    """Dekoduje co najwyżej max_bytes bajtów ładunku do dziennika wiadomości."""
    truncated = len(raw_payload) > max_bytes
    clipped = raw_payload[:max_bytes]
    return clipped.decode(encoding, errors="replace"), truncated


def _decode_exact(raw_payload: bytes, encoding: str) -> str | None:
    """Dekoduje pełny ładunek ściśle albo zwraca None przy błędzie kodowania."""
    try:
        return raw_payload.decode(encoding)
    except UnicodeDecodeError:
        return None


class PanelService:
    """Serwis domenowy panelu utrzymujący stan urządzenia i publikujący polecenia."""

    def __init__(
        self,
        contract: PanelContract,
        broker: MqttBrokerPort,
        events: EventSink,
        clock: Clock | None = None,
    ) -> None:
        self._contract = contract
        self._broker = broker
        self._events = events
        self._clock = clock or _utc_now
        self._lock = threading.Lock()
        self._broker_connected = False
        self._status: str | None = None
        self._led_state: str | None = None

    def snapshot(self) -> dict[str, object]:
        """Zwraca spójną migawkę bieżącego stanu połączenia i urządzenia."""
        with self._lock:
            return self._snapshot_locked()

    def send_led(self, state: str) -> None:
        """Waliduje i publikuje polecenie diody bez lokalnej zmiany pokazywanego stanu."""
        spec = self._contract.led_set
        if state not in spec.values:
            allowed = ", ".join(spec.values)
            raise ValidationError(f"Niedozwolony stan diody; dozwolone wartości: {allowed}.")
        self._require_connected()
        self._broker.publish(spec.topic, state, spec.qos, spec.retain)

    def publish_free(self, topic: str, payload: str) -> None:
        """Waliduje i publikuje dowolną wiadomość zgodnie z sekcją free_publish kontraktu."""
        policy = self._contract.free_publish
        _validate_free_topic(topic, policy)
        _validate_free_payload(payload, policy)
        self._require_connected()
        self._broker.publish(topic, payload, policy.qos, policy.retain)

    def on_connect(self) -> None:
        """Subskrybuje tematy panelu i rozgłasza migawkę stanu po połączeniu z brokerem."""
        self._broker.subscribe(
            self._contract.panel_subscription,
            self._contract.subscription_qos,
        )
        with self._lock:
            self._broker_connected = True
            snap = self._snapshot_locked()
        self._events.emit(PanelEvent(event=EVENT_STATE, data=snap))

    def on_disconnect(self) -> None:
        """Zeruje nieznany już stan urządzenia i rozgłasza migawkę po rozłączeniu."""
        with self._lock:
            self._broker_connected = False
            self._status = None
            self._led_state = None
            snap = self._snapshot_locked()
        self._events.emit(PanelEvent(event=EVENT_STATE, data=snap))

    def on_message(self, topic: str, payload: bytes, retain: bool) -> None:
        """Rejestruje wiadomość w dzienniku i aktualizuje stan śledzonego urządzenia."""
        policy = self._contract.free_publish
        text, truncated = _decode_journal_payload(
            payload,
            policy.max_payload_bytes,
            policy.payload_encoding,
        )
        message_event = PanelEvent(
            event=EVENT_MESSAGE,
            data={
                "topic": topic,
                "payload": text,
                "truncated": truncated,
                "retain": bool(retain),
                "received_at": _format_utc_iso(self._clock()),
            },
        )
        state_snap = self._apply_state_message(topic, payload, policy.payload_encoding)
        self._events.emit(message_event)
        if state_snap is not None:
            self._events.emit(PanelEvent(event=EVENT_STATE, data=state_snap))

    def _require_connected(self) -> None:
        """Zgłasza BrokerDisconnectedError, gdy klient nie ma połączenia z brokerem."""
        if not self._broker.is_connected():
            raise BrokerDisconnectedError("Brak połączenia z brokerem MQTT.")

    def _apply_state_message(
        self,
        topic: str,
        raw_payload: bytes,
        encoding: str,
    ) -> dict[str, object] | None:
        """Aktualizuje status albo led_state dla śledzonego urządzenia; zwraca migawkę lub None."""
        if topic == self._contract.status.topic:
            return self._update_field("status", self._contract.status, raw_payload, encoding)
        if topic == self._contract.led_state.topic:
            return self._update_field("led_state", self._contract.led_state, raw_payload, encoding)
        return None

    def _update_field(
        self,
        field_name: str,
        spec: TopicSpec,
        raw_payload: bytes,
        encoding: str,
    ) -> dict[str, object] | None:
        """Waliduje i zapisuje wartość pola stanu lub loguje ostrzeżenie bez zmiany stanu."""
        exact = _decode_exact(raw_payload, encoding)
        if exact is None or exact not in spec.values:
            preview = raw_payload[:LOG_PAYLOAD_PREVIEW_BYTES]
            logger.warning(
                "Odrzucono ładunek spoza kontraktu na temacie %s (podgląd %d B): %r",
                spec.topic,
                len(preview),
                preview,
            )
            return None

        with self._lock:
            if field_name == "status":
                self._status = exact
            else:
                self._led_state = exact
            return self._snapshot_locked()

    def _snapshot_locked(self) -> dict[str, object]:
        """Buduje migawkę stanu (wywoływana wyłącznie z założonym self._lock)."""
        return {
            "device_id": self._contract.device_id,
            "broker_connected": self._broker_connected,
            "status": self._status,
            "led_state": self._led_state,
        }
