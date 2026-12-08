from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from stow.domain.enums import JobKind, JobStatus, QualityPreset, ResolveMode
from stow.domain.errors import Conflict, InvalidPlaylistItems, NotFound
from stow.domain.formats import parse_playlist_items, validate_custom_format
from stow.domain.models import DownloadOptions, Job, new_id
from stow.domain.urls import apply_mode, classify_url
from stow.infra.repositories import SqliteJobRepository
from stow.services.control import JobControl

log = logging.getLogger(__name__)


class JobService:
    """Use cases for creating, listing, cancelling, retrying, and deleting jobs."""

    def __init__(
        self,
        repository: SqliteJobRepository,
        *,
        control: JobControl | None = None,
        wake: Callable[[], None] | None = None,
        archive_dir: Path | None = None,
        allow_any_url: bool | Callable[[], bool] = False,
    ) -> None:
        self._repository = repository
        self._control = control or JobControl()
        self._wake = wake or (lambda: None)
        self._archive_dir = archive_dir
        self._allow_any_url = allow_any_url

    def _allow(self) -> bool:
        value = self._allow_any_url
        return value() if callable(value) else value

    def create(
        self,
        *,
        url: str,
        kind: JobKind,
        quality: QualityPreset,
        title: str | None = None,
        custom_format: str | None = None,
        playlist_items: str | None = None,
        options: DownloadOptions | None = None,
    ) -> Job:
        parsed = classify_url(url, allow_any_url=self._allow())
        target = apply_mode(parsed, ResolveMode(kind.value))

        if quality is QualityPreset.CUSTOM:
            custom_format = validate_custom_format(custom_format)
        else:
            custom_format = None

        items = parse_playlist_items(playlist_items)
        if kind is JobKind.VIDEO and items is not None:
            raise InvalidPlaylistItems("Choose a playlist before selecting items.")

        job = Job(
            id=new_id(),
            url=target.url,
            kind=kind,
            quality=quality,
            title=title.strip() if title and title.strip() else None,
            custom_format=custom_format,
            playlist_items=items,
            options=options or DownloadOptions(),
        )
        self._repository.add(job)
        log.info("event=job.create job_id=%s url=%s kind=%s", job.id, job.url, kind.value)
        self._wake()
        return job

    def get(self, job_id: str) -> Job:
        job = self._repository.get(job_id)
        if job is None:
            raise NotFound("That download doesn't exist.")
        return job

    def list(
        self,
        *,
        limit: int = 50,
        statuses: tuple[JobStatus, ...] | None = None,
    ) -> list[Job]:
        return self._repository.list_jobs(limit=limit, statuses=statuses)

    def counts(self) -> dict[JobStatus, int]:
        return self._repository.counts()

    def cancel(self, job_id: str) -> Job:
        job = self.get(job_id)
        if job.status is JobStatus.QUEUED:
            job.transition_to(JobStatus.CANCELLED)
            self._repository.update(job)
            self._control.cancel(job_id)
        elif job.status is JobStatus.RUNNING:
            self._control.cancel(job_id)
            job.cancel_requested = True
            self._repository.update(job)
        else:
            raise Conflict("That download has already finished.")
        log.info("event=job.cancel job_id=%s", job_id)
        return job

    def retry(self, job_id: str) -> Job:
        job = self.get(job_id)
        if job.status not in {JobStatus.FAILED, JobStatus.CANCELLED}:
            raise Conflict("Only finished downloads can be retried.")
        self._control.clear(job_id)
        job.retry()
        self._repository.update(job)
        log.info("event=job.retry job_id=%s", job_id)
        self._wake()
        return job

    def delete(self, job_id: str) -> None:
        job = self.get(job_id)
        if not job.is_terminal:
            raise Conflict("Cancel the download before removing it.")
        self._repository.delete(job_id)
        self._control.clear(job_id)
        if self._archive_dir is not None:
            (self._archive_dir / f"{job_id}.txt").unlink(missing_ok=True)
        log.info("event=job.delete job_id=%s", job_id)

    def validate_quality(self, quality: QualityPreset, custom_format: str | None) -> None:
        if quality is QualityPreset.CUSTOM:
            validate_custom_format(custom_format)
