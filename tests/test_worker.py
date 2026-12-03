from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from stow.config import Config
from stow.domain.enums import ErrorCode, JobKind, JobStatus, QualityPreset
from stow.domain.errors import DownloadCancelled, DownloadFailed, Forbidden
from stow.domain.models import (
    DownloadRequest,
    DownloadResult,
    Job,
    ProgressUpdate,
)
from stow.infra.fake_downloader import FakeDownloader
from stow.infra.file_store import LocalFileStore
from stow.infra.repositories import SqliteFileRepository, SqliteJobRepository
from stow.ports.downloader import CancelCheck, ProgressCallback
from stow.services.control import JobControl
from stow.services.worker import ProgressReporter, Worker

VIDEO_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLabcdefghijklmnopqrstuvwxyz012345"


def make_job(
    *,
    kind: JobKind = JobKind.VIDEO,
    url: str = VIDEO_URL,
    quality: QualityPreset = QualityPreset.BEST,
    playlist_items: str | None = None,
) -> Job:
    return Job(
        id=f"job-{kind.value}",
        url=url,
        kind=kind,
        quality=quality,
        playlist_items=playlist_items,
    )


def make_worker(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    downloader: object,
    config: Config,
    *,
    control: JobControl | None = None,
    progress_interval: float = 0.25,
) -> Worker:
    return Worker(
        repository=job_repository,
        file_repository=file_repository,
        file_store=file_store,
        downloader=downloader,  # type: ignore[arg-type]
        control=control,
        archive_dir=config.archive_dir,
        progress_interval=progress_interval,
    )


def test_video_job_completes_and_registers_a_file(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    config: Config,
) -> None:
    job_repository.add(make_job())
    worker = make_worker(job_repository, file_repository, file_store, FakeDownloader(), config)

    processed = worker.run_once()
    assert processed is not None
    loaded = job_repository.get(processed.id)
    assert loaded is not None
    assert loaded.status is JobStatus.COMPLETED
    assert loaded.progress == 100.0
    assert loaded.started_at is not None
    assert loaded.finished_at is not None
    assert loaded.output_dir is None

    files = file_repository.for_job(loaded.id)
    assert len(files) == 1
    assert files[0].mime == "video/mp4"
    assert (file_store.root / files[0].relative_path).is_file()


def test_playlist_job_downloads_selected_items(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    config: Config,
) -> None:
    job_repository.add(
        make_job(
            kind=JobKind.PLAYLIST,
            url=PLAYLIST_URL,
            playlist_items="1,3",
        )
    )
    worker = make_worker(job_repository, file_repository, file_store, FakeDownloader(), config)

    worker.run_once()
    loaded = job_repository.get("job-playlist")
    assert loaded is not None
    assert loaded.status is JobStatus.COMPLETED
    assert loaded.output_dir == "A sample playlist"
    files = file_repository.for_job(loaded.id)
    assert len(files) == 2
    assert all(record.relative_path.startswith("A sample playlist/") for record in files)
    assert (file_store.root / files[0].relative_path).is_file()


def test_low_disk_fails_the_job_before_download(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    config: Config,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(file_store, "free_space", lambda: 0)
    job_repository.add(make_job())
    worker = make_worker(job_repository, file_repository, file_store, FakeDownloader(), config)
    worker.run_once()
    loaded = job_repository.get("job-video")
    assert loaded is not None
    assert loaded.status is JobStatus.FAILED
    assert loaded.error is not None
    assert loaded.error.code is ErrorCode.DISK_FULL
    assert file_repository.for_job(loaded.id) == []


def test_failure_marks_job_failed(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    config: Config,
) -> None:
    job_repository.add(make_job())
    worker = make_worker(
        job_repository,
        file_repository,
        file_store,
        FakeDownloader(fail_with=Forbidden()),
        config,
    )

    worker.run_once()
    loaded = job_repository.get("job-video")
    assert loaded is not None
    assert loaded.status is JobStatus.FAILED
    assert loaded.error is not None
    assert loaded.error.code is ErrorCode.FORBIDDEN
    assert file_repository.for_job(loaded.id) == []


def test_unexpected_error_marks_download_failed(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    config: Config,
) -> None:
    class ExplodingDownloader:
        def download(
            self,
            request: DownloadRequest,
            on_progress: ProgressCallback,
            is_cancelled: CancelCheck,
        ) -> DownloadResult:
            raise RuntimeError("boom")

    job_repository.add(make_job())
    worker = make_worker(
        job_repository,
        file_repository,
        file_store,
        ExplodingDownloader(),
        config,
    )
    worker.run_once()
    loaded = job_repository.get("job-video")
    assert loaded is not None
    assert loaded.status is JobStatus.FAILED
    assert loaded.error is not None
    assert loaded.error.code is ErrorCode.DOWNLOAD_FAILED


def test_cancellation_mid_download(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    config: Config,
) -> None:
    started = threading.Event()

    class BlockingDownloader:
        def download(
            self,
            request: DownloadRequest,
            on_progress: ProgressCallback,
            is_cancelled: CancelCheck,
        ) -> DownloadResult:
            on_progress(ProgressUpdate(overall_progress=12.5))
            started.set()
            for _ in range(500):
                if is_cancelled():
                    raise DownloadCancelled()
                time.sleep(0.005)
            raise AssertionError("cancel was never observed")

    control = JobControl()
    job = make_job()
    job_repository.add(job)
    worker = make_worker(
        job_repository,
        file_repository,
        file_store,
        BlockingDownloader(),
        config,
        control=control,
    )
    thread = threading.Thread(target=worker.run_once)
    thread.start()
    assert started.wait(timeout=2.0)
    control.cancel(job.id)
    thread.join(timeout=3.0)
    assert not thread.is_alive()

    loaded = job_repository.get(job.id)
    assert loaded is not None
    assert loaded.status is JobStatus.CANCELLED
    assert file_repository.for_job(loaded.id) == []


def test_start_recovers_interrupted_jobs(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    config: Config,
) -> None:
    interrupted = make_job()
    interrupted.status = JobStatus.RUNNING
    job_repository.add(interrupted)
    worker = make_worker(job_repository, file_repository, file_store, FakeDownloader(), config)
    worker.start()
    worker.stop(timeout=2.0)

    loaded = job_repository.get(interrupted.id)
    assert loaded is not None
    assert loaded.status is JobStatus.FAILED
    assert loaded.error is not None
    assert loaded.error.code is ErrorCode.INTERRUPTED


def test_interrupted_job_can_be_retried(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    config: Config,
) -> None:
    interrupted = make_job()
    interrupted.status = JobStatus.RUNNING
    job_repository.add(interrupted)
    worker = make_worker(job_repository, file_repository, file_store, FakeDownloader(), config)
    worker.start()
    worker.stop(timeout=2.0)

    loaded = job_repository.get(interrupted.id)
    assert loaded is not None
    assert loaded.status is JobStatus.FAILED
    loaded.retry()
    job_repository.update(loaded)

    worker.run_once()
    retried = job_repository.get(interrupted.id)
    assert retried is not None
    assert retried.status is JobStatus.COMPLETED
    assert len(file_repository.for_job(retried.id)) == 1


def test_start_and_stop_processes_a_queued_job(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    config: Config,
) -> None:
    job_repository.add(make_job())
    worker = make_worker(job_repository, file_repository, file_store, FakeDownloader(), config)
    worker.start()
    try:
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            loaded = job_repository.get("job-video")
            if loaded is not None and loaded.status is JobStatus.COMPLETED:
                break
            time.sleep(0.01)
    finally:
        worker.stop(timeout=3.0)

    loaded = job_repository.get("job-video")
    assert loaded is not None
    assert loaded.status is JobStatus.COMPLETED
    assert not worker.is_running()


def test_progress_reporter_throttles_writes(
    job_repository: SqliteJobRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = make_job()
    job_repository.add(job)
    writes: list[float] = []
    monkeypatch.setattr(
        job_repository,
        "save_progress",
        lambda current: writes.append(current.progress),
    )
    now = [0.0]
    reporter = ProgressReporter(
        job_repository,
        job,
        interval=0.25,
        clock=lambda: now[0],
    )

    reporter(ProgressUpdate(overall_progress=10.0))
    reporter(ProgressUpdate(overall_progress=20.0))
    now[0] = 0.1
    reporter(ProgressUpdate(overall_progress=30.0))
    now[0] = 0.3
    reporter(ProgressUpdate(overall_progress=40.0))
    reporter.flush()

    assert writes == [10.0, 40.0, 40.0]
    assert job.progress == 40.0


def test_worker_does_not_process_when_idle(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    config: Config,
) -> None:
    worker = make_worker(job_repository, file_repository, file_store, FakeDownloader(), config)
    assert worker.run_once() is None
    assert worker.is_running() is False


def test_worker_passes_archive_and_output_dir(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    config: Config,
) -> None:
    seen: list[DownloadRequest] = []

    class RecordingDownloader:
        def download(
            self,
            request: DownloadRequest,
            on_progress: ProgressCallback,
            is_cancelled: CancelCheck,
        ) -> DownloadResult:
            seen.append(request)
            path = (request.output_dir or Path.cwd()) / "recording.mp4"
            path.write_bytes(b"x")
            on_progress(ProgressUpdate(overall_progress=100.0))
            return DownloadResult(paths=(path,), title="Recording")

    job_repository.add(make_job())
    worker = make_worker(
        job_repository,
        file_repository,
        file_store,
        RecordingDownloader(),
        config,
    )
    worker.run_once()
    assert len(seen) == 1
    assert seen[0].output_dir == file_store.root
    assert seen[0].archive_path == config.archive_dir / "job-video.txt"


def test_worker_records_stow_error_hint(
    job_repository: SqliteJobRepository,
    file_repository: SqliteFileRepository,
    file_store: LocalFileStore,
    config: Config,
) -> None:
    job_repository.add(make_job())
    worker = make_worker(
        job_repository,
        file_repository,
        file_store,
        FakeDownloader(fail_with=DownloadFailed("No space.", hint="Free some disk and retry.")),
        config,
    )
    worker.run_once()
    loaded = job_repository.get("job-video")
    assert loaded is not None
    assert loaded.status is JobStatus.FAILED
    assert loaded.error is not None
    assert loaded.error.code is ErrorCode.DOWNLOAD_FAILED
    assert loaded.error.hint == "Free some disk and retry."
