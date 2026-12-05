"""Generate README screenshots from the deterministic fake backend.

Usage: .venv/bin/python scripts/make_screenshots.py
Requires the Playwright Chromium browser (`make ui-install`).
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import Page, Route, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"
TOKEN = "screenshot-token-not-a-real-secret"
LAN_HOST = "192.168.1.50"
VIDEO_URL = "https://youtu.be/dQw4w9WgXcQ"
PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLabcdefghijklmnopqrstuvwxyz012345"


def thumbnail(label: str, start: str, end: str, accent: str) -> str:
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="{start}"/><stop offset="1" stop-color="{end}"/>
</linearGradient></defs>
<rect width="640" height="360" fill="url(#g)"/>
<circle cx="520" cy="80" r="150" fill="{accent}" opacity=".22"/>
<circle cx="120" cy="300" r="120" fill="#ffffff" opacity=".10"/>
<path d="M0 280 L180 190 L320 250 L470 150 L640 220" fill="none"
 stroke="#ffffff" stroke-opacity=".32" stroke-width="2"/>
<text x="34" y="58" fill="#ffffff" fill-opacity=".72"
 font-family="monospace" font-size="15" letter-spacing="4">STOW / ARCHIVE</text>
<text x="34" y="118" fill="#ffffff" font-family="sans-serif"
 font-size="40" font-weight="700">{label}</text>
</svg>"""
    return "data:image/svg+xml," + quote(svg, safe="")


THUMBS = [
    thumbnail("Field Notes", "#1f3b35", "#0d1714", "#e05c3e"),
    thumbnail("Slow Radio", "#243249", "#101725", "#e8b44a"),
    thumbnail("Coastal Light", "#3a2b42", "#17101f", "#d96c8a"),
    thumbnail("Studio Visit", "#34301f", "#16140d", "#9fc46b"),
    thumbnail("Night Train", "#1c2c3a", "#0b1218", "#7db4d8"),
]


def free_port() -> int:
    for candidate in (8080, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", candidate))
            except OSError:
                continue
            return int(sock.getsockname()[1])
    raise RuntimeError("no free port")


def wait_for_health(base_url: str) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=1) as response:
                if json.load(response).get("status") == "ok":
                    return
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            time.sleep(0.1)
    raise RuntimeError("Stow did not become healthy.")


TITLES = [
    "Field Notes",
    "Slow Radio",
    "Coastal Light",
    "Studio Visit",
    "Night Train",
]


def improve_resolve(route: Route) -> None:
    response = route.fetch()
    data = response.json()
    if data.get("kind") == "video":
        data["title"] = "Field Notes: The Quiet Coast"
        data["channel"] = "Northbound Studio"
        data["thumbnail"] = THUMBS[0]
    elif data.get("kind") == "playlist":
        data["title"] = "Field Notes — Season One"
        data["channel"] = "Northbound Studio"
        data["thumbnail"] = THUMBS[2]
        for index, entry in enumerate(data.get("entries", [])):
            entry["title"] = TITLES[index % len(TITLES)]
            entry["thumbnail"] = THUMBS[index % len(THUMBS)]
    route.fulfill(
        status=200,
        content_type="application/json",
        body=json.dumps(data),
    )


def improve_settings(route: Route) -> None:
    response = route.fetch()
    data = response.json()
    data["downloads_dir"] = "/Users/daniel/Downloads/Stow"
    route.fulfill(
        status=200,
        content_type="application/json",
        body=json.dumps(data),
    )


def improve_library(route: Route) -> None:
    response = route.fetch()
    data = response.json()
    for entry in data.get("files", []):
        entry["title"] = "Field Notes: The Quiet Coast"
        entry["filename"] = "Field Notes - The Quiet Coast.mp4"
    route.fulfill(
        status=200,
        content_type="application/json",
        body=json.dumps(data),
    )


def improve_pairing(route: Route) -> None:
    response = route.fetch()
    data = response.json()
    data["managed"] = True
    data["candidates"] = ["192.168.1.50", "10.0.0.8"]
    route.fulfill(
        status=200,
        content_type="application/json",
        body=json.dumps(data),
    )


def capture_ready(page: Page) -> None:
    page.evaluate("window.scrollTo(0, 0)")
    page.evaluate("document.activeElement instanceof HTMLElement && document.activeElement.blur()")
    page.add_style_tag(content=".skip-link { visibility: hidden !important; }")


def clear_toasts(page: Page) -> None:
    page.locator("#toast-region").evaluate("el => el.replaceChildren()")


def fetch_video(page: Page) -> None:
    page.locator("#url").fill(VIDEO_URL)
    page.locator("#fetch-button").click()
    page.locator(".video-card .media-title").wait_for()


def capture(page: Page, name: str) -> None:
    path = ASSETS / name
    page.screenshot(path=str(path), full_page=True)
    print(f"wrote {path.relative_to(ROOT)}")


def main() -> int:
    ASSETS.mkdir(parents=True, exist_ok=True)
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="stow-shots-") as temporary:
        env = os.environ.copy()
        env.update(
            {
                "STOW_FAKE": "1",
                "STOW_FAKE_DELAY": "0.02",
                "STOW_DATA_DIR": f"{temporary}/data",
                "STOW_DOWNLOAD_DIR": f"{temporary}/downloads",
                "STOW_TOKEN": TOKEN,
                "STOW_PUBLIC_HOST": LAN_HOST,
                "STOW_LOG_LEVEL": "WARNING",
                "PYTHONUNBUFFERED": "1",
            }
        )
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "stow",
                "serve",
                "--host",
                "0.0.0.0",
                "--port",
                str(port),
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            wait_for_health(base_url)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                context = browser.new_context(
                    viewport={"width": 1440, "height": 1000},
                    device_scale_factor=2,
                    color_scheme="light",
                )
                page = context.new_page()
                page.route("**/api/resolve", improve_resolve)
                page.route("**/api/settings", improve_settings)
                page.route("**/api/library", improve_library)
                page.route("**/api/pairing*", improve_pairing)
                page.goto(f"{base_url}/?token={TOKEN}", wait_until="networkidle")

                # Hero: a library item plus a resolved video ready to download.
                fetch_video(page)
                page.locator(".download-button").click()
                page.get_by_text("Download complete — Field Notes: The Quiet Coast").wait_for(
                    timeout=15_000
                )
                fetch_video(page)
                clear_toasts(page)
                capture_ready(page)
                page.wait_for_timeout(300)
                capture(page, "stow-hero.png")

                # Pairing: QR panel over the dimmed app. Viewport only: the
                # modal backdrop covers the viewport, not the full document.
                page.locator("#pair-button").click()
                page.locator(".pair-qr").wait_for()
                clear_toasts(page)
                capture_ready(page)
                page.wait_for_timeout(300)
                page.screenshot(path=str(ASSETS / "stow-pairing.png"))
                print("wrote docs/assets/stow-pairing.png")
                page.locator("#pair-close").click()

                # Playlist contact sheet with a subset selected.
                page.locator("#url").fill(PLAYLIST_URL)
                page.locator("#fetch-button").click()
                page.locator(".playlist-card").wait_for()
                for index in (0, 2, 4):
                    page.locator(".contact-cell").nth(index).click()
                page.locator(".download-button", has_text="Download 3 videos").wait_for()
                clear_toasts(page)
                capture_ready(page)
                page.wait_for_timeout(300)
                capture(page, "stow-playlist.png")

                # Mobile: the same UI at phone width.
                mobile_context = browser.new_context(
                    viewport={"width": 390, "height": 844},
                    device_scale_factor=2,
                    color_scheme="light",
                )
                mobile = mobile_context.new_page()
                mobile.route("**/api/resolve", improve_resolve)
                mobile.route("**/api/settings", improve_settings)
                mobile.route("**/api/library", improve_library)
                mobile.goto(f"{base_url}/?token={TOKEN}", wait_until="networkidle")
                fetch_video(mobile)
                clear_toasts(mobile)
                capture_ready(mobile)
                mobile.wait_for_timeout(300)
                mobile.screenshot(path=str(ASSETS / "stow-mobile.png"), full_page=True)
                print("wrote docs/assets/stow-mobile.png")
                browser.close()
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
            if process.stdout is not None:
                process.stdout.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
