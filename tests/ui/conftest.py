from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest


@dataclass
class StowServer:
    base_url: str
    downloads: Path
    process: subprocess.Popen[str]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(process: subprocess.Popen[str], base_url: str) -> None:
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        if process.poll() is not None:
            output = process.stdout.read() if process.stdout else ""
            raise RuntimeError(f"Stow exited during startup:\n{output}")
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=1) as response:
                data = json.load(response)
            if data.get("status") == "ok":
                return
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            time.sleep(0.1)
    raise RuntimeError("Stow did not become healthy in time.")


@pytest.fixture
def stow_server(tmp_path: Path) -> Iterator[Callable[..., StowServer]]:
    processes: list[subprocess.Popen[str]] = []
    root = Path(__file__).resolve().parents[2]

    def start(
        delay: float = 0.02,
        token: str | None = None,
        lan: bool = False,
        allow_any_url: bool = False,
    ) -> StowServer:
        port = _free_port()
        data_dir = tmp_path / "data"
        downloads = tmp_path / "downloads"
        env = os.environ.copy()
        env.update(
            {
                "STOW_FAKE": "1",
                "STOW_FAKE_DELAY": str(delay),
                "STOW_DATA_DIR": str(data_dir),
                "STOW_DOWNLOAD_DIR": str(downloads),
                "STOW_LOG_LEVEL": "WARNING",
                "PYTHONUNBUFFERED": "1",
            }
        )
        if token:
            env["STOW_TOKEN"] = token
        if lan:
            env["STOW_PUBLIC_HOST"] = "192.168.1.50"
        if allow_any_url:
            env["STOW_ALLOW_ANY_URL"] = "1"
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "stow",
                "serve",
                "--host",
                "0.0.0.0" if lan else "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        base_url = f"http://127.0.0.1:{port}"
        _wait_for_health(process, base_url)
        processes.append(process)
        return StowServer(base_url=base_url, downloads=downloads, process=process)

    yield start

    for process in processes:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        if process.stdout is not None:
            process.stdout.close()
