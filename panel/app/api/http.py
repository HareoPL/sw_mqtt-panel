"""Aplikacja HTTP FastAPI dla backendu panelu: polecenia i strumień SSE."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from starlette.types import Scope

from panel.app.adapters.event_hub import EventHub
from panel.app.domain.panel import (
    EVENT_STATE,
    BrokerDisconnectedError,
    PanelService,
    ValidationError,
)

HTTP_ACCEPTED = 202
HTTP_UNPROCESSABLE_ENTITY = 422
HTTP_SERVICE_UNAVAILABLE = 503

STATIC_CACHE_CONTROL = "no-cache"
STATIC_CSP = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "base-uri 'none'; "
    "form-action 'none'; "
    "frame-ancestors 'none'"
)

LifespanFactory = Callable[[FastAPI], AbstractAsyncContextManager[None]]


class _PanelStaticFiles(StaticFiles):
    """Serwuje pliki strony z wyłączonym użyciem z pamięci bez walidacji oraz nagłówkiem CSP."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = STATIC_CACHE_CONTROL
        response.headers["Content-Security-Policy"] = STATIC_CSP
        return response


class LedCommandRequest(BaseModel):
    """Ciało żądania zmiany stanu diody."""

    model_config = ConfigDict(extra="forbid", strict=True)

    state: str


class PublishRequest(BaseModel):
    """Ciało żądania dowolnej publikacji MQTT."""

    model_config = ConfigDict(extra="forbid", strict=True)

    topic: str
    payload: str


def _format_error_field(loc: tuple[object, ...]) -> str:
    """Buduje czytelną nazwę pola z lokalizacji błędu Pydantic."""
    parts = [str(part) for part in loc if part != "body"]
    return ".".join(parts)


def _format_request_validation_error(exc: RequestValidationError) -> str:
    """Tłumaczy błąd walidacji FastAPI/Pydantic na pojedynczy napis po polsku."""
    errors = exc.errors()
    if not errors:
        return "Niepoprawne dane żądania."

    first = errors[0]
    err_type = str(first.get("type", ""))
    field = _format_error_field(tuple(first.get("loc", ())))

    if err_type == "json_invalid":
        return "Niepoprawny format JSON w treści żądania."
    if err_type == "extra_forbidden":
        return f"Niedozwolone dodatkowe pole: {field}."
    if err_type == "missing":
        if not field:
            return "Wymagane ciało JSON z nagłówkiem Content-Type: application/json."
        return f"Brak wymaganego pola: {field}."
    if err_type == "string_type":
        return f"Pole {field} musi być napisem."
    if field:
        return f"Niepoprawna wartość pola: {field}."
    return "Niepoprawne dane żądania (wymagany Content-Type: application/json i poprawny obiekt JSON)."


def _register_exception_handlers(app: FastAPI) -> None:
    """Rejestruje spójną obsługę błędów 422 i 503 ze skalarnym polem detail."""

    @app.exception_handler(RequestValidationError)
    async def _handle_request_validation(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=HTTP_UNPROCESSABLE_ENTITY,
            content={"detail": _format_request_validation_error(exc)},
        )

    @app.exception_handler(ValidationError)
    async def _handle_domain_validation(
        _request: Request,
        exc: ValidationError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=HTTP_UNPROCESSABLE_ENTITY,
            content={"detail": str(exc)},
        )

    @app.exception_handler(BrokerDisconnectedError)
    async def _handle_broker_disconnected(
        _request: Request,
        exc: BrokerDisconnectedError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=HTTP_SERVICE_UNAVAILABLE,
            content={"detail": str(exc)},
        )


def _register_routes(app: FastAPI, panel: PanelService, event_hub: EventHub) -> None:
    """Rejestruje trasy poleceń i strumienia zdarzeń SSE."""

    @app.post("/api/led", status_code=HTTP_ACCEPTED)
    async def post_led(body: LedCommandRequest) -> dict[str, bool]:
        panel.send_led(body.state)
        return {"accepted": True}

    @app.post("/api/publish", status_code=HTTP_ACCEPTED)
    async def post_publish(body: PublishRequest) -> dict[str, bool]:
        panel.publish_free(body.topic, body.payload)
        return {"accepted": True}

    @app.get("/api/events", response_class=EventSourceResponse)
    async def stream_events() -> AsyncIterator[ServerSentEvent]:
        queue = event_hub.register()
        try:
            if event_hub.is_closed:
                return
            yield ServerSentEvent(data=panel.snapshot(), event=EVENT_STATE)
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield ServerSentEvent(data=item.data, event=item.event)
        finally:
            event_hub.unregister(queue)


def create_app(
    panel: PanelService,
    event_hub: EventHub,
    *,
    static_dir: Path | None = None,
    lifespan: LifespanFactory | None = None,
) -> FastAPI:
    """Tworzy aplikację FastAPI bez CORS i bez automatycznej dokumentacji OpenAPI."""
    app = FastAPI(
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        strict_content_type=True,
        lifespan=lifespan,
    )
    _register_exception_handlers(app)
    _register_routes(app, panel, event_hub)
    if static_dir is not None and static_dir.is_dir():
        app.mount("/", _PanelStaticFiles(directory=str(static_dir), html=True), name="static")
    return app
