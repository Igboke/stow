from __future__ import annotations

from datetime import UTC, datetime

import pytest

from stow.domain.enums import ErrorCode, JobKind, JobStatus, QualityPreset
from stow.domain.errors import InvalidTransition
from stow.domain.models import (
    FileRecord,
    Job,
    JobError,
    ProgressUpdate,
    new_id,
    utcnow,
)


def make_job() -> Job:
    return Job(
        id=new_id(),
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        kind=JobKind.VIDEO,
        quality=QualityPreset.P1080,
    )


def test_new_job_defaults() -> None:
    job = make_job()
    assert job.status is JobStatus.QUEUED
    assert job.is_active
    assert not job.is_terminal
    assert job.progress == 0.0
    assert job.cancel_requested is False
    assert job.created_at.tzinfo is UTC


def test_legal_transitions_set_timestamps() -> None:
    job = make_job()
    job.transition_to(JobStatus.RUNNING)
    assert job.started_at is not None
    assert job.finished_at is None
    job.transition_to(JobStatus.COMPLETED)
    assert job.is_terminal
    assert job.finished_at is not None


def test_noop_transition_is_allowed() -> None:
    job = make_job()
    job.transition_to(JobStatus.QUEUED)
    assert job.status is JobStatus.QUEUED


@pytest.mark.parametrize(
    ("start", "target"),
    [
        (JobStatus.QUEUED, JobStatus.COMPLETED),
        (JobStatus.QUEUED, JobStatus.FAILED),
        (JobStatus.COMPLETED, JobStatus.RUNNING),
        (JobStatus.COMPLETED, JobStatus.FAILED),
        (JobStatus.RUNNING, JobStatus.QUEUED),
        (JobStatus.CANCELLED, JobStatus.COMPLETED),
    ],
)
def test_illegal_transitions_raise(start: JobStatus, target: JobStatus) -> None:
    job = make_job()
    job.status = start
    with pytest.raises(InvalidTransition):
        job.transition_to(target)


def test_mark_failed_records_error() -> None:
    job = make_job()
    job.transition_to(JobStatus.RUNNING)
    error = JobError(ErrorCode.FORBIDDEN, "YouTube refused the download.")
    job.mark_failed(error)
    assert job.status is JobStatus.FAILED
    assert job.error == error


def test_retry_resets_runtime_fields() -> None:
    job = make_job()
    job.transition_to(JobStatus.RUNNING)
    job.apply_progress(
        ProgressUpdate(
            overall_progress=42.0,
            downloaded_bytes=10,
            total_bytes=20,
            speed=5,
            eta=3,
            current_title="Title",
            current_index=2,
            total_items=4,
        )
    )
    job.mark_failed(JobError(ErrorCode.DOWNLOAD_FAILED, "Broke."))
    job.retry()
    assert job.status is JobStatus.QUEUED
    assert job.progress == 0.0
    assert job.downloaded_bytes is None
    assert job.total_bytes is None
    assert job.speed is None
    assert job.eta is None
    assert job.current_title is None
    assert job.current_index is None
    assert job.total_items is None
    assert job.output_dir is None
    assert job.error is None
    assert job.started_at is None
    assert job.finished_at is None
    assert job.cancel_requested is False


def test_retry_from_cancelled_is_allowed() -> None:
    job = make_job()
    job.transition_to(JobStatus.CANCELLED)
    job.retry()
    assert job.status is JobStatus.QUEUED


def test_retry_from_completed_is_rejected() -> None:
    job = make_job()
    job.transition_to(JobStatus.RUNNING)
    job.transition_to(JobStatus.COMPLETED)
    with pytest.raises(InvalidTransition):
        job.retry()


def test_apply_progress_is_monotonic_and_clamped() -> None:
    job = make_job()
    job.apply_progress(ProgressUpdate(overall_progress=50.0))
    job.apply_progress(ProgressUpdate(overall_progress=40.0))
    assert job.progress == 50.0
    job.apply_progress(ProgressUpdate(overall_progress=150.0))
    assert job.progress == 100.0
    job.apply_progress(ProgressUpdate(overall_progress=-10.0))
    assert job.progress == 100.0


def test_apply_progress_updates_metadata() -> None:
    job = make_job()
    job.apply_progress(
        ProgressUpdate(
            overall_progress=12.3,
            speed=4_200_000,
            eta=42,
            current_title="A video",
            current_index=1,
            total_items=8,
        )
    )
    assert job.speed == 4_200_000
    assert job.eta == 42
    assert job.current_title == "A video"
    assert job.current_index == 1
    assert job.total_items == 8


def test_to_dict_serializes_dates_and_error() -> None:
    job = make_job()
    job.transition_to(JobStatus.RUNNING)
    job.apply_progress(ProgressUpdate(overall_progress=12.34))
    job.mark_failed(JobError(ErrorCode.BOT_CHECK, "Bot check.", hint="Retry."))
    data = job.to_dict()
    assert data["status"] == "failed"
    assert data["progress"] == 12.3
    assert data["kind"] == "video"
    assert data["quality"] == "1080"
    assert isinstance(data["created_at"], str)
    assert data["created_at"].endswith("Z")
    assert data["started_at"].endswith("Z")
    assert data["finished_at"].endswith("Z")
    error = data["error"]
    assert isinstance(error, dict)
    assert error["code"] == "bot_check"
    assert error["hint"] == "Retry."
    assert data["cancel_requested"] is False


def test_to_dict_without_error() -> None:
    job = make_job()
    assert job.to_dict()["error"] is None
    assert job.to_dict()["started_at"] is None


def test_file_record_serialization() -> None:
    record = FileRecord(
        id="f1",
        job_id="j1",
        title="Title",
        filename="Title.mp4",
        relative_path="Sub/Title.mp4",
        size=1024,
        mime="video/mp4",
        created_at=datetime(2026, 12, 3, 12, 0, tzinfo=UTC),
    )
    data = record.to_dict()
    assert data["created_at"] == "2026-12-03T12:00:00Z"
    assert data["size"] == 1024
    assert data["relative_path"] == "Sub/Title.mp4"


def test_utcnow_is_aware() -> None:
    assert utcnow().tzinfo is UTC
