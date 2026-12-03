from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.ui

VIDEO_URL = "https://youtu.be/dQw4w9WgXcQ"
PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLabcdefghijklmnopqrstuvwxyz012345"
AMBIGUOUS_URL = (
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLabcdefghijklmnopqrstuvwxyz012345"
)


@pytest.fixture
def checked_page(page: Page) -> Page:
    errors: list[str] = []

    def on_console(message: object) -> None:
        text = str(getattr(message, "text", message))
        if getattr(message, "type", "") != "error":
            return
        # Expected 400/401 responses are part of the UI error flow. JavaScript
        # errors still count; only the browser's resource log is ignored.
        if "Failed to load resource" in text and any(
            f"status of {status}" in text for status in (400, 401)
        ):
            return
        errors.append(f"console: {text}")

    def on_page_error(error: object) -> None:
        errors.append(f"pageerror: {error}")

    page.on("console", on_console)
    page.on("pageerror", on_page_error)
    yield page
    assert errors == [], f"Browser errors: {errors}"


def no_horizontal_scroll(page: Page) -> None:
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), (
        "The page scrolls horizontally."
    )


def test_idle_page_and_mobile_layout(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02)
    checked_page.set_viewport_size({"width": 1440, "height": 1000})
    checked_page.goto(server.base_url, wait_until="networkidle")

    expect(checked_page.locator("h1")).to_have_text("Paste a link. Keep the file.")
    expect(checked_page.locator("#disk-free")).not_to_have_text("Checking disk…")
    expect(checked_page.get_by_text("Nothing downloading. Paste a link above.")).to_be_visible()
    expect(
        checked_page.get_by_text("No files yet. Your downloads will appear here.")
    ).to_be_visible()
    no_horizontal_scroll(checked_page)

    checked_page.set_viewport_size({"width": 375, "height": 800})
    checked_page.wait_for_timeout(100)
    no_horizontal_scroll(checked_page)


def test_fetch_video_with_keyboard(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02)
    checked_page.goto(server.base_url, wait_until="networkidle")

    checked_page.keyboard.press("/")
    expect(checked_page.locator("#url")).to_be_focused()
    checked_page.locator("#url").fill(VIDEO_URL)
    checked_page.keyboard.press("Enter")

    expect(checked_page.locator(".video-card .media-title")).to_have_text("A sample video")
    expect(checked_page.locator(".media-channel")).to_contain_text("Sample channel")
    expect(checked_page.locator(".quality-select option")).to_have_count(6)
    expect(checked_page.locator(".download-button")).to_have_text("Download video")
    expect(checked_page.locator(".media-title")).to_be_focused()

    checked_page.keyboard.press("Tab")
    expect(checked_page.locator(".quality-select")).to_be_focused()
    checked_page.keyboard.press("ArrowDown")
    expect(checked_page.locator(".quality-select")).to_have_value("1080")
    checked_page.keyboard.press("Tab")
    expect(checked_page.locator(".options-disclosure summary")).to_be_focused()
    checked_page.keyboard.press("Tab")
    expect(checked_page.locator(".download-button")).to_be_focused()
    no_horizontal_scroll(checked_page)


def test_ambiguous_link_toggles_between_video_and_playlist(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02)
    checked_page.goto(server.base_url, wait_until="networkidle")
    checked_page.locator("#url").fill(AMBIGUOUS_URL)
    checked_page.locator("#fetch-button").click()

    expect(checked_page.locator(".mode-toggle")).to_be_visible()
    expect(checked_page.locator(".video-card")).to_be_visible()
    checked_page.locator('.mode-toggle button[data-mode="playlist"]').click()

    expect(checked_page.locator(".playlist-card")).to_be_visible()
    expect(checked_page.locator(".contact-cell")).to_have_count(5)
    expect(checked_page.locator(".playlist-card .mode-toggle")).to_be_visible()
    expect(
        checked_page.locator('.playlist-card .mode-toggle button[data-mode="playlist"]')
    ).to_have_attribute("aria-pressed", "true")
    expect(checked_page.locator(".download-button")).to_be_disabled()

    checked_page.locator(".contact-cell").first.click()
    expect(checked_page.locator(".download-button")).to_have_text("Download video")
    checked_page.locator(".contact-cell:nth-child(3)").click()
    expect(checked_page.locator(".download-button")).to_have_text("Download 2 videos")

    checked_page.locator('.mode-toggle button[data-mode="video"]').click()
    expect(checked_page.locator(".video-card")).to_be_visible()


def test_download_appears_in_library_and_can_be_removed(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02)
    checked_page.goto(server.base_url, wait_until="networkidle")
    checked_page.locator("#url").fill(VIDEO_URL)
    checked_page.locator("#fetch-button").click()
    expect(checked_page.locator(".download-button")).to_be_enabled()
    checked_page.locator(".download-button").click()

    expect(checked_page.get_by_text("Added to queue — A sample video")).to_be_visible()
    expect(checked_page.locator(".queue-row")).to_have_count(1)
    expect(checked_page.get_by_text("Download complete — A sample video")).to_be_visible(
        timeout=10_000
    )
    expect(checked_page.locator(".library-row")).to_have_count(1)
    expect(checked_page.locator(".queue-row")).to_have_count(0)

    download = server.downloads / "A sample video [dQw4w9WgXcQ].mp4"
    assert download.is_file()

    checked_page.locator(".library-remove").click()
    expect(
        checked_page.get_by_text("Remove file? This deletes it from this computer.")
    ).to_be_visible()
    checked_page.locator(".confirm-keep").click()
    expect(
        checked_page.get_by_text("Remove file? This deletes it from this computer.")
    ).to_be_hidden()

    checked_page.locator(".library-remove").click()
    checked_page.locator(".confirm-remove").click()
    expect(
        checked_page.get_by_text("No files yet. Your downloads will appear here.")
    ).to_be_visible()
    assert not download.exists()


def test_cancel_playlist_download(checked_page: Page, stow_server) -> None:
    server = stow_server(0.25)
    checked_page.goto(server.base_url, wait_until="networkidle")
    checked_page.locator("#url").fill(PLAYLIST_URL)
    checked_page.locator("#fetch-button").click()

    expect(checked_page.locator(".playlist-card")).to_be_visible()
    expect(checked_page.locator(".contact-cell")).to_have_count(5)
    expect(checked_page.locator(".playlist-card .mode-toggle")).to_be_hidden()
    checked_page.get_by_role("button", name="Select all").click()
    expect(checked_page.locator(".download-button")).to_have_text("Download 5 videos")
    checked_page.locator(".download-button").click()

    expect(checked_page.locator(".queue-row")).to_have_count(1)
    expect(checked_page.locator(".queue-stamp")).to_have_text("Downloading", timeout=10_000)
    checked_page.get_by_role("button", name="Cancel download").click()
    expect(checked_page.locator(".queue-stamp")).to_have_text("Cancelled", timeout=10_000)
    expect(
        checked_page.get_by_text("No files yet. Your downloads will appear here.")
    ).to_be_visible()


def test_invalid_url_shows_inline_error(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02)
    checked_page.goto(server.base_url, wait_until="networkidle")
    checked_page.locator("#url").fill("https://example.com/video")
    checked_page.locator("#fetch-button").click()

    expect(checked_page.locator("#resolve-error")).to_be_visible()
    expect(checked_page.locator("#resolve-error-message")).to_contain_text("YouTube")
    expect(checked_page.locator("#url")).to_be_focused()
    expect(checked_page.locator("#fetch-button")).to_be_enabled()
    expect(checked_page.locator(".media-card")).to_have_count(0)


def test_token_gate(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02, token="secret-token")
    checked_page.goto(server.base_url, wait_until="networkidle")

    expect(checked_page.locator("#token-gate")).to_be_visible()
    checked_page.locator("#token-input").fill("wrong")
    checked_page.get_by_role("button", name="Unlock Stow").click()
    expect(checked_page.locator("#token-error")).to_be_visible()

    checked_page.locator("#token-input").fill("secret-token")
    checked_page.get_by_role("button", name="Unlock Stow").click()
    expect(checked_page.locator("#token-gate")).to_be_hidden()
    expect(checked_page.locator("h1")).to_be_visible()


def test_theme_toggle_persists(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02)
    checked_page.goto(server.base_url, wait_until="networkidle")
    toggle = checked_page.locator("#theme-toggle")
    expect(toggle).to_have_attribute("aria-pressed", "false")
    toggle.click()
    expect(checked_page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(toggle).to_have_attribute("aria-pressed", "true")

    checked_page.reload(wait_until="networkidle")
    expect(checked_page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(checked_page.locator("#theme-toggle")).to_have_attribute("aria-pressed", "true")
