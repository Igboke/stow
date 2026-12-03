from __future__ import annotations

import argparse
import hashlib
import shutil
from pathlib import Path


def _checksums(staging: Path) -> None:
    lines: list[str] = []
    for path in sorted(staging.rglob("*")):
        if not path.is_file() or path.name == "SHA256SUMS.txt":
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.relative_to(staging).as_posix()}")
    (staging / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Package a standalone Stow build.")
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--name", required=True, help="Asset base name, e.g. Stow-windows-x64")
    parser.add_argument("--format", choices=["zip", "tar.gz"], default="zip")
    parser.add_argument("--readme", type=Path, default=Path("packaging/README-standalone.txt"))
    parser.add_argument("--notices", type=Path, default=Path("THIRD_PARTY_NOTICES.md"))
    args = parser.parse_args()

    if not args.bundle.exists():
        raise SystemExit(f"Bundle not found: {args.bundle}")

    out_dir = Path("dist")
    staging = out_dir / args.name
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    target = staging / args.bundle.name
    if args.bundle.is_dir():
        shutil.copytree(args.bundle, target, symlinks=True)
    else:
        shutil.copy2(args.bundle, target)
        target.chmod(target.stat().st_mode | 0o111)

    shutil.copy2(args.readme, staging / "README.txt")
    if args.notices.exists():
        shutil.copy2(args.notices, staging / "THIRD_PARTY_NOTICES.md")
    _checksums(staging)

    archive_format = "gztar" if args.format == "tar.gz" else "zip"
    archive_base = out_dir / args.name
    archive = shutil.make_archive(
        str(archive_base),
        archive_format,
        root_dir=staging.parent,
        base_dir=staging.name,
    )
    print(archive)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
