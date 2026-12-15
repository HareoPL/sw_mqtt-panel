"""Rozgłaszanie zdarzeń panelu z wątku MQTT do strumieni asyncio (SSE)."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from typing import Protocol

from panel.app.ports.broker import PanelEvent

DEFAULT_QUEUE_SIZE = 256

logger = logging.getLogger(__name__)


class EventLoopLike(Protocol):
    """Minimalny protokół pętli asyncio używany do bezpiecznego przekazania między wątkami."""

    def call_soon_threadsafe(
        self,
        callback: Callable[..., object],
        *args: object,
    ) -> object:
        """Planuje wywołanie funkcji w wątku pętli zdarzeń."""
        ...

    def is_closed(self) -> bool:
        """Informuje, czy pętla zdarzeń jest już zamknięta."""
        ...


class EventHub:
    """Wieloodbiorczy rozgłaszacz zdarzeń z ograniczonymi kolejkami per strumień SSE."""

    def __init__(
        self,
        max_queue_size: int = DEFAULT_QUEUE_SIZE,
        loop: EventLoopLike | None = None,
    ) -> None:
        if max_queue_size < 1:
            raise ValueError("Rozmiar kolejki zdarzeń musi być dodatni.")
        self._max_queue_size = max_queue_size
        self._loop: EventLoopLike | None = loop
        self._lock = threading.Lock()
        self._subscribers: set[asyncio.Queue[PanelEvent | None]] = set()
        self._closed = False

    @property
    def is_closed(self) -> bool:
        """Informuje, czy rozgłaszacz został zamknięty."""
        with self._lock:
            return self._closed

    @property
    def subscriber_count(self) -> int:
        """Zwraca bieżącą liczbę aktywnych kolejek strumieni."""
        with self._lock:
            return len(self._subscribers)

    def bind_loop(self, loop: EventLoopLike) -> None:
        """Przypisuje pętlę asyncio używaną do dostarczania zdarzeń z innych wątków."""
        with self._lock:
            self._loop = loop

    def register(self) -> asyncio.Queue[PanelEvent | None]:
        """Rejestruje nową kolejkę strumienia w bieżącej pętli asyncio."""
        running_loop = asyncio.get_running_loop()
        queue: asyncio.Queue[PanelEvent | None] = asyncio.Queue(maxsize=self._max_queue_size)
        with self._lock:
            if self._loop is None:
                self._loop = running_loop
            if self._closed:
                queue.put_nowait(None)
                return queue
            self._subscribers.add(queue)
        return queue

    def unregister(self, queue: asyncio.Queue[PanelEvent | None]) -> None:
        """Usuwa kolejkę strumienia (bezpieczne wielokrotne wywołanie)."""
        with self._lock:
            self._subscribers.discard(queue)

    def emit(self, event: PanelEvent) -> None:
        """Przekazuje zdarzenie do pętli asyncio wyłącznie przez call_soon_threadsafe."""
        with self._lock:
            if self._closed:
                return
            loop = self._loop

        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._dispatch, event)
        except RuntimeError:
            logger.debug("Pominięto rozgłoszenie zdarzenia: pętla asyncio została zamknięta.")

    def close(self) -> None:
        """Kończy wszystkie aktywne i przyszłe strumienie (bezpieczne z dowolnego wątku)."""
        with self._lock:
            self._closed = True
            loop = self._loop

        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._close_all_on_loop)
        except RuntimeError:
            logger.debug("Pętla asyncio była już zamknięta podczas zamykania EventHub.")

    def _dispatch(self, event: PanelEvent) -> None:
        """Wstawia zdarzenie do kolejek odbiorców; przepełniony strumień zostaje zakończony."""
        with self._lock:
            if self._closed:
                return
            subscribers = list(self._subscribers)

        overflowed: list[asyncio.Queue[PanelEvent | None]] = []
        for queue in subscribers:
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                overflowed.append(queue)

        for queue in overflowed:
            logger.warning(
                "Przepełnienie kolejki SSE (limit %d) — kończenie powolnego strumienia.",
                self._max_queue_size,
            )
            self._terminate_queue(queue)

    def _close_all_on_loop(self) -> None:
        """Kończy wszystkie aktywne kolejki w wątku pętli asyncio."""
        with self._lock:
            subscribers = list(self._subscribers)
            self._subscribers.clear()
        for queue in subscribers:
            self._terminate_queue(queue)

    def _terminate_queue(self, queue: asyncio.Queue[PanelEvent | None]) -> None:
        """Usuwa kolejkę z odbiorców, opróżnia bufor i wstawia znacznik końca strumienia."""
        with self._lock:
            self._subscribers.discard(queue)
        while not queue.empty():
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        try:
            queue.put_nowait(None)
        except asyncio.QueueFull:
            logger.debug("Kolejka SSE pozostała pełna przy wstawianiu znacznika zamknięcia.")
