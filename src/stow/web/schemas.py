from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from stow.domain.enums import JobKind, QualityPreset, ResolveMode
from stow.domain.formats import MAX_CUSTOM_FORMAT_LENGTH, MAX_PLAYLIST_ITEMS_LENGTH
from stow.domain.urls import MAX_URL_LENGTH


class ResolveRequest(BaseModel):
    """The body of ``POST /api/resolve``."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=MAX_URL_LENGTH)
    mode: ResolveMode = ResolveMode.AUTO


class DownloadOptionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skip_existing: bool = True
    write_thumbnail: bool = False
    embed_metadata: bool = False


class CreateJobRequest(BaseModel):
    """The body of ``POST /api/jobs``."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=MAX_URL_LENGTH)
    kind: JobKind
    quality: QualityPreset
    title: str | None = Field(default=None, max_length=500)
    custom_format: str | None = Field(default=None, max_length=MAX_CUSTOM_FORMAT_LENGTH)
    playlist_items: str | None = Field(default=None, max_length=MAX_PLAYLIST_ITEMS_LENGTH)
    options: DownloadOptionsRequest = Field(default_factory=DownloadOptionsRequest)


class JobListQuery(BaseModel):
    """Query parameters for ``GET /api/jobs``."""

    limit: int = Field(default=50, ge=1, le=200)
    status: str | None = None


class UpdateSettingsRequest(BaseModel):
    """The body of ``PATCH /api/settings``."""

    model_config = ConfigDict(extra="forbid")

    allow_any_url: bool
