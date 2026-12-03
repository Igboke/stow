from __future__ import annotations

import mimetypes
import shutil
from pathlib import Path, PureWindowsPath

from stow.domain.errors import InvalidPath
from stow.domain.models import FileRecord, Job, new_id, utcnow


class LocalFileStore:
    """Filesystem operations confined to the downloads root."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def safe_path(self, relative: str) -> Path:
        if not relative or "\x00" in relative:
            raise InvalidPath()
        if PureWindowsPath(relative).drive or relative.startswith(("/", "\\")):
            raise InvalidPath()
        if ".." in Path(relative).parts:
            raise InvalidPath()

        candidate = (self.root / relative).resolve()
        if candidate != self.root and not candidate.is_relative_to(self.root):
            raise InvalidPath()
        return candidate

    def relative_path(self, path: Path) -> str:
        resolved = Path(path).expanduser().resolve()
        if not resolved.is_relative_to(self.root):
            raise InvalidPath()
        return resolved.relative_to(self.root).as_posix()

    def register(self, job: Job, paths: list[Path]) -> list[FileRecord]:
        records: list[FileRecord] = []
        for path in paths:
            resolved = Path(path).expanduser().resolve()
            if not resolved.is_file():
                continue
            relative = self.relative_path(resolved)
            mime = mimetypes.guess_type(resolved.name)[0] or "application/octet-stream"
            records.append(
                FileRecord(
                    id=new_id(),
                    job_id=job.id,
                    title=resolved.stem,
                    filename=resolved.name,
                    relative_path=relative,
                    size=resolved.stat().st_size,
                    mime=mime,
                    created_at=utcnow(),
                )
            )
        return records

    def delete(self, record: FileRecord) -> None:
        path = self.safe_path(record.relative_path)
        path.unlink(missing_ok=True)
        parent = path.parent
        while parent != self.root and parent.is_relative_to(self.root):
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent

    def free_space(self) -> int:
        return int(shutil.disk_usage(self.root).free)
