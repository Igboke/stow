from __future__ import annotations

import json

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.ui
AXE = Axe()

VIDEO_URL = "https://youtu.be/dQw4w9WgXcQ"
PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLabcdefghijklmnopqrstuvwxyz012345"
LARGE_PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLlarge000000000000000000000000001"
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


def assert_accessible(page: Page) -> None:
    page.wait_for_timeout(350)
    results = AXE.run(page)
    serious = [
        violation
        for violation in results.response["violations"]
        if violation["impact"] in {"serious", "critical"}
    ]
    assert not serious, results.generate_snapshot()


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

    checked_page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    checked_page.locator(".library-copy").click()
    expect(checked_page.get_by_text("Path copied")).to_be_visible()
    copied = checked_page.evaluate("navigator.clipboard.readText()")
    assert copied == str(download)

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
    server = stow_server(0.35)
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
    cancel = checked_page.get_by_role("button", name="Cancel download")
    cancel.click()
    try:
        expect(checked_page.locator(".queue-stamp")).to_have_text("Cancelled", timeout=5_000)
    except AssertionError:
        # A progress poll can replace the row between pointer-down and click.
        if cancel.count() and cancel.is_visible():
            cancel.click()
        expect(checked_page.locator(".queue-stamp")).to_have_text("Cancelled", timeout=10_000)
    expect(
        checked_page.get_by_text("No files yet. Your downloads will appear here.")
    ).to_be_visible()


def test_playlist_subset_downloads_only_selected_items(checked_page: Page, stow_server) -> None:
    server = stow_server(0.05)
    checked_page.goto(server.base_url, wait_until="networkidle")
    checked_page.locator("#url").fill(PLAYLIST_URL)
    checked_page.locator("#fetch-button").click()
    expect(checked_page.locator(".contact-cell")).to_have_count(5)

    checked_page.locator(".contact-cell").nth(0).click()
    checked_page.locator(".contact-cell").nth(2).click()
    expect(checked_page.locator(".download-button")).to_have_text("Download 2 videos")
    checked_page.locator(".download-button").click()

    expect(checked_page.locator(".library-row")).to_have_count(2, timeout=10_000)
    files = sorted(path.name for path in (server.downloads / "A sample playlist").iterdir())
    assert files == [
        "01 - Sample video 1 [sample00001].mp4",
        "02 - Sample video 3 [sample00003].mp4",
    ]


def test_whole_playlist_shows_per_item_queue_progress(checked_page: Page, stow_server) -> None:
    server = stow_server(0.3)
    checked_page.goto(server.base_url, wait_until="networkidle")
    checked_page.locator("#url").fill(PLAYLIST_URL)
    checked_page.locator("#fetch-button").click()
    checked_page.get_by_role("button", name="Select all").click()
    expect(checked_page.locator(".download-button")).to_have_text("Download 5 videos")
    checked_page.locator(".download-button").click()

    expect(checked_page.locator(".queue-sub")).to_contain_text("of 5", timeout=10_000)
    expect(checked_page.locator(".queue-sub")).to_contain_text("Downloading")
    expect(checked_page.locator(".queue-meta")).to_contain_text("%")
    expect(checked_page.locator(".library-row")).to_have_count(5, timeout=20_000)
    assert len(list((server.downloads / "A sample playlist").iterdir())) == 5


def test_large_playlist_show_all(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02)
    checked_page.goto(server.base_url, wait_until="networkidle")
    checked_page.locator("#url").fill(LARGE_PLAYLIST_URL)
    checked_page.locator("#fetch-button").click()

    expect(checked_page.locator(".playlist-card")).to_be_visible()
    expect(checked_page.locator(".contact-cell")).to_have_count(60)
    show_all = checked_page.locator(".show-all")
    expect(show_all).to_have_text("Show all 75 videos")
    show_all.click()
    expect(checked_page.locator(".contact-cell")).to_have_count(75)
    expect(show_all).to_have_text("Show fewer")
    show_all.click()
    expect(checked_page.locator(".contact-cell")).to_have_count(60)


def test_queue_supports_multiple_jobs(checked_page: Page, stow_server) -> None:
    server = stow_server(2.0)
    for title, video_id in (("First video", "aaaaaaaaaaa"), ("Second video", "bbbbbbbbbbb")):
        response = checked_page.request.post(
            f"{server.base_url}/api/jobs",
            data={
                "url": f"https://youtu.be/{video_id}",
                "kind": "video",
                "quality": "best",
                "title": title,
            },
        )
        assert response.ok

    checked_page.goto(server.base_url, wait_until="networkidle")
    expect(checked_page.locator(".queue-row")).to_have_count(2)
    expect(checked_page.locator(".queue-stamp").filter(has_text="Downloading")).to_have_count(1)
    expect(checked_page.locator(".queue-stamp").filter(has_text="Queued")).to_have_count(1)


def test_failed_job_can_be_removed_from_queue(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02)
    response = checked_page.request.post(
        f"{server.base_url}/api/jobs",
        data={
            "url": "https://youtu.be/fail",
            "kind": "video",
            "quality": "best",
            "title": "Broken download",
        },
    )
    assert response.ok

    checked_page.goto(server.base_url, wait_until="networkidle")
    expect(checked_page.locator(".queue-stamp")).to_have_text("Failed", timeout=10_000)

    checked_page.get_by_role("button", name="Retry").click()
    expect(checked_page.get_by_text("Retry queued.")).to_be_visible()
    expect(checked_page.locator(".queue-stamp")).to_have_text("Failed", timeout=10_000)

    checked_page.get_by_role("button", name="Remove").click()
    expect(checked_page.locator(".queue-row")).to_have_count(0)


def test_axe_accessibility_states(checked_page: Page, stow_server) -> None:
    server = stow_server(1.0)
    checked_page.goto(server.base_url, wait_until="networkidle")
    assert_accessible(checked_page)

    checked_page.locator("#url").fill(VIDEO_URL)
    checked_page.locator("#fetch-button").click()
    expect(checked_page.locator(".video-card")).to_be_visible()
    assert_accessible(checked_page)

    checked_page.locator(".download-button").click()
    expect(checked_page.locator(".queue-row")).to_have_count(1)
    expect(checked_page.locator(".queue-stamp")).to_have_text("Downloading", timeout=10_000)
    assert_accessible(checked_page)

    expect(checked_page.locator(".library-row")).to_have_count(1, timeout=15_000)
    assert_accessible(checked_page)

    checked_page.locator("#url").fill(PLAYLIST_URL)
    checked_page.locator("#fetch-button").click()
    expect(checked_page.locator(".playlist-card")).to_be_visible()
    checked_page.get_by_role("button", name="Select all").click()
    assert_accessible(checked_page)


def test_generic_url_copy_when_enabled(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02, allow_any_url=True)
    checked_page.goto(server.base_url, wait_until="networkidle")

    expect(checked_page.locator("#url-label")).to_have_text("Paste a video link")
    expect(checked_page.locator("#url-helper")).to_contain_text("another supported site")
    expect(checked_page.locator("#url")).to_have_attribute(
        "placeholder",
        "https://youtube.com/watch?v=… or another supported site",
    )


def test_update_check_renders_release_links(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02)
    checked_page.route(
        "**/api/updates",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "status": "ok",
                    "checked_at": "2026-12-06T12:00:00Z",
                    "stow": {
                        "current": "0.3.0",
                        "latest": "v0.3.1",
                        "update_available": True,
                        "url": "https://github.com/Igboke/stow/releases/tag/v0.3.1",
                        "error": None,
                    },
                    "ytdlp": {
                        "current": "2026.12.01",
                        "latest": "2026.12.01",
                        "update_available": False,
                        "url": "https://pypi.org/project/yt-dlp/",
                        "error": None,
                    },
                }
            ),
        ),
    )
    checked_page.goto(server.base_url, wait_until="networkidle")
    checked_page.locator("#update-check").click()

    status = checked_page.locator("#update-status")
    expect(status).to_contain_text("Stow v0.3.1 available")
    expect(status).to_contain_text("yt-dlp is up to date")
    expect(status.locator("a")).to_have_attribute(
        "href",
        "https://github.com/Igboke/stow/releases/tag/v0.3.1",
    )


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


def test_settings_toggle_and_cookie_import(checked_page: Page, stow_server, tmp_path) -> None:
    server = stow_server(0.02)
    checked_page.goto(server.base_url, wait_until="networkidle")

    expect(checked_page.locator("#settings-button")).to_be_visible()
    checked_page.locator("#settings-button").click()
    expect(checked_page.locator("#settings-dialog")).to_be_visible()
    expect(checked_page.locator("#settings-title")).to_have_text("Settings")
    expect(checked_page.locator('[data-setting="allow_any_url"]')).not_to_be_checked()
    assert_accessible(checked_page)

    checked_page.locator('[data-setting="allow_any_url"]').check()
    expect(checked_page.locator("[data-sites-status]")).to_have_text("Other sites are on.")
    expect(checked_page.locator("#url-helper")).to_contain_text("another supported site")

    export = tmp_path / "export.txt"
    export.write_text(
        "# Netscape HTTP Cookie File\n.x.com\tTRUE\t/\tTRUE\t1893456000\tauth_token\tui-secret\n",
        encoding="utf-8",
    )
    checked_page.locator("[data-cookie-input]").set_input_files(str(export))
    expect(checked_page.locator("[data-cookies-status]")).to_contain_text("Using cookies.txt")
    expect(checked_page.locator("[data-cookies-stamp]")).to_have_text("On")

    checked_page.locator('[data-action="remove-cookies"]').click()
    expect(checked_page.locator('[data-action="remove-cookies"]')).to_have_text(
        "Confirm: remove cookies"
    )
    checked_page.locator('[data-action="remove-cookies"]').click()
    expect(checked_page.locator("[data-cookies-status]")).to_contain_text("No cookies file")

    checked_page.locator("#settings-close").click()
    expect(checked_page.locator("#settings-dialog")).to_be_hidden()

    checked_page.reload(wait_until="networkidle")
    checked_page.locator("#settings-button").click()
    expect(checked_page.locator('[data-setting="allow_any_url"]')).to_be_checked()


def test_phone_pairing_off_state(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02)
    checked_page.goto(server.base_url, wait_until="networkidle")
    checked_page.locator("#pair-button").click()

    expect(checked_page.locator("#pair-dialog")).to_be_visible()
    expect(checked_page.locator("#pair-title")).to_have_text("Connect your phone")
    expect(checked_page.locator("[data-lede]")).to_have_text("Stow is desktop-only right now.")
    expect(checked_page.locator("[data-command-text]")).to_have_text("stow serve --lan")
    expect(checked_page.get_by_role("button", name="Turn on phone access")).to_be_hidden()
    assert_accessible(checked_page)

    checked_page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    checked_page.get_by_role("button", name="Copy command").click()
    expect(checked_page.get_by_text("Command copied")).to_be_visible()
    checked_page.locator("#pair-close").click()
    expect(checked_page.locator("#pair-dialog")).to_be_hidden()


def test_phone_pairing_shows_a_qr_code(checked_page: Page, stow_server) -> None:
    token = "ui-pairing-token-1234567890"
    server = stow_server(0.02, token=token, lan=True)
    checked_page.goto(f"{server.base_url}/?token={token}", wait_until="networkidle")
    checked_page.locator("#pair-button").click()

    expect(checked_page.locator("#pair-dialog")).to_be_visible()
    expect(checked_page.locator(".pair-qr")).to_be_visible()
    expect(checked_page.locator(".pair-note")).to_contain_text("expires in")
    url_input = checked_page.locator("[data-url]")
    first = url_input.input_value()
    assert first.startswith("http://192.168.1.50:")
    assert "/pair/" in first
    qr_src = checked_page.locator(".pair-qr").get_attribute("src") or ""
    assert qr_src.startswith("data:image/svg+xml")

    checked_page.get_by_role("button", name="New code").click()
    expect(url_input).not_to_have_value(first)
    assert_accessible(checked_page)

    checked_page.set_viewport_size({"width": 375, "height": 800})
    checked_page.wait_for_timeout(100)
    no_horizontal_scroll(checked_page)
    checked_page.locator("#pair-close").click()
    expect(checked_page.locator("#pair-dialog")).to_be_hidden()


def test_low_disk_warning(checked_page: Page, stow_server) -> None:
    server = stow_server(0.02)

    def settings_route(route) -> None:
        response = route.fetch()
        data = response.json()
        data["disk"] = {"free_bytes": 500 * 1024 * 1024, "total_bytes": 10**12}
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(data),
        )

    def library_route(route) -> None:
        response = route.fetch()
        data = response.json()
        data["free_space"] = 500 * 1024 * 1024
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(data),
        )

    checked_page.route("**/api/settings", settings_route)
    checked_page.route("**/api/library", library_route)
    checked_page.goto(server.base_url, wait_until="networkidle")

    expect(checked_page.locator("#disk-warning")).to_be_visible()
    expect(checked_page.locator("#disk-warning")).to_contain_text("500 MB free")
    expect(checked_page.locator("#disk-free")).to_contain_text("500 MB free")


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
