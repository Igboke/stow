from __future__ import annotations

import os
import shutil
import stat
import sys
from pathlib import Path

import imageio_ffmpeg


def main() -> int:
    default_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    destination = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("vendor") / default_name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), destination)
    destination.chmod(destination.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)
    print(destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
