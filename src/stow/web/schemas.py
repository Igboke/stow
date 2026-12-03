from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from stow.domain.enums import ResolveMode
from stow.domain.urls import MAX_URL_LENGTH


class ResolveRequest(BaseModel):
    """The body of ``POST /api/resolve``."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=MAX_URL_LENGTH)
    mode: ResolveMode = ResolveMode.AUTO
