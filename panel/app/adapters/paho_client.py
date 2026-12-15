"""Adapter klienta paho-mqtt 2.x dla backendu panelu."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Protocol

from panel.app.ports.broker import BrokerEventHandler

MQTT_KEEPALIVE_S = 10
RECONNECT_MIN_DELAY_S = 1
RECONNECT_MAX_DELAY_S = 30

logger = logging.getLogger(__name__)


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

    @property
    def retain(self) -> bool:
        """Flaga retain wiadomości."""
        ...


class PahoClientLike(Protocol):
    """Podzbiór interfejsu klienta paho-mqtt 2.x używany przez adapter panelu."""

    on_connect: Callable[..., None] | None
    on_disconnect: Callable[..., None] | None
    on_message: Callable[..., None] | None

    def username_pw_set(self, username: str, password: str | None = None) -> None:
        """Ustawia dane uwierzytelniania konta MQTT."""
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
    ) -> object:
        """Publikuje wiadomość MQTT."""
        ...

    def subscribe(self, topic: str, qos: int = 0) -> object:
        """Subskrybuje temat MQTT."""
        ...

    def is_connected(self) -> bool:
        """Informuje, czy klient ma aktywne połączenie z brokerem."""
        ...

    def disconnect(self) -> object:
        """Zamyka połączenie z brokerem."""
        ...

    def loop_stop(self) -> object:
        """Zatrzymuje wątek sieciowy klienta."""
        ...


ClientFactory = Callable[[], PahoClientLike]


def default_client_factory() -> PahoClientLike:
    """Tworzy klienta paho-mqtt 2.x bez client_id (nadaje go broker)."""
    from paho.mqtt import client as mqtt_client

    return mqtt_client.Client(mqtt_client.CallbackAPIVersion.VERSION2)


class PahoBrokerAdapter:
    """Adapter łączący porty domeny panelu z klientem paho-mqtt 2.x."""

    def __init__(
        self,
        handler: BrokerEventHandler | None = None,
        client_factory: ClientFactory | None = None,
    ) -> None:
        self._handler = handler
        self._client_factory = client_factory or default_client_factory
        self._client: PahoClientLike | None = None

    def set_handler(self, handler: BrokerEventHandler) -> None:
        """Podpina odbiorcę zdarzeń brokera (on_connect, on_disconnect, on_message)."""
        self._handler = handler

    def is_connected(self) -> bool:
        """Zwraca True wyłącznie, gdy klient istnieje i raportuje aktywne połączenie."""
        return self._client is not None and bool(self._client.is_connected())

    def start(self, host: str, port: int, username: str, password: str) -> None:
        """Konfiguruje klienta MQTT i uruchamia wątek sieciowy bez blokowania startu HTTP."""
        client = self._client_factory()
        client.on_connect = self._handle_connect
        client.on_disconnect = self._handle_disconnect
        client.on_message = self._handle_message
        client.username_pw_set(username, password)
        client.reconnect_delay_set(
            min_delay=RECONNECT_MIN_DELAY_S,
            max_delay=RECONNECT_MAX_DELAY_S,
        )
        client.connect_async(host, port, keepalive=MQTT_KEEPALIVE_S)
        self._client = client
        client.loop_start()

    def publish(self, topic: str, payload: str, qos: int, retain: bool) -> None:
        """Publikuje wiadomość przez aktywnego klienta MQTT."""
        client = self._require_client()
        client.publish(topic, payload=payload, qos=qos, retain=retain)

    def subscribe(self, topic: str, qos: int) -> None:
        """Subskrybuje temat MQTT na aktywnym kliencie."""
        client = self._require_client()
        client.subscribe(topic, qos=qos)

    def stop(self) -> None:
        """Rozłącza klienta MQTT i zatrzymuje wątek sieciowy."""
        client = self._client
        if client is None:
            return
        client.disconnect()
        client.loop_stop()

    def _require_client(self) -> PahoClientLike:
        """Zwraca klienta albo zgłasza błąd przed wywołaniem start()."""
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
        """Callback VERSION2 przy połączeniu lub ponownym połączeniu z brokerem."""
        if reason_code.is_failure:
            logger.error("Odmowa połączenia z brokerem MQTT: %s", reason_code)
            return

        logger.info("Połączono z brokerem MQTT.")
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
        if self._handler is not None:
            self._handler.on_disconnect()

    def _handle_message(
        self,
        _client: object,
        _userdata: object,
        msg: MqttMessageLike,
    ) -> None:
        """Callback VERSION2 przy odebraniu wiadomości MQTT."""
        if self._handler is not None:
            self._handler.on_message(msg.topic, bytes(msg.payload), bool(msg.retain))
