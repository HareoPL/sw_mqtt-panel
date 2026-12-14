"""Adapter klienta paho-mqtt 2.x z wstrzykiwaną fabryką klienta."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Protocol

from sim_device.ports.mqtt import DeviceEventHandler, DeviceTopics

RECONNECT_MIN_DELAY_S = 1
RECONNECT_MAX_DELAY_S = 30
PUBLISH_WAIT_TIMEOUT_S = 5.0
MQTT_KEEPALIVE_S = 60

logger = logging.getLogger(__name__)


class PublishInfoLike(Protocol):
    """Podzbiór obiektu potwierdzenia publikacji paho-mqtt."""

    def wait_for_publish(self, timeout: float | None = None) -> None:
        """Czeka na potwierdzenie wysłania wiadomości."""
        ...


class ReasonCodeLike(Protocol):
    """Podzbiór kodu przyczyny z API callbacków VERSION2 paho-mqtt."""

    @property
    def is_failure(self) -> bool:
        """Informuje, czy kod przyczyny oznacza błąd operacji."""
        ...


class MqttMessageLike(Protocol):
    """Podzbiór przychodzącej wiadomości MQTT z paho-mqtt."""

    @property
    def topic(self) -> str:
        """Temat wiadomości."""
        ...

    @property
    def payload(self) -> bytes:
        """Surowy ładunek wiadomości."""
        ...


class PahoClientLike(Protocol):
    """Podzbiór interfejsu klienta paho-mqtt 2.x używany przez adapter."""

    on_connect: Callable[..., None] | None
    on_disconnect: Callable[..., None] | None
    on_message: Callable[..., None] | None

    def username_pw_set(self, username: str, password: str | None = None) -> None:
        """Ustawia dane uwierzytelniania konta MQTT."""
        ...

    def will_set(
        self,
        topic: str,
        payload: str | bytes | None = None,
        qos: int = 0,
        retain: bool = False,
    ) -> None:
        """Konfiguruje wiadomość Last Will dla brokera."""
        ...

    def reconnect_delay_set(self, min_delay: int = 1, max_delay: int = 120) -> None:
        """Ustawia przedział opóźnień ponownego łączenia."""
        ...

    def connect_async(self, host: str, port: int = 1883, keepalive: int = 60) -> None:
        """Inicjuje asynchroniczne połączenie z brokerem."""
        ...

    def loop_start(self) -> object:
        """Uruchamia wątek sieciowy klienta."""
        ...

    def publish(
        self,
        topic: str,
        payload: str | bytes | None = None,
        qos: int = 0,
        retain: bool = False,
    ) -> PublishInfoLike:
        """Publikuje wiadomość MQTT i zwraca uchwyt potwierdzenia."""
        ...

    def subscribe(self, topic: str, qos: int = 0) -> object:
        """Subskrybuje temat MQTT."""
        ...

    def disconnect(self) -> object:
        """Wysyła pakiet DISCONNECT i zamyka sesję."""
        ...

    def loop_stop(self) -> object:
        """Zatrzymuje wątek sieciowy klienta."""
        ...


ClientFactory = Callable[[str], PahoClientLike]


def _default_client_factory(client_id: str) -> PahoClientLike:
    """Tworzy klienta paho-mqtt 2.x; leniwy import umożliwia testy pr-safe bez paho-mqtt."""
    from paho.mqtt import client as mqtt_client

    return mqtt_client.Client(
        mqtt_client.CallbackAPIVersion.VERSION2,
        client_id=client_id,
    )


class PahoMqttAdapter:
    """Adapter łączący porty domeny z klientem paho-mqtt 2.x."""

    def __init__(
        self,
        device_id: str,
        topics: DeviceTopics,
        handler: DeviceEventHandler | None = None,
        client_factory: ClientFactory | None = None,
    ) -> None:
        self._device_id = device_id
        self._topics = topics
        self._handler = handler
        self._client_factory = client_factory or _default_client_factory
        self._client: PahoClientLike | None = None
        self._last_publish: PublishInfoLike | None = None
        self._lock = threading.Lock()

    def set_handler(self, handler: DeviceEventHandler) -> None:
        """Podpina odbiorcę zdarzeń domenowych (on_connect, on_message)."""
        self._handler = handler

    def start(self, host: str, port: int, username: str, password: str) -> None:
        """Konfiguruje uwierzytelnianie, Last Will i uruchamia pętlę połączenia."""
        client = self._client_factory(self._device_id)
        client.on_connect = self._handle_connect
        client.on_disconnect = self._handle_disconnect
        client.on_message = self._handle_message
        client.username_pw_set(username, password)
        client.will_set(
            self._topics.status.topic,
            payload=self._topics.last_will,
            qos=self._topics.status.qos,
            retain=self._topics.status.retain,
        )
        client.reconnect_delay_set(
            min_delay=RECONNECT_MIN_DELAY_S,
            max_delay=RECONNECT_MAX_DELAY_S,
        )
        client.connect_async(host, port, keepalive=MQTT_KEEPALIVE_S)
        self._client = client
        client.loop_start()

    def publish(self, topic: str, payload: str, qos: int, retain: bool) -> None:
        """Publikuje wiadomość przez klienta i zapamiętuje ostatnie potwierdzenie."""
        client = self._require_client()
        info = client.publish(topic, payload=payload, qos=qos, retain=retain)
        with self._lock:
            self._last_publish = info

    def subscribe(self, topic: str, qos: int) -> None:
        """Subskrybuje temat na aktywnym kliencie MQTT."""
        client = self._require_client()
        client.subscribe(topic, qos=qos)

    def stop(self) -> None:
        """Czeka na potwierdzenie ostatniej publikacji, rozłącza klienta i zatrzymuje pętlę."""
        client = self._client
        if client is None:
            return

        with self._lock:
            last_publish = self._last_publish

        if last_publish is not None:
            try:
                last_publish.wait_for_publish(timeout=PUBLISH_WAIT_TIMEOUT_S)
            except (RuntimeError, ValueError) as exc:
                logger.warning(
                    "Nie udało się potwierdzić ostatniej publikacji przed rozłączeniem: %s",
                    exc,
                )

        client.disconnect()
        client.loop_stop()

    def _require_client(self) -> PahoClientLike:
        """Zwraca aktywnego klienta albo zgłasza błąd przed wywołaniem start()."""
        if self._client is None:
            raise RuntimeError("Adapter MQTT nie został jeszcze uruchomiony przez start().")
        return self._client

    def _handle_connect(
        self,
        _client: object,
        _userdata: object,
        _flags: object,
        reason_code: ReasonCodeLike,
        _properties: object,
    ) -> None:
        """Callback VERSION2 przy nawiązaniu (lub odnowieniu) połączenia."""
        if reason_code.is_failure:
            logger.error("Odmowa połączenia z brokerem MQTT: %s", reason_code)
            return

        logger.info("Połączono z brokerem MQTT jako %s", self._device_id)
        if self._handler is not None:
            self._handler.on_connect()

    def _handle_disconnect(
        self,
        _client: object,
        _userdata: object,
        _disconnect_flags: object,
        reason_code: ReasonCodeLike,
        _properties: object,
    ) -> None:
        """Callback VERSION2 przy rozłączeniu z brokerem."""
        logger.warning("Rozłączono z brokerem MQTT: %s", reason_code)

    def _handle_message(
        self,
        _client: object,
        _userdata: object,
        msg: MqttMessageLike,
    ) -> None:
        """Callback VERSION2 przy odebraniu wiadomości MQTT."""
        if self._handler is not None:
            self._handler.on_message(msg.topic, bytes(msg.payload))
