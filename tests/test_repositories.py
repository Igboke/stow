from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from stow.domain.enums import ErrorCode, JobKind, JobStatus, QualityPreset
from stow.domain.models import (
    DownloadOptions,
    FileRecord,
    Job,
    JobError,
)
from stow.infra.db import MIGRATIONS_DIR, Database
from stow.infra.repositories import SqliteFileRepository, SqliteJobRepository


def make_job(
    *,
    job_id: str = "job1",
    status: JobStatus = JobStatus.QUEUED,
    created_at: datetime | None = None,
    quality: QualityPreset = QualityPreset.P1080,
    options: DownloadOptions | None = None,
) -> Job:
    job = Job(
        id=job_id,
        url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        kind=JobKind.VIDEO,
        quality=quality,
        title="A video",
        options=options or DownloadOptions(),
        status=status,
        created_at=created_at or datetime(2026, 12, 3, 12, 0, tzinfo=UTC),
    )
    return job


def make_file(file_id: str = "f1", *, job_id: str | None = "job1") -> FileRecord:
    return FileRecord(
        id=file_id,
        job_id=job_id,
        title="A video",
        filename="A video [abc].mp4",
        relative_path=f"Folder/{file_id}.mp4",
        size=1024,
        mime="video/mp4",
        created_at=datetime(2026, 12, 3, 12, 5, tzinfo=UTC),
    )


def test_initialize_is_idempotent(database: Database) -> None:
    database.initialize()
    with database.connect() as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    assert version == 3
    assert {"jobs", "files", "settings"} <= tables


def test_initialize_upgrades_an_existing_v1_database(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.executescript((MIGRATIONS_DIR / "001_init.sql").read_text(encoding="utf-8"))
        conn.execute("PRAGMA user_version = 1")

    Database(path).initialize()
    with sqlite3.connect(path) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        columns = {row[1] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
    assert version == 3
    assert "error_hint" in columns
    assert "title" in columns


def test_job_round_trip(job_repository: SqliteJobRepository) -> None:
    job = make_job(options=DownloadOptions(skip_existing=False, embed_metadata=True))
    job_repository.add(job)

    loaded = job_repository.get(job.id)
    assert loaded is not None
    assert loaded.id == job.id
    assert loaded.url == job.url
    assert loaded.kind is JobKind.VIDEO
    assert loaded.quality is QualityPreset.P1080
    assert loaded.title == "A video"
    assert loaded.options.skip_existing is False
    assert loaded.options.embed_metadata is True
    assert loaded.status is JobStatus.QUEUED
    assert loaded.progress == 0.0
    assert loaded.created_at == job.created_at


def test_job_update_persists_every_mutable_field(job_repository: SqliteJobRepository) -> None:
    job = make_job()
    job_repository.add(job)
    job.transition_to(JobStatus.RUNNING)
    job.progress = 42.5
    job.speed = 4_000_000
    job.eta = 12
    job.downloaded_bytes = 10
    job.total_bytes = 20
    job.current_title = "Title"
    job.current_index = 2
    job.total_items = 3
    job.output_dir = "Folder"
    job.cancel_requested = True
    job.mark_failed(JobError(ErrorCode.FORBIDDEN, "No.", hint="Retry later."))
    job_repository.update(job)

    loaded = job_repository.get(job.id)
    assert loaded is not None
    assert loaded.status is JobStatus.FAILED
    assert loaded.progress == 42.5
    assert loaded.speed == 4_000_000
    assert loaded.eta == 12
    assert loaded.downloaded_bytes == 10
    assert loaded.total_bytes == 20
    assert loaded.current_title == "Title"
    assert loaded.current_index == 2
    assert loaded.total_items == 3
    assert loaded.output_dir == "Folder"
    assert loaded.cancel_requested is False
    assert loaded.error == JobError(ErrorCode.FORBIDDEN, "No.", "Retry later.")
    assert loaded.started_at is not None
    assert loaded.finished_at is not None


def test_save_progress_only_touches_runtime_fields(
    job_repository: SqliteJobRepository,
) -> None:
    job = make_job()
    job_repository.add(job)
    job.progress = 10.0
    job.current_title = "One"
    job_repository.save_progress(job)

    loaded = job_repository.get(job.id)
    assert loaded is not None
    assert loaded.progress == 10.0
    assert loaded.current_title == "One"
    assert loaded.status is JobStatus.QUEUED


def test_list_is_newest_first_and_filters(job_repository: SqliteJobRepository) -> None:
    job_repository.add(make_job(job_id="old", created_at=datetime(2026, 12, 1, tzinfo=UTC)))
    job_repository.add(make_job(job_id="new", created_at=datetime(2026, 12, 2, tzinfo=UTC)))
    job_repository.add(
        make_job(
            job_id="done",
            status=JobStatus.COMPLETED,
            created_at=datetime(2026, 12, 3, tzinfo=UTC),
        )
    )

    assert [job.id for job in job_repository.list_jobs()] == ["done", "new", "old"]
    assert [job.id for job in job_repository.list_jobs(limit=1)] == ["done"]
    assert [job.id for job in job_repository.list_jobs(statuses=(JobStatus.QUEUED,))] == [
        "new",
        "old",
    ]


def test_counts(job_repository: SqliteJobRepository) -> None:
    job_repository.add(make_job(job_id="q1"))
    job_repository.add(make_job(job_id="q2"))
    job_repository.add(make_job(job_id="r1", status=JobStatus.RUNNING))
    counts = job_repository.counts()
    assert counts[JobStatus.QUEUED] == 2
    assert counts[JobStatus.RUNNING] == 1
    assert counts[JobStatus.COMPLETED] == 0


def test_claim_next_returns_oldest_queued_job(job_repository: SqliteJobRepository) -> None:
    job_repository.add(make_job(job_id="old", created_at=datetime(2026, 12, 1, tzinfo=UTC)))
    job_repository.add(make_job(job_id="new", created_at=datetime(2026, 12, 2, tzinfo=UTC)))

    claimed = job_repository.claim_next()
    assert claimed is not None
    assert claimed.id == "old"
    assert claimed.status is JobStatus.RUNNING
    assert claimed.started_at is not None

    second = job_repository.claim_next()
    assert second is not None
    assert second.id == "new"
    assert job_repository.claim_next() is None


def test_claim_next_clears_cancel_request(job_repository: SqliteJobRepository) -> None:
    job = make_job()
    job.cancel_requested = True
    job_repository.add(job)
    claimed = job_repository.claim_next()
    assert claimed is not None
    assert claimed.cancel_requested is False


def test_reset_interrupted_marks_running_jobs_failed(
    job_repository: SqliteJobRepository,
) -> None:
    running = make_job(job_id="running", status=JobStatus.RUNNING)
    queued = make_job(job_id="queued")
    job_repository.add(running)
    job_repository.add(queued)

    assert job_repository.reset_interrupted() == 1

    loaded = job_repository.get("running")
    assert loaded is not None
    assert loaded.status is JobStatus.FAILED
    assert loaded.error is not None
    assert loaded.error.code is ErrorCode.INTERRUPTED
    assert loaded.finished_at is not None
    assert job_repository.get("queued").status is JobStatus.QUEUED


def test_delete_job(job_repository: SqliteJobRepository) -> None:
    job_repository.add(make_job())
    assert job_repository.delete("job1") is True
    assert job_repository.delete("job1") is False
    assert job_repository.get("job1") is None


def test_file_repository_round_trip(
    job_repository: SqliteJobRepository, file_repository: SqliteFileRepository
) -> None:
    job_repository.add(make_job())
    first = make_file("f1")
    second = make_file("f2")
    file_repository.add_many([first, second])

    loaded = file_repository.get("f1")
    assert loaded is not None
    assert loaded.id == first.id
    assert loaded.relative_path == first.relative_path
    assert loaded.filename == "f1.mp4"
    assert loaded.title == first.title
    assert loaded.size == first.size
    assert loaded.mime == first.mime
    assert loaded.created_at == first.created_at
    assert {record.id for record in file_repository.list_files()} == {"f1", "f2"}
    assert [record.id for record in file_repository.for_job("job1")] == ["f1", "f2"]
    assert file_repository.delete("f1") is True
    assert file_repository.delete("f1") is False
    assert file_repository.get("f1") is None


def test_repeated_file_path_updates_the_existing_record(
    job_repository: SqliteJobRepository, file_repository: SqliteFileRepository
) -> None:
    job_repository.add(make_job())
    first = make_file("f1")
    file_repository.add(first)

    replacement = FileRecord(
        id="f2",
        job_id="job1",
        title="A newer title",
        filename="f1.mp4",
        relative_path="Folder/f1.mp4",
        size=2048,
        mime="video/mp4",
        created_at=datetime(2026, 12, 4, tzinfo=UTC),
    )
    file_repository.add_many([replacement])

    loaded = file_repository.get("f1")
    assert loaded is not None
    assert loaded.title == "A newer title"
    assert loaded.size == 2048
    assert loaded.created_at == replacement.created_at
    assert file_repository.get("f2") is None
    assert len(file_repository.list_files()) == 1


def test_file_job_id_can_be_null_after_job_delete(
    job_repository: SqliteJobRepository, file_repository: SqliteFileRepository
) -> None:
    job_repository.add(make_job())
    file_repository.add(make_file())
    job_repository.delete("job1")
    loaded = file_repository.get("f1")
    assert loaded is not None
    assert loaded.job_id is None


def test_options_survive_corrupt_json(
    job_repository: SqliteJobRepository, database: Database
) -> None:
    job = make_job()
    job_repository.add(job)
    with database.connect() as conn:
        conn.execute("UPDATE jobs SET options_json = 'not-json' WHERE id = ?", (job.id,))
    loaded = job_repository.get(job.id)
    assert loaded is not None
    assert loaded.options == DownloadOptions()


def test_unknown_error_code_falls_back(
    job_repository: SqliteJobRepository, database: Database
) -> None:
    job = make_job()
    job_repository.add(job)
    with database.connect() as conn:
        conn.execute(
            "UPDATE jobs SET error_code = 'future_code', error_message = 'Future.' WHERE id = ?",
            (job.id,),
        )
    loaded = job_repository.get(job.id)
    assert loaded is not None
    assert loaded.error is not None
    assert loaded.error.code is ErrorCode.INTERNAL_ERROR


def test_created_at_is_preserved_on_update(job_repository: SqliteJobRepository) -> None:
    created = datetime(2026, 1, 1, tzinfo=UTC)
    job = make_job(created_at=created)
    job_repository.add(job)
    job.created_at = created + timedelta(days=1)
    job_repository.update(job)
    loaded = job_repository.get(job.id)
    assert loaded is not None
    assert loaded.created_at == created
