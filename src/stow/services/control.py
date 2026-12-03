from __future__ import annotations

import threading


class JobControl:
    """Cooperative cancellation shared by the web threads and the worker.

    A cancelled flag is kept separately from the event so a cancel that races
    with the worker's claim is not lost: the worker registers after claiming,
    and ``register`` immediately reflects an already-requested cancellation.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, threading.Event] = {}
        self._cancelled: set[str] = set()

    def register(self, job_id: str) -> threading.Event:
        with self._lock:
            event = self._events.setdefault(job_id, threading.Event())
            if job_id in self._cancelled:
                event.set()
            return event

    def unregister(self, job_id: str) -> None:
        with self._lock:
            self._events.pop(job_id, None)

    def cancel(self, job_id: str) -> None:
        with self._lock:
            self._cancelled.add(job_id)
            event = self._events.get(job_id)
            if event is not None:
                event.set()

    def is_cancelled(self, job_id: str) -> bool:
        with self._lock:
            if job_id in self._cancelled:
                return True
            event = self._events.get(job_id)
            return event is not None and event.is_set()

    def clear(self, job_id: str) -> None:
        with self._lock:
            self._cancelled.discard(job_id)
