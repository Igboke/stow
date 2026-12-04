from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: smoke_standalone.py <path-to-stow>", file=sys.stderr)
        return 2
    executable = Path(sys.argv[1]).resolve()
    if executable.is_dir():
        executable = executable / "Contents" / "MacOS" / "Stow"
    if not executable.is_file():
        print(f"missing executable: {executable}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="stow-smoke-") as temp:
        root = Path(temp)
        env = os.environ.copy()
        env.update(
            {
                "STOW_FAKE": "1",
                "STOW_NO_BROWSER": "1",
                "STOW_PORT": "8123",
                "STOW_DATA_DIR": str(root / "data"),
                "STOW_DOWNLOAD_DIR": str(root / "downloads"),
                "STOW_LOG_LEVEL": "WARNING",
            }
        )
        process = subprocess.Popen(
            [str(executable)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=os.name != "nt",
        )
        base_url = "http://127.0.0.1:8123"
        try:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    output = process.stdout.read() if process.stdout else ""
                    print(output, file=sys.stderr)
                    return 1
                try:
                    with urllib.request.urlopen(f"{base_url}/api/health", timeout=1) as response:
                        health = json.load(response)
                    if health.get("app") == "stow":
                        break
                except (OSError, json.JSONDecodeError):
                    time.sleep(0.5)
            else:
                print("Stow did not become healthy.", file=sys.stderr)
                return 1

            with urllib.request.urlopen(f"{base_url}/", timeout=2) as response:
                page = response.read().decode("utf-8")
            if "Paste a link" not in page:
                print("The UI page did not render.", file=sys.stderr)
                return 1
            print(f"ok {health.get('version')} {health.get('ytdlp')}")
            return 0
        finally:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(os.getpgid(process.pid), signal.SIGTERM)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.stdout is not None:
                process.stdout.close()


if __name__ == "__main__":
    raise SystemExit(main())
