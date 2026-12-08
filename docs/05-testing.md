# 05 — Testing strategy

## Philosophy

- **Fast tests run on every commit.** No network, no real YouTube, no browser unless the test is explicitly a UI test.
- **The download engine is a port.** Core logic is tested against a fake, not against yt-dlp.
- **Test behaviour, not implementation.** Assert API payloads, state transitions, progress aggregation, and files on disk.
- **One real integration path.** A small number of tests exercise the actual SQLite repository and the yt-dlp adapter's normalisation with recorded fixtures.
- **The UI is tested in a real browser** against a deterministic fake backend.
- **Packaging is tested** with a container smoke test and a standalone launch smoke test.

## Test pyramid

```
                 ┌─────────────────────┐
                 │  Manual QA matrix   │  small, before release
                 ├─────────────────────┤
                 │  Playwright UI      │  ~8–12 flows
                 ├─────────────────────┤
                 │  API integration    │  ~20–30 tests
                 ├─────────────────────┤
                 │  Worker / services  │  ~25–35 tests
                 ├─────────────────────┤
                 │  Domain unit tests  │  ~60–100 tests
                 └─────────────────────┘
```

Coverage target:

- `domain/` and `services/`: **≥ 90%**
- overall application: **≥ 85%**
- `web/` route handlers: covered by API integration and UI flows
- `infra/ytdlp_downloader.py`: covered by fixture-based tests + a manual network smoke script

---

## Fakes and fixtures

### `FakeDownloader`

Implements the `Downloader` protocol with scripted behaviour:

```python
class FakeDownloader:
    def __init__(self, info, events=None, fail_at=None, cancel_after=None): ...
    def resolve(self, url): ...
    def download(self, request, on_progress, is_cancelled): ...
    def version(self):
        return "fake-2026.01.01"
```

Capabilities:

- Return a `VideoInfo` or `PlaylistInfo`.
- Emit a sequence of `ProgressUpdate`s at controlled intervals.
- Copy a tiny sample media file into the output directory on completion.
- Simulate: unsupported URL, private video, bot check, ffmpeg missing, disk full, mid-download failure, cancellation.
- Record the `DownloadRequest` for assertions (quality selector, playlist items, templates).

### `FakeClock` / `FakeDisk`

- Deterministic timestamps for job tests.
- Configurable free space for disk-guard tests.

### Fixtures

```
tests/fixtures/
├── video_info.json          # trimmed yt-dlp extract_info output
├── playlist_info.json       # flat playlist with 5 entries
├── formats.json             # representative formats (progressive, video-only, audio-only)
├── sample.mp4               # ~1 s, generated once by scripts/make_fixture.py
└── cookies.txt              # invalid/empty, for validation tests only
```

- JSON fixtures are sanitised: no cookies, no tokens, no personal data.
- `sample.mp4` is generated with ffmpeg (`testsrc` + `sine`) and committed; it is tiny (< 100 KB).
- `make_fixture.py` documents how to regenerate it.

### `FakeJobRepository` / real SQLite

- Most service tests use the real SQLite repository against a `tmp_path` database. It is fast and catches SQL/migration bugs.
- A small in-memory fake is available for pure service tests where DB behaviour is irrelevant.

---

## Domain unit tests

### URL classification (`domain/urls.py`)

| Case | Expected |
|---|---|
| `https://www.youtube.com/watch?v=abc123` | `VIDEO`, normalized |
| `https://youtu.be/abc123` | `VIDEO`, normalized to watch URL |
| `https://www.youtube.com/shorts/abc123` | `VIDEO` |
| `https://www.youtube.com/playlist?list=PL123` | `PLAYLIST` |
| `https://www.youtube.com/watch?v=abc&list=PL123` | `AMBIGUOUS` (both) |
| `https://music.youtube.com/watch?v=abc` | `VIDEO` |
| `https://www.youtube.com/watch?v=abc&t=42s` | `VIDEO`, timestamp preserved or normalized |
| `ftp://youtube.com/...` | rejected |
| `https://youtube.com@evil.com/...` | rejected (credentials/host confusion) |
| `https://127.0.0.1/...` | rejected |
| `https://youtube.com.evil.com/...` | rejected |
| `https://www.youtube.com:8443/...` | rejected (non-standard port) |
| `https://vimeo.com/123` (default) | rejected |
| `https://vimeo.com/123` (`STOW_ALLOW_ANY_URL=1`) | `UNKNOWN`, engine decides video/playlist |
| `https://localhost/...`, `https://10.0.0.5/...`, `.local` | rejected even when enabled |
| host resolving to a private address | rejected even when enabled |
| empty / whitespace / non-string | rejected with a clear error |

Also test Unicode/IDN homographs, uppercase hosts, trailing dots, and URLs with fragments.

### Update checks (`services/updates.py`)

- Numeric comparison handles `v0.3.0`, `0.3.0`, and date versions.
- GitHub/PyPI payloads are reduced to safe version fields and links.
- One provider failing returns `partial`; both failing returns `unavailable`.
- The API endpoint never makes a request until called.

### Format presets (`domain/formats.py`)

- `BEST` → `bestvideo+bestaudio/best`
- `1080` → `bestvideo[height<=1080]+bestaudio/best[height<=1080]/best`
- `720`, `480` similarly, each ending in `/best` so generic sites without height metadata still select a format.
- `AUDIO` → `bestaudio/best` + `FFmpegExtractAudio` (`m4a`).
- `CUSTOM` requires a non-empty, validated selector.
- Reject selectors containing shell metacharacters, newlines, or option-like prefixes.
- Size estimate sums video + audio when both are present; marks approximate when only `filesize_approx` exists.
- Preset availability: a 720p-only video does not offer a misleading “1080p” as guaranteed; the selector falls back and the UI notes “up to 1080p”.

### Progress aggregation (`domain/progress.py`)

- Single video: 0 → 100, indeterminate when total is unknown.
- Playlist item 1 of 5 at 50% → overall 10%.
- Item 3 of 5 at 100% → overall 60%.
- Missing index/total → indeterminate, never 100% early.
- Mixed known/unknown sizes don’t crash; progress stays monotonic (never goes backwards).
- Cancellation mid-item leaves overall at the last known value.

### Paths and filenames (`infra/file_store.py`)

- Reject `../`, absolute paths, drive letters, UNC paths, NUL bytes.
- Symlink escape is rejected after `resolve()`.
- Windows reserved names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`, `LPT1`) are safe.
- Long titles are trimmed; extension preserved.
- Non-ASCII titles work; emoji do not break the path.
- A file must be under the downloads root after resolution.

### Job state machine (`domain/models.py`)

- Legal transitions: queued→running→completed/failed/cancelled; failed→queued on retry.
- Illegal: completed→running, cancelled→completed, queued→completed.
- Retry clears error/progress and keeps the ID.
- Cancel on queued is immediate; cancel on running is cooperative.
- Timestamps are UTC and monotonic per transition.

---

## Service and worker tests

### `JobService`

- Create job validates URL, quality, custom format, playlist items.
- Duplicate active jobs are allowed but flagged (future UI warning).
- List returns newest first, with a limit.
- Retry resets the correct fields.
- Cancel sets the flag / transitions correctly.

### `Worker`

- Claims the oldest queued job exactly once.
- Runs the fake downloader and records progress updates.
- Writes progress to the DB at most 4×/second (use a fake clock).
- On success, registers files and marks completed.
- On failure, marks failed with the mapped error code and keeps partial files.
- On cancellation, marks cancelled and does not register a file.
- On startup, `reset_interrupted()` marks running jobs failed with `interrupted`.
- Two `claim_next()` calls return different jobs (atomic claim).
- Worker shutdown joins cleanly; an in-flight job is cancelled or marked interrupted.

### `LibraryService`

- Lists files with refreshed size/mtime.
- Refuses to download a record whose file is missing.
- Delete removes the file, the DB row, and prunes an empty playlist folder.
- Delete refuses paths outside the root.
- Disk warning threshold.

### `ResolveService`

- Video fixture → normalized `VideoInfo` with presets.
- Playlist fixture → entries, count, duration, truncated flag.
- Flat playlist does not resolve every entry (assert one extract call).
- Ambiguous URL returns both `video` and `playlist` options.
- yt-dlp errors map to domain errors with user-safe messages.
- `STOW_COOKIES_FILE` is passed to both resolve and download as a temp snapshot;
  the source export is byte-identical afterwards; POSIX snapshots are `0600`; a
  read-only source still works; a missing file falls back to no `cookiefile`.
- `cookies.txt` in the data directory is picked up automatically, including a
  file imported after startup; `STOW_COOKIES_FILE` overrides it; a missing
  explicit path warns and falls back instead of aborting startup.
- `PATCH /api/settings` updates `allow_any_url` at request time, persists the
  choice, and rejects loopback-only violations.
- Cookie import validates Netscape rows, caps the file size, writes `0600`, is
  loopback-only, and never echoes file contents. Explicit `STOW_COOKIES_FILE`
  sources are reported as unmanaged and cannot be replaced or deleted.

---

## API integration tests

Use `create_app(config, downloader=FakeDownloader(...))` and Flask's test client.

| Endpoint | Assertions |
|---|---|
| `GET /api/health` | 200, version, ytdlp, ffmpeg, worker, disk |
| `POST /api/resolve` | 200 video/playlist shapes; 400 invalid URL; 422 bad payload |
| `POST /api/jobs` | 202 with job; 400 invalid quality; 404-ish unsupported URL |
| `GET /api/jobs` | list, limit, ordering |
| `GET /api/jobs/:id` | 200 progress; 404 unknown |
| `POST /api/jobs/:id/cancel` | 202, status transitions; 409 if already done |
| `POST /api/jobs/:id/retry` | 202, failed→queued; 409 if not failed |
| `GET /api/library` | list with sizes |
| `GET /api/library/:id/file` | 200 attachment, correct headers; 404 missing; 400 traversal |
| `DELETE /api/library/:id` | 204, file gone; 404 unknown |
| `GET /api/pairing` | status shapes: off/on, QR data URI, candidates, expiry, `no-store` |
| `POST /api/pairing/code` | rotates the code; old QR fails |
| `POST /api/pairing/enable` / `disable` | desktop rebind, cookie set/cleared; remote clients 409 |
| `POST /api/pairing/disconnect` | clears cookie; paired phone loses API access |
| `GET /pair/<code>` | 303 + cookie, single-use 410, disabled 410 |

Cross-cutting:

- JSON error envelope is consistent: `{"error": {"code", "message", "hint?"}}`.
- Unknown routes return JSON for `/api/*` and HTML for the app.
- `Content-Type` is `application/json; charset=utf-8`.
- Oversized payloads rejected (max URL length, max playlist items).
- Token mode: missing/wrong token → 401; correct header/query/cookie → 200.
- Pairing codes are single-use, expire, and are compared in constant time.
- Non-loopback bind without token refuses to start (config test).
- CORS headers absent by default.

---

## UI tests (Playwright)

Run the app with `STOW_FAKE=1`, which uses `FakeDownloader` and a temp data/download dir.

Flows:

1. **Idle:** page loads, intake focused? (No autofocus on mobile; assert visible.)
2. **Fetch video:** enter URL, click Fetch, see title/channel/duration/quality.
3. **Fetch playlist:** see contact sheet, count, select all/none, select two, CTA says “Download 2 videos”.
4. **Download:** start job, see progress, wait for completion, see file in library.
5. **Cancel:** start a slow fake job, cancel, see “Cancelled”, no file in library.
6. **Failure/retry:** fake failure, see error, click Retry, see success.
7. **Library:** download file, delete with inline confirmation, empty state.
8. **Invalid URL:** inline error, focus returns to input.
9. **Keyboard:** Tab through intake, playlist checkboxes, quality, CTA; Space toggles; Esc blurs/clears.
10. **Dark mode:** toggle, reload, preference persists.
11. **Responsive:** 375px viewport, no horizontal scroll, contact sheet 2 columns.
12. **Accessibility:** `axe-core` scan on idle/resolved/queue/library/pairing
    states; no serious violations.
13. **Phone pairing:** off state command/enable copy; enabled state renders QR,
    address, expiry, **New code**; dialog fits 375 px; **Copy** works.
14. **Phone client:** a request from a non-loopback address hides the Phone
    button and the host-only toggle controls.

Determinism:

- Fake progress uses short timers (e.g., 50ms per tick).
- Fixed fixture titles and durations.
- No external images: thumbnails are local fixture images or inline placeholders.

---

## Packaging tests

### Docker

- Build `linux/amd64`.
- Run with a temp volume, `STOW_FAKE=1`.
- Wait for health, `GET /` returns 200, `/api/health` returns ffmpeg true.
- Create a fake job, poll to completion, assert the file appears in the mounted downloads dir.
- Assert the process runs as non-root (`id -u` ≠ 0).
- Assert the image size budget (fail if > 400 MB; warn at 350 MB).
- `docker compose config` validates.

### Standalone

- Build on each OS in CI.
- Launch with `STOW_FAKE=1`, `STOW_PORT=0`? (Use a random free port env for tests.)
- Wait for health, fetch `/`, exit cleanly.
- Assert the binary starts without Python installed (CI runner has Python, so this is a best-effort check; a container without Python is a stronger check for Linux).
- Check bundled `ffmpeg -version` through `/api/health`.
- Check the artifact contains `THIRD_PARTY_NOTICES.md` and `SHA256SUMS`.

---

## Quality gates

| Gate | Tool | When |
|---|---|---|
| Formatting | `ruff format --check` | Every push/PR |
| Lint | `ruff check` | Every push/PR |
| Types | `mypy src` (strict-ish) | Every push/PR |
| Unit/integration | `pytest` | Every push/PR |
| Coverage | `pytest --cov`, fail under 85% | Every push/PR |
| UI | Playwright (Chromium) | PR + main |
| Accessibility | `axe-core` in Playwright | PR + main |
| Docker build + smoke | `docker build`, health check | main + tags |
| Standalone build | GitHub Actions matrix | tags + manual |
| Dependency audit | `pip-audit` | Weekly + PR |
| Secret scan | `gitleaks` or GitHub secret scanning | PR |

Suggested `pyproject.toml`:

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q --strict-markers"
markers = ["network: requires real network access"]
filterwarnings = ["error"]

[tool.coverage.run]
source = ["stow"]
branch = true

[tool.coverage.report]
fail_under = 85
show_missing = true
exclude_lines = ["pragma: no cover", "if TYPE_CHECKING:"]

[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "SIM", "S", "RUF"]

[tool.mypy]
python_version = "3.12"
strict = true
warn_unused_ignores = true
```

---

## Network tests (opt-in)

- Marked `@pytest.mark.network`; skipped by default.
- A maintainer-only script `scripts/smoke_network.py` downloads a short, known video and a 2-item playlist.
- Never run in CI: YouTube is flaky, may bot-check CI IPs, and tests should not depend on third-party availability.
- Record the yt-dlp version and result manually in the release checklist.

---

## Manual QA matrix

Before a release:

| Area | Check |
|---|---|
| OS | Windows 11, macOS (arm64), Ubuntu 22.04 |
| Browser | Chrome/Edge, Firefox, Safari |
| Install | Fresh standalone run; fresh `docker compose up` |
| Single | 1080p, 720p, audio-only, custom format |
| Playlist | 5 items, subset, select all, long title, non-ASCII |
| Progress | Speed/ETA plausible; cancel; app closed mid-download; retry |
| Library | Download again, delete, empty state, disk warning |
| Errors | Invalid URL, private video, bot check (if reproducible), disk full |
| UI | Keyboard-only pass, 200% zoom, reduced motion, dark mode |
| Ports | 8080 busy → fallback; custom `STOW_PORT` |
| Security | Non-loopback bind without token refuses; token works; path traversal rejected |
| Phone | QR pair on iPhone + Android; expiry/reuse; firewall; toggle off revokes; restart persistence |
| Packaging | Image size, binary size, checksums, notices |

---

## What we deliberately do not test

- YouTube's actual HTML/JS or signature logic (yt-dlp's job).
- Every yt-dlp option (only the ones Stow sets).
- Pixel-perfect screenshots (brittle; we test structure and behaviour).
- Real network downloads in CI.
- Windows code signing / macOS notarization (documented as a release limitation).

---

## Definition of done for tests

- `pytest` passes locally with no network.
- Coverage gate met.
- UI flows pass in Chromium; a manual Safari/Firefox pass before release.
- Docker smoke test passes on amd64; arm64 build is verified on a real arm64 machine or CI emulation.
- A new contributor can run `make test` and understand failures without reading the whole codebase.
