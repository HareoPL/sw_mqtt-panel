"""Wejście uruchomieniowe backendu panelu: konfiguracja, cykl życia i serwer uvicorn."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType

import uvicorn
from fastapi import FastAPI

from panel.app.adapters.contract_file import load_panel_contract
from panel.app.adapters.event_hub import EventHub
from panel.app.adapters.paho_client import ClientFactory, PahoBrokerAdapter
from panel.app.api.http import create_app
from panel.app.domain.panel import PanelService
from panel.app.ports.broker import Clock, PanelContract

DEFAULT_DEVICE_ID = "sim-01"
DEFAULT_MQTT_HOST = "localhost"
DEFAULT_MQTT_PORT = 1883
DEFAULT_MQTT_USERNAME = "panel"
DEFAULT_TOPICS_CONTRACT = "contracts/topics.json"
DEFAULT_PANEL_HOST = "127.0.0.1"
DEFAULT_PANEL_PORT = 8000
DEFAULT_STATIC_DIR = Path(__file__).resolve().parents[2] / "static"

MIN_TCP_PORT = 1
MAX_TCP_PORT = 65535
GRACEFUL_SHUTDOWN_TIMEOUT_S = 2

EXIT_OK = 0
EXIT_CONFIG_ERROR = 2

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PanelConfig:
    """Zweryfikowana konfiguracja uruchomieniowa backendu panelu."""

    device_id: str
    mqtt_host: str
    mqtt_port: int
    mqtt_username: str
    mqtt_password: str = field(repr=False)
    topics_contract: Path
    panel_host: str
    panel_port: int


@dataclass(frozen=True, slots=True)
class PanelRuntime:
    """Złożony zestaw komponentów uruchomieniowych panelu."""

    app: FastAPI
    panel: PanelService
    broker: PahoBrokerAdapter
    event_hub: EventHub
    contract: PanelContract


class PanelServer(uvicorn.Server):
    """Serwer uvicorn kończący otwarte strumienie SSE przed łagodnym zamknięciem."""

    def __init__(self, config: uvicorn.Config, event_hub: EventHub) -> None:
        super().__init__(config)
        self._event_hub = event_hub

    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
        """Zamyka strumienie SSE przed standardowym zatrzymaniem serwera uvicorn."""
        self._event_hub.close()
        super().handle_exit(sig, frame)


def _read_env_str(source: Mapping[str, str], name: str, default: str) -> str:
    """Odczytuje zmienną tekstową; jawnie pusta wartość jest błędem konfiguracji."""
    if name not in source:
        return default
    value = source[name].strip()
    if not value:
        raise ValueError(f"Zmienna środowiskowa {name} nie może być pusta.")
    return value


def _parse_port(raw_port: str, name: str) -> int:
    """Parsuje i waliduje numer portu TCP w zakresie 1..65535."""
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ValueError(f"Niepoprawny numer portu {name}: {raw_port!r}.") from exc

    if not (MIN_TCP_PORT <= port <= MAX_TCP_PORT):
        raise ValueError(
            f"Numer portu {name} musi mieścić się w zakresie {MIN_TCP_PORT}..{MAX_TCP_PORT}."
        )
    return port


def _read_env_port(source: Mapping[str, str], name: str, default: int) -> int:
    """Odczytuje numer portu ze zmiennej środowiskowej; pusta wartość jest błędem."""
    if name not in source:
        return default
    raw = source[name].strip()
    if not raw:
        raise ValueError(f"Zmienna środowiskowa {name} nie może być pusta.")
    return _parse_port(raw, name)


def load_config(env: Mapping[str, str] | None = None) -> PanelConfig:
    """Wczytuje i waliduje konfigurację backendu panelu ze zmiennych środowiskowych."""
    source = os.environ if env is None else env
    mqtt_password = source.get("MQTT_PASSWORD", "")
    if not mqtt_password.strip():
        raise ValueError("Wymagana zmienna środowiskowa MQTT_PASSWORD jest brakująca lub pusta.")

    return PanelConfig(
        device_id=_read_env_str(source, "DEVICE_ID", DEFAULT_DEVICE_ID),
        mqtt_host=_read_env_str(source, "MQTT_HOST", DEFAULT_MQTT_HOST),
        mqtt_port=_read_env_port(source, "MQTT_PORT", DEFAULT_MQTT_PORT),
        mqtt_username=_read_env_str(source, "MQTT_USERNAME", DEFAULT_MQTT_USERNAME),
        mqtt_password=mqtt_password,
        topics_contract=Path(_read_env_str(source, "TOPICS_CONTRACT", DEFAULT_TOPICS_CONTRACT)),
        panel_host=_read_env_str(source, "PANEL_HOST", DEFAULT_PANEL_HOST),
        panel_port=_read_env_port(source, "PANEL_PORT", DEFAULT_PANEL_PORT),
    )


def build_runtime(
    config: PanelConfig,
    *,
    client_factory: ClientFactory | None = None,
    clock: Clock | None = None,
    static_dir: Path | None = None,
) -> PanelRuntime:
    """Składa kontrakt, klienta MQTT, domenę, rozgłaszacz zdarzeń i aplikację HTTP."""
    contract = load_panel_contract(config.topics_contract, config.device_id)
    event_hub = EventHub()
    broker = PahoBrokerAdapter(client_factory=client_factory)
    panel = PanelService(contract=contract, broker=broker, events=event_hub, clock=clock)
    broker.set_handler(panel)

    @asynccontextmanager
    async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
        event_hub.bind_loop(asyncio.get_running_loop())
        broker.start(
            host=config.mqtt_host,
            port=config.mqtt_port,
            username=config.mqtt_username,
            password=config.mqtt_password,
        )
        try:
            yield
        finally:
            event_hub.close()
            await asyncio.to_thread(broker.stop)

    resolved_static = DEFAULT_STATIC_DIR if static_dir is None else static_dir
    app = create_app(panel, event_hub, static_dir=resolved_static, lifespan=_lifespan)
    return PanelRuntime(
        app=app,
        panel=panel,
        broker=broker,
        event_hub=event_hub,
        contract=contract,
    )


def build_server(config: PanelConfig, runtime: PanelRuntime) -> PanelServer:
    """Buduje jednoprocesowy serwer uvicorn z zamknięciem strumieni SSE w handle_exit."""
    uvicorn_config = uvicorn.Config(
        app=runtime.app,
        host=config.panel_host,
        port=config.panel_port,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_TIMEOUT_S,
    )
    return PanelServer(uvicorn_config, runtime.event_hub)


def _configure_logging() -> None:
    """Konfiguruje podstawowe logowanie, gdy proces nie posiada jeszcze handlerów."""
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )


def run(
    env: Mapping[str, str] | None = None,
    *,
    client_factory: ClientFactory | None = None,
    server_runner: Callable[[PanelServer], None] | None = None,
) -> int:
    """Waliduje konfigurację, składa aplikację i uruchamia serwer HTTP."""
    try:
        config = load_config(env)
        runtime = build_runtime(config, client_factory=client_factory)
    except (ValueError, OSError) as exc:
        logger.error("Błąd konfiguracji panelu: %s", exc)
        return EXIT_CONFIG_ERROR

    server = build_server(config, runtime)
    if server_runner is not None:
        server_runner(server)
    else:
        server.run()
    return EXIT_OK


def main(env: Mapping[str, str] | None = None) -> int:
    """Konfiguruje logowanie i uruchamia backend panelu."""
    _configure_logging()
    return run(env=env)
