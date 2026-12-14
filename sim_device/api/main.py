"""Wejście uruchomieniowe symulatora urządzenia LED (konfiguracja, sygnały, składanie)."""

from __future__ import annotations

import logging
import os
import signal
import threading
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from sim_device.adapters.contract_file import load_device_topics
from sim_device.adapters.paho_client import ClientFactory, PahoMqttAdapter
from sim_device.domain.device import LedDevice

DEFAULT_DEVICE_ID = "sim-01"
DEFAULT_MQTT_HOST = "localhost"
DEFAULT_MQTT_PORT = 1883
DEFAULT_TOPICS_CONTRACT = "contracts/topics.json"

MIN_TCP_PORT = 1
MAX_TCP_PORT = 65535

EXIT_OK = 0
EXIT_CONFIG_ERROR = 2

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SimConfig:
    """Zweryfikowana konfiguracja uruchomieniowa symulatora."""

    device_id: str
    mqtt_host: str
    mqtt_port: int
    mqtt_password: str
    topics_contract: Path


def _parse_port(raw_port: str) -> int:
    """Parsuje i waliduje numer portu TCP brokera MQTT."""
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ValueError(f"Niepoprawny numer portu MQTT_PORT: {raw_port!r}.") from exc

    if not (MIN_TCP_PORT <= port <= MAX_TCP_PORT):
        raise ValueError(
            f"Numer portu MQTT_PORT musi mieścić się w zakresie {MIN_TCP_PORT}..{MAX_TCP_PORT}."
        )
    return port


def load_config(env: Mapping[str, str] | None = None) -> SimConfig:
    """Wczytuje konfigurację symulatora ze zmiennych środowiskowych."""
    source = os.environ if env is None else env
    device_id = source.get("DEVICE_ID", DEFAULT_DEVICE_ID)
    mqtt_host = source.get("MQTT_HOST", DEFAULT_MQTT_HOST).strip()
    mqtt_port_raw = source.get("MQTT_PORT", str(DEFAULT_MQTT_PORT))
    mqtt_password = source.get("MQTT_PASSWORD", "")
    topics_contract_raw = source.get("TOPICS_CONTRACT", DEFAULT_TOPICS_CONTRACT)

    if not mqtt_host:
        raise ValueError("Zmienna środowiskowa MQTT_HOST nie może być pusta.")
    if not mqtt_password:
        raise ValueError("Wymagana zmienna środowiskowa MQTT_PASSWORD jest brakująca lub pusta.")

    mqtt_port = _parse_port(mqtt_port_raw)
    return SimConfig(
        device_id=device_id,
        mqtt_host=mqtt_host,
        mqtt_port=mqtt_port,
        mqtt_password=mqtt_password,
        topics_contract=Path(topics_contract_raw),
    )


@contextmanager
def _signal_handlers(shutdown_event: threading.Event) -> Iterator[None]:
    """Rejestruje obsługę SIGTERM i SIGINT w głównym wątku i przywraca ją po zakończeniu."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def _on_signal(signum: int, _frame: object) -> None:
        logger.info("Otrzymano sygnał %s — zamykanie symulatora.", signum)
        shutdown_event.set()

    previous_term = signal.getsignal(signal.SIGTERM)
    previous_int = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous_term)
        signal.signal(signal.SIGINT, previous_int)


def _configure_logging() -> None:
    """Konfiguruje podstawowe logowanie, gdy proces nie posiada jeszcze handlerów."""
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )


def run(
    env: Mapping[str, str] | None = None,
    client_factory: ClientFactory | None = None,
    stop_event: threading.Event | None = None,
) -> int:
    """Uruchamia symulator urządzenia aż do ustawienia zdarzenia zatrzymania lub sygnału."""
    try:
        config = load_config(env)
        topics = load_device_topics(config.topics_contract, config.device_id)
    except (ValueError, OSError) as exc:
        logger.error("Błąd konfiguracji symulatora: %s", exc)
        return EXIT_CONFIG_ERROR

    shutdown_event = stop_event if stop_event is not None else threading.Event()
    adapter = PahoMqttAdapter(
        device_id=config.device_id,
        topics=topics,
        client_factory=client_factory,
    )
    device = LedDevice(topics=topics, mqtt=adapter)
    adapter.set_handler(device)

    with _signal_handlers(shutdown_event):
        adapter.start(
            host=config.mqtt_host,
            port=config.mqtt_port,
            username=config.device_id,
            password=config.mqtt_password,
        )
        try:
            shutdown_event.wait()
        finally:
            device.on_shutdown()
            adapter.stop()

    return EXIT_OK


def main(
    env: Mapping[str, str] | None = None,
    client_factory: ClientFactory | None = None,
    stop_event: threading.Event | None = None,
) -> int:
    """Konfiguruje logowanie i uruchamia symulator urządzenia."""
    _configure_logging()
    return run(env=env, client_factory=client_factory, stop_event=stop_event)
