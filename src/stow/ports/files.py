from __future__ import annotations

from pathlib import Path
from typing import Protocol

from stow.domain.models import FileRecord, Job


class FileStore(Protocol):
    root: Path

    def safe_path(self, relative: str) -> Path: ...

    def relative_path(self, path: Path) -> str: ...

    def register(self, job: Job, paths: list[Path]) -> list[FileRecord]: ...

    def delete(self, record: FileRecord) -> None: ...

    def free_space(self) -> int: ...
