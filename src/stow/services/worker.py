from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from stow.domain.enums import ErrorCode, JobStatus
from stow.domain.errors import DiskFull, DownloadCancelled, StowError
from stow.domain.limits import MIN_FREE_BYTES
from stow.domain.models import DownloadRequest, FileRecord, Job, JobError, ProgressUpdate
from stow.infra.repositories import SqliteFileRepository, SqliteJobRepository
from stow.ports.downloader import Downloader
from stow.ports.files import FileStore
from stow.services.control import JobControl

log = logging.getLogger(__name__)

PROGRESS_INTERVAL_SECONDS = 0.25


class ProgressReporter:
    """Apply progress to a job and persist it at most four times a second."""

    def __init__(
        self,
        repository: SqliteJobRepository,
        job: Job,
        *,
        interval: float = PROGRESS_INTERVAL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._repository = repository
        self._job = job
        self._interval = interval
        self._clock = clock
        self._last_write = clock() - interval

    def __call__(self, update: ProgressUpdate) -> None:
        self._job.apply_progress(update)
        now = self._clock()
        if now - self._last_write >= self._interval:
            self.flush()
            self._last_write = now

    def flush(self) -> None:
        self._repository.save_progress(self._job)


class Worker:
    """A small DB-backed download worker.

    The worker never owns job state in memory: it claims the next queued row,
    reports progress through a throttled writer, and writes the terminal state
    back to SQLite. That keeps the queue durable across restarts.
    """

    def __init__(
        self,
        *,
        repository: SqliteJobRepository,
        file_repository: SqliteFileRepository,
        file_store: FileStore,
        downloader: Downloader,
        control: JobControl | None = None,
        archive_dir: Path | None = None,
        max_jobs: int = 1,
        progress_interval: float = PROGRESS_INTERVAL_SECONDS,
    ) -> None:
        self._repository = repository
        self._file_repository = file_repository
        self._file_store = file_store
        self._downloader = downloader
        self._control = control or JobControl()
        self._archive_dir = archive_dir
        self._max_jobs = max(1, max_jobs)
        self._progress_interval = progress_interval

        self._wake = threading.Event()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._threads: list[threading.Thread] = []
        self._active: set[str] = set()
        self._running = False

    @property
    def control(self) -> JobControl:
        return self._control

    def is_running(self) -> bool:
        with self._lock:
            return self._running and any(thread.is_alive() for thread in self._threads)

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self._running = True
            self._stop.clear()

        reset = self._repository.reset_interrupted()
        if reset:
            log.warning("event=worker.recover interrupted_jobs=%s", reset)

        threads = [
            threading.Thread(target=self._loop, name=f"stow-worker-{index}", daemon=True)
            for index in range(self._max_jobs)
        ]
        with self._lock:
            self._threads = threads
        for thread in threads:
            thread.start()
        log.info("event=worker.start threads=%s", len(threads))

    def stop(self, *, timeout: float = 10.0) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            active = list(self._active)
            threads = list(self._threads)
        for job_id in active:
            self._control.cancel(job_id)

        deadline = time.monotonic() + timeout
        for thread in threads:
            remaining = max(0.0, deadline - time.monotonic())
            thread.join(timeout=remaining)
        with self._lock:
            self._running = False
            self._threads = []
        log.info("event=worker.stop")

    def wake(self) -> None:
        self._wake.set()

    def run_once(self) -> Job | None:
        """Claim and process one queued job. Used by tests and CLI tools."""
        job = self._repository.claim_next()
        if job is None:
            return None
        self._process(job)
        return job

    def _loop(self) -> None:
        while not self._stop.is_set():
            job = self._repository.claim_next()
            if job is None:
                self._wake.wait(timeout=1.0)
                self._wake.clear()
                continue
            if self._stop.is_set():
                job.mark_failed(
                    JobError(
                        ErrorCode.INTERRUPTED,
                        "Stow stopped while this download was starting.",
                    )
                )
                self._repository.update(job)
                return
            self._process(job)

    def _archive_path(self, job: Job) -> Path | None:
        if not job.options.skip_existing or self._archive_dir is None:
            return None
        return self._archive_dir / f"{job.id}.txt"

    def _request(self, job: Job) -> DownloadRequest:
        return DownloadRequest(
            url=job.url,
            kind=job.kind,
            quality=job.quality,
            job_id=job.id,
            custom_format=job.custom_format,
            playlist_items=job.playlist_items,
            options=job.options,
            output_dir=self._file_store.root,
            archive_path=self._archive_path(job),
        )

    def _process(self, job: Job) -> None:
        self._control.register(job.id)
        with self._lock:
            self._active.add(job.id)
        reporter = ProgressReporter(
            self._repository,
            job,
            interval=self._progress_interval,
        )
        log.info("event=job.start job_id=%s url=%s", job.id, job.url)

        try:
            if self._file_store.free_space() < MIN_FREE_BYTES:
                raise DiskFull()
            result = self._downloader.download(
                self._request(job),
                reporter,
                lambda: self._control.is_cancelled(job.id),
            )
            if self._control.is_cancelled(job.id):
                raise DownloadCancelled()

            records = self._file_store.register(job, list(result.paths))
            if records:
                self._file_repository.add_many(records)
            job.output_dir = _common_output_dir(records)
            job.progress = 100.0
            job.transition_to(JobStatus.COMPLETED)
            log.info("event=job.complete job_id=%s files=%s", job.id, len(records))
        except DownloadCancelled:
            job.transition_to(JobStatus.CANCELLED)
            log.info("event=job.cancel job_id=%s", job.id)
        except StowError as exc:
            job.mark_failed(JobError(exc.code, exc.message, exc.hint))
            log.warning(
                "event=job.fail job_id=%s code=%s message=%s",
                job.id,
                exc.code.value,
                exc.message,
            )
        except Exception:
            log.exception("event=job.error job_id=%s", job.id)
            job.mark_failed(
                JobError(
                    ErrorCode.DOWNLOAD_FAILED,
                    "The download failed. Check your connection and retry.",
                )
            )
        finally:
            try:
                reporter.flush()
                self._repository.update(job)
            finally:
                self._control.unregister(job.id)
                with self._lock:
                    self._active.discard(job.id)


def _common_output_dir(records: list[FileRecord]) -> str | None:
    if not records:
        return None
    relative = records[0].relative_path
    parent = PurePosixPath(relative).parent
    if str(parent) in {"", "."}:
        return None
    return str(parent)


__all__ = ["ProgressReporter", "Worker"]
