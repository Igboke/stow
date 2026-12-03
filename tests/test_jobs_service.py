from __future__ import annotations

from pathlib import Path

import pytest

from stow.config import Config
from stow.domain.enums import ErrorCode, JobKind, JobStatus, QualityPreset
from stow.domain.errors import (
    Conflict,
    InvalidPlaylistItems,
    InvalidQuality,
    InvalidUrl,
    NotFound,
)
from stow.domain.models import DownloadOptions, JobError
from stow.infra.repositories import SqliteJobRepository
from stow.services.control import JobControl
from stow.services.jobs import JobService

VIDEO_URL = "https://youtu.be/dQw4w9WgXcQ"
PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLabcdefghijklmnopqrstuvwxyz012345"
AMBIGUOUS_URL = (
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLabcdefghijklmnopqrstuvwxyz012345"
)


class Harness:
    def __init__(self, repository: SqliteJobRepository, archive_dir: Path) -> None:
        self.repository = repository
        self.control = JobControl()
        self.wakes = 0
        self.service = JobService(
            repository,
            control=self.control,
            wake=self._wake,
            archive_dir=archive_dir,
        )

    def _wake(self) -> None:
        self.wakes += 1


@pytest.fixture
def harness(job_repository: SqliteJobRepository, config: Config) -> Harness:
    config.archive_dir.mkdir(parents=True, exist_ok=True)
    return Harness(job_repository, config.archive_dir)


def test_create_canonicalizes_url_and_wakes(harness: Harness) -> None:
    job = harness.service.create(
        url=VIDEO_URL,
        kind=JobKind.VIDEO,
        quality=QualityPreset.P1080,
    )
    assert job.url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert job.status is JobStatus.QUEUED
    assert job.progress == 0.0
    assert harness.wakes == 1


def test_create_playlist_with_items_and_options(harness: Harness) -> None:
    job = harness.service.create(
        url=PLAYLIST_URL,
        kind=JobKind.PLAYLIST,
        quality=QualityPreset.AUDIO,
        playlist_items=" 1, 3, 5 - 7 ",
        options=DownloadOptions(skip_existing=False),
    )
    assert job.kind is JobKind.PLAYLIST
    assert job.playlist_items == "1,3,5-7"
    assert job.options.skip_existing is False


def test_create_ambiguous_playlist_uses_playlist_url(harness: Harness) -> None:
    job = harness.service.create(
        url=AMBIGUOUS_URL,
        kind=JobKind.PLAYLIST,
        quality=QualityPreset.BEST,
    )
    assert job.url == PLAYLIST_URL


def test_create_rejects_unknown_url(harness: Harness) -> None:
    with pytest.raises(InvalidUrl):
        harness.service.create(
            url="https://example.com/video",
            kind=JobKind.VIDEO,
            quality=QualityPreset.BEST,
        )
    assert harness.wakes == 0


def test_create_rejects_kind_mismatch(harness: Harness) -> None:
    with pytest.raises(InvalidUrl):
        harness.service.create(
            url=PLAYLIST_URL,
            kind=JobKind.VIDEO,
            quality=QualityPreset.BEST,
        )
    with pytest.raises(InvalidUrl):
        harness.service.create(
            url=VIDEO_URL,
            kind=JobKind.PLAYLIST,
            quality=QualityPreset.BEST,
        )


def test_create_rejects_items_for_a_video(harness: Harness) -> None:
    with pytest.raises(InvalidPlaylistItems):
        harness.service.create(
            url=VIDEO_URL,
            kind=JobKind.VIDEO,
            quality=QualityPreset.BEST,
            playlist_items="1,2",
        )


def test_create_rejects_bad_custom_format(harness: Harness) -> None:
    with pytest.raises(InvalidQuality):
        harness.service.create(
            url=VIDEO_URL,
            kind=JobKind.VIDEO,
            quality=QualityPreset.CUSTOM,
        )
    with pytest.raises(InvalidQuality):
        harness.service.create(
            url=VIDEO_URL,
            kind=JobKind.VIDEO,
            quality=QualityPreset.CUSTOM,
            custom_format="--exec touch /tmp/pwned",
        )


def test_create_ignores_custom_format_for_presets(harness: Harness) -> None:
    job = harness.service.create(
        url=VIDEO_URL,
        kind=JobKind.VIDEO,
        quality=QualityPreset.P720,
        custom_format="137+140",
    )
    assert job.custom_format is None


def test_get_missing_job(harness: Harness) -> None:
    with pytest.raises(NotFound):
        harness.service.get("missing")


def test_cancel_queued_job(harness: Harness) -> None:
    job = harness.service.create(url=VIDEO_URL, kind=JobKind.VIDEO, quality=QualityPreset.BEST)
    cancelled = harness.service.cancel(job.id)
    assert cancelled.status is JobStatus.CANCELLED
    assert harness.control.is_cancelled(job.id)


def test_cancel_running_job_requests_cooperative_stop(harness: Harness) -> None:
    job = harness.service.create(url=VIDEO_URL, kind=JobKind.VIDEO, quality=QualityPreset.BEST)
    job.transition_to(JobStatus.RUNNING)
    harness.repository.update(job)

    cancelled = harness.service.cancel(job.id)
    assert cancelled.status is JobStatus.RUNNING
    assert cancelled.cancel_requested is True
    assert harness.control.is_cancelled(job.id)


def test_cancel_terminal_job_is_rejected(harness: Harness) -> None:
    job = harness.service.create(url=VIDEO_URL, kind=JobKind.VIDEO, quality=QualityPreset.BEST)
    job.transition_to(JobStatus.CANCELLED)
    harness.repository.update(job)
    with pytest.raises(Conflict):
        harness.service.cancel(job.id)


def test_retry_failed_job(harness: Harness) -> None:
    job = harness.service.create(url=VIDEO_URL, kind=JobKind.VIDEO, quality=QualityPreset.BEST)
    job.transition_to(JobStatus.RUNNING)
    job.mark_failed(JobError(ErrorCode.DOWNLOAD_FAILED, "Failed."))
    harness.repository.update(job)
    harness.control.cancel(job.id)

    retried = harness.service.retry(job.id)
    assert retried.status is JobStatus.QUEUED
    assert retried.error is None
    assert retried.progress == 0.0
    assert not harness.control.is_cancelled(job.id)
    assert harness.wakes == 2


def test_retry_completed_job_is_rejected(harness: Harness) -> None:
    job = harness.service.create(url=VIDEO_URL, kind=JobKind.VIDEO, quality=QualityPreset.BEST)
    job.transition_to(JobStatus.RUNNING)
    job.transition_to(JobStatus.COMPLETED)
    harness.repository.update(job)
    with pytest.raises(Conflict):
        harness.service.retry(job.id)


def test_delete_active_job_is_rejected(harness: Harness) -> None:
    job = harness.service.create(url=VIDEO_URL, kind=JobKind.VIDEO, quality=QualityPreset.BEST)
    with pytest.raises(Conflict):
        harness.service.delete(job.id)


def test_delete_terminal_job_removes_archive(harness: Harness, config: Config) -> None:
    job = harness.service.create(url=VIDEO_URL, kind=JobKind.VIDEO, quality=QualityPreset.BEST)
    job.transition_to(JobStatus.CANCELLED)
    harness.repository.update(job)
    archive = config.archive_dir / f"{job.id}.txt"
    archive.write_text("abc\n", encoding="utf-8")

    harness.service.delete(job.id)
    assert harness.repository.get(job.id) is None
    assert not archive.exists()


def test_list_and_counts(harness: Harness) -> None:
    first = harness.service.create(url=VIDEO_URL, kind=JobKind.VIDEO, quality=QualityPreset.BEST)
    second = harness.service.create(
        url=PLAYLIST_URL, kind=JobKind.PLAYLIST, quality=QualityPreset.BEST
    )
    assert {job.id for job in harness.service.list()} == {first.id, second.id}
    counts = harness.service.counts()
    assert counts[JobStatus.QUEUED] == 2
    assert len(harness.service.list(limit=1)) == 1


def test_validate_quality(harness: Harness) -> None:
    harness.service.validate_quality(QualityPreset.CUSTOM, "137+140")
    with pytest.raises(InvalidQuality):
        harness.service.validate_quality(QualityPreset.CUSTOM, "bad selector")
