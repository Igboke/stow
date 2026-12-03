from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import UTC, datetime

from stow.domain.enums import ErrorCode, JobKind, JobStatus, QualityPreset
from stow.domain.models import (
    DownloadOptions,
    FileRecord,
    Job,
    JobError,
    iso,
    utcnow,
)
from stow.infra.db import Database

_JOB_INSERT = """
INSERT INTO jobs (
  id, url, kind, quality, custom_format, playlist_items, options_json, status,
  progress, speed, eta, downloaded_bytes, total_bytes, current_title,
  current_index, total_items, output_dir, error_code, error_message,
  error_hint, cancel_requested, created_at, started_at, finished_at, title
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

_JOB_UPDATE = """
UPDATE jobs SET
  url = ?, kind = ?, quality = ?, custom_format = ?, playlist_items = ?,
  options_json = ?, status = ?, progress = ?, speed = ?, eta = ?,
  downloaded_bytes = ?, total_bytes = ?, current_title = ?, current_index = ?,
  total_items = ?, output_dir = ?, error_code = ?, error_message = ?,
  error_hint = ?, cancel_requested = ?, started_at = ?, finished_at = ?,
  title = ?
WHERE id = ?
"""


def _parse_datetime(value: str | None) -> datetime | None:
    if value is None:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.astimezone(UTC)


def _parse_options(raw: str | None) -> DownloadOptions:
    if not raw:
        return DownloadOptions()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return DownloadOptions()
    if not isinstance(data, dict):
        return DownloadOptions()
    return DownloadOptions(
        skip_existing=bool(data.get("skip_existing", True)),
        write_thumbnail=bool(data.get("write_thumbnail", False)),
        embed_metadata=bool(data.get("embed_metadata", False)),
    )


def _options_json(options: DownloadOptions) -> str:
    return json.dumps(asdict(options), separators=(",", ":"), sort_keys=True)


def _parse_error(row: sqlite3.Row) -> JobError | None:
    code = row["error_code"]
    if code is None:
        return None
    try:
        error_code = ErrorCode(code)
    except ValueError:
        error_code = ErrorCode.INTERNAL_ERROR
    return JobError(error_code, row["error_message"] or "The job failed.", row["error_hint"])


def _job_from_row(row: sqlite3.Row) -> Job:
    return Job(
        id=row["id"],
        url=row["url"],
        kind=JobKind(row["kind"]),
        quality=QualityPreset(row["quality"]),
        title=row["title"],
        custom_format=row["custom_format"],
        playlist_items=row["playlist_items"],
        options=_parse_options(row["options_json"]),
        status=JobStatus(row["status"]),
        progress=float(row["progress"]),
        speed=row["speed"],
        eta=row["eta"],
        downloaded_bytes=row["downloaded_bytes"],
        total_bytes=row["total_bytes"],
        current_title=row["current_title"],
        current_index=row["current_index"],
        total_items=row["total_items"],
        output_dir=row["output_dir"],
        error=_parse_error(row),
        cancel_requested=bool(row["cancel_requested"]),
        created_at=_parse_datetime(row["created_at"]) or utcnow(),
        started_at=_parse_datetime(row["started_at"]),
        finished_at=_parse_datetime(row["finished_at"]),
    )


def _job_params(job: Job) -> tuple[object, ...]:
    return (
        job.id,
        job.url,
        job.kind.value,
        job.quality.value,
        job.custom_format,
        job.playlist_items,
        _options_json(job.options),
        job.status.value,
        job.progress,
        job.speed,
        job.eta,
        job.downloaded_bytes,
        job.total_bytes,
        job.current_title,
        job.current_index,
        job.total_items,
        job.output_dir,
        job.error.code.value if job.error else None,
        job.error.message if job.error else None,
        job.error.hint if job.error else None,
        int(job.cancel_requested),
        iso(job.created_at),
        iso(job.started_at),
        iso(job.finished_at),
        job.title,
    )


class SqliteJobRepository:
    def __init__(self, database: Database) -> None:
        self._db = database

    def add(self, job: Job) -> None:
        with self._db.connect() as conn:
            conn.execute(_JOB_INSERT, _job_params(job))

    def update(self, job: Job) -> None:
        params = _job_params(job)
        # Omit created_at; the update starts at url and ends at id.
        update_params = (
            *params[1:21],
            params[22],
            params[23],
            params[24],
            params[0],
        )
        with self._db.connect() as conn:
            conn.execute(_JOB_UPDATE, update_params)

    def save_progress(self, job: Job) -> None:
        with self._db.connect() as conn:
            conn.execute(
                """
                UPDATE jobs SET
                  progress = ?, speed = ?, eta = ?, downloaded_bytes = ?,
                  total_bytes = ?, current_title = ?, current_index = ?,
                  total_items = ?, output_dir = ?
                WHERE id = ?
                """,
                (
                    job.progress,
                    job.speed,
                    job.eta,
                    job.downloaded_bytes,
                    job.total_bytes,
                    job.current_title,
                    job.current_index,
                    job.total_items,
                    job.output_dir,
                    job.id,
                ),
            )

    def get(self, job_id: str) -> Job | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return _job_from_row(row) if row is not None else None

    def list_jobs(
        self,
        *,
        limit: int = 50,
        statuses: tuple[JobStatus, ...] | None = None,
    ) -> list[Job]:
        query = "SELECT * FROM jobs"
        params: list[object] = []
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            query += f" WHERE status IN ({placeholders})"
            params.extend(status.value for status in statuses)
        query += " ORDER BY created_at DESC, id DESC LIMIT ?"
        params.append(limit)
        with self._db.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [_job_from_row(row) for row in rows]

    def counts(self) -> dict[JobStatus, int]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS count FROM jobs GROUP BY status"
            ).fetchall()
        counts = {status: 0 for status in JobStatus}
        for row in rows:
            try:
                counts[JobStatus(row["status"])] = int(row["count"])
            except ValueError:
                continue
        return counts

    def claim_next(self) -> Job | None:
        """Atomically move the oldest queued job to running."""
        now = iso(utcnow())
        with self._db.connect() as conn:
            row = conn.execute(
                """
                UPDATE jobs
                SET status = ?, started_at = ?, finished_at = NULL,
                    cancel_requested = 0
                WHERE id = (
                  SELECT id FROM jobs WHERE status = ?
                  ORDER BY created_at ASC, id ASC LIMIT 1
                )
                RETURNING *
                """,
                (JobStatus.RUNNING.value, now, JobStatus.QUEUED.value),
            ).fetchone()
        return _job_from_row(row) if row is not None else None

    def reset_interrupted(self) -> int:
        now = iso(utcnow())
        with self._db.connect() as conn:
            cursor = conn.execute(
                """
                UPDATE jobs SET
                  status = ?, error_code = ?, error_message = ?, finished_at = ?
                WHERE status = ?
                """,
                (
                    JobStatus.FAILED.value,
                    ErrorCode.INTERRUPTED.value,
                    "Stow restarted while this download was running.",
                    now,
                    JobStatus.RUNNING.value,
                ),
            )
            return int(cursor.rowcount)

    def delete(self, job_id: str) -> bool:
        with self._db.connect() as conn:
            cursor = conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            return cursor.rowcount > 0


_FILE_INSERT = """
INSERT INTO files (id, job_id, relative_path, title, size, mime, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(relative_path) DO UPDATE SET
  job_id = excluded.job_id,
  title = excluded.title,
  size = excluded.size,
  mime = excluded.mime,
  created_at = excluded.created_at
"""


def _file_from_row(row: sqlite3.Row) -> FileRecord:
    relative = row["relative_path"]
    return FileRecord(
        id=row["id"],
        job_id=row["job_id"],
        title=row["title"],
        filename=relative.rsplit("/", 1)[-1],
        relative_path=relative,
        size=int(row["size"]),
        mime=row["mime"],
        created_at=_parse_datetime(row["created_at"]) or utcnow(),
    )


class SqliteFileRepository:
    def __init__(self, database: Database) -> None:
        self._db = database

    def add(self, record: FileRecord) -> None:
        with self._db.connect() as conn:
            conn.execute(
                _FILE_INSERT,
                (
                    record.id,
                    record.job_id,
                    record.relative_path,
                    record.title,
                    record.size,
                    record.mime,
                    iso(record.created_at),
                ),
            )

    def add_many(self, records: list[FileRecord]) -> None:
        with self._db.connect() as conn:
            conn.executemany(
                _FILE_INSERT,
                [
                    (
                        record.id,
                        record.job_id,
                        record.relative_path,
                        record.title,
                        record.size,
                        record.mime,
                        iso(record.created_at),
                    )
                    for record in records
                ],
            )

    def get(self, file_id: str) -> FileRecord | None:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
        return _file_from_row(row) if row is not None else None

    def list_files(self, *, limit: int = 500) -> list[FileRecord]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM files ORDER BY created_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [_file_from_row(row) for row in rows]

    def for_job(self, job_id: str) -> list[FileRecord]:
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM files
                WHERE job_id = ?
                ORDER BY created_at ASC, relative_path ASC
                """,
                (job_id,),
            ).fetchall()
        return [_file_from_row(row) for row in rows]

    def delete(self, file_id: str) -> bool:
        with self._db.connect() as conn:
            cursor = conn.execute("DELETE FROM files WHERE id = ?", (file_id,))
            return cursor.rowcount > 0
