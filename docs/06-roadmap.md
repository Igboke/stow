# 06 — Roadmap

Effort is relative: **S** = a focused session, **M** = a day or two, **L** = several days. The order is dependency-driven; each milestone ends with a runnable app and tests.

---

## M0 — Plan and docs

**Status:** done (this folder).

**Deliverables**

- Product brief, architecture, design system, packaging, testing, API, UI flows, decisions.

**Acceptance**

- Direction approved; open questions resolved or explicitly deferred.

---

## M1 — Foundation and domain

**Status:** done.

**Effort:** S–M

**Deliverables**

- `pyproject.toml`, `src/` layout, `uv` setup, `Makefile`.
- `config.py` with platform data/download dirs and env overrides.
- Logging setup.
- Domain models/enums/errors.
- `domain/urls.py`: classify, validate, normalize YouTube URLs.
- `domain/formats.py`: quality presets → yt-dlp selectors, custom validation, size estimate.
- `domain/progress.py`: playlist-aware aggregation.
- Unit tests for all of the above.
- `scripts/make_fixture.py` and sample media fixture.

**Acceptance**

- `pytest` green with no network.
- `ruff` and `mypy` clean.
- URL matrix and format matrix covered by tests.
- `python -m stow --version` works.

---

## M2 — Resolve

**Status:** done.

**Effort:** M

**Deliverables**

- `ports/downloader.py`.
- `infra/ytdlp_downloader.py` resolve path only.
- `services/resolve.py` normalization.
- Fixture-based adapter tests (video, playlist, ambiguous, errors).
- `POST /api/resolve` with Pydantic schemas and the error envelope.
- `FakeDownloader` with video/playlist fixtures.
- API integration tests.

**Acceptance**

- Resolve a video and a playlist against fixtures; no raw yt-dlp dict escapes the service.
- Error mapping covers unsupported, private, unavailable, bot check, forbidden.
- `POST /api/resolve` returns 200/400/422 correctly.

---

## M3 — Jobs and worker

**Status:** done.

**Effort:** M–L

**Deliverables**

- SQLite migrations and repositories.
- `services/jobs.py` state machine, enqueue, cancel, retry.
- `services/worker.py` with progress bridge, cancellation, crash recovery.
- `infra/ytdlp_downloader.py` download path, progress hooks, postprocessor hooks.
- File registration and library repository.
- `POST /api/jobs`, `GET /api/jobs`, `GET /api/jobs/:id`, cancel/retry.
- Tests: state machine, worker success/failure/cancel/interrupt, DB, API.

**Acceptance**

- A fake job runs queued → running → completed and registers a file.
- Cancel takes effect mid-download and leaves no registered file.
- App restart marks a running job interrupted; retry works.
- Progress persists at ≤ 4 writes/second.
- No network in tests.

---

## M4 — UI shell and video flow

**Status:** done.

**Effort:** L

**Deliverables**

- Base template, tokens, fonts, CSS, JS modules.
- Header, intake, media card, quality picker, options disclosure.
- Fetch states: idle, loading, error, resolved video.
- Start download, progress card, cancel.
- Light/dark, reduced motion, focus states.
- Playwright setup with `STOW_FAKE=1`.
- UI tests: idle, fetch video, download, cancel, invalid URL, keyboard, dark mode.

**Acceptance**

- A user can paste a video URL, pick a quality, download it, and see it in the library.
- 375px and 1440px layouts work without horizontal scroll.
- Keyboard-only flow works.
- No console errors.

---

## M5 — Playlist, queue, library

**Status:** done.

**Effort:** L

**Deliverables**

- Playlist contact sheet, select all/none, subset selection, CTA count.
- Queue list with multiple jobs, statuses, retry/remove.
- Library list, download again, delete confirmation, copy path, disk warning.
- Empty states and error states for each section.
- UI tests for playlist selection, subset download, queue, library delete.

**Acceptance**

- A 5-item playlist can be fetched, subset-selected, queued, and completed.
- The queue shows “3 of 5” and per-item progress.
- Library delete removes the file and updates the empty state.
- Large playlist (60+) renders without jank; “Show all” works.

---

## M6 — Docker packaging

**Status:** done.

**Effort:** M

**Deliverables**

- Dockerfile (non-root, ffmpeg, healthcheck, volumes).
- `docker-compose.yml` with loopback publishing and UID/GID override.
- `start-windows.bat`, `start-mac.command`, `start-linux.sh`.
- `.dockerignore`, `.env.example`.
- GitHub Actions: build amd64/arm64, push to GHCR on tags, smoke test.
- README Docker section.

**Acceptance**

- `docker compose up -d` on a clean Docker Desktop install serves the UI.
- Downloads appear in `./downloads` on the host.
- Container runs as non-root; healthcheck passes.
- Image < 400 MB.
- `docker compose pull && up -d` preserves data and downloads.

---

## M7 — Standalone build

**Status:** implementation complete. Linux x64 was smoke-tested locally; Windows
x64 and macOS arm64/x64 builds are produced by the `Standalone` GitHub workflow.

**Effort:** L

**Deliverables**

- `src/stow/desktop.py`: port selection, single instance, browser open, logging.
- PyInstaller spec; bundled ffmpeg; templates/static/fonts.
- Windows/macOS/Linux build matrix in GitHub Actions.
- Release artifacts with README, notices, SHA256SUMS.
- First-run error dialogs (port, permissions, ffmpeg).
- README standalone section with SmartScreen/Gatekeeper notes.

**Acceptance**

- Windows 11: double-click starts the app and opens the browser; download/merge works.
- macOS arm64: same, with documented Gatekeeper workaround.
- Linux x64: same.
- No Python installation required.
- Binary size < 250 MB compressed.

---

## M8 — Hardening and release

**Status:** automated hardening complete. Manual OS/browser QA remains.
Age-restricted content is supported through an opt-in cookie file (ADR-014),
not an upload UI.

**Effort:** M

**Deliverables**

- Opt-in cookie file for age-restricted/private content (ADR-014).
- Disk guard, large-playlist guard, long-path tests.
- Accessibility pass (axe + manual).
- Security review: SSRF, path traversal, token mode, non-loopback refusal.
- Performance pass: page load, resolve, 100-item playlist.
- Docs: README, troubleshooting, privacy, ToS note, third-party notices.
- Release checklist and v0.1.0 tag.

**Acceptance**

- All quality gates green.
- Manual QA matrix signed off on Windows/macOS/Linux.
- A non-technical tester completes the first-run flow without help.
- No telemetry; network calls limited to YouTube/yt-dlp hosts.

---

## M9 — Phone access (v0.2)

**Status:** done.

**Effort:** M

**Deliverables**

- Single-use pairing codes with a 10-minute TTL and QR SVG rendering.
- `HttpOnly`/`SameSite=Lax` token cookie accepted by the API guard.
- Live `0.0.0.0` ↔ loopback rebind in the standalone app, with rollback.
- Persisted phone-access choice; explicit `STOW_HOST`/`STOW_TOKEN` wins.
- LAN address detection, `STOW_PUBLIC_HOST`, and a network picker.
- Phone panel, `/pair/<code>` landing page, and troubleshooting copy.
- `stow serve --lan`; Docker LAN instructions.
- Pairing, desktop-runtime, config, CLI, and Playwright/axe tests.

**Acceptance**

- A phone scans the QR and lands in Stow with no typing.
- Turning access off revokes paired phones and returns to loopback.
- Unit, browser, and accessibility gates stay green.

**Deferred:** Tailscale/HTTPS remote access, real-device QA on Windows and macOS.

---

## M10 — Optional follow-ups

Pick based on real feedback, not speculation:

- Subtitle download/embedding.
- Audio codec choice (MP3/Opus/FLAC).
- Thumbnail/metadata defaults.
- Drag-and-drop multiple URLs.
- Tailscale/HTTPS remote access for phone pairing.
- Cookie management UI (deliberately not planned; see ADR-014).
- AppImage / Homebrew tap / winget manifest.
- Code signing (Windows/macOS).

---

## M11 — Other sites and update checks (v0.3)

**Status:** done.

**Deliverables**

- Opt-in `STOW_ALLOW_ANY_URL=1` for public yt-dlp sites.
- Generic URL classification, engine-side video/playlist detection, and
  private/loopback/link-local rejection with a DNS preflight.
- On-demand `GET /api/updates` for Stow GitHub releases and yt-dlp PyPI
  releases, with per-provider failure handling.
- Footer **Check for updates** action and release links; no auto-install.
- UI copy switches between YouTube-only and generic intake.
- Tests and docs for both paths.

**Acceptance**

- Default behavior stays YouTube-only.
- Generic URLs resolve and download through the same queue.
- Update checks make no request until clicked and never install anything.

---

## Release checklist (v0.4.0)

- [ ] Version bumped in `pyproject.toml` and `__init__.py`.
- [ ] Changelog written (user-facing first).
- [ ] `ruff`, `mypy`, `pytest` green; coverage ≥ 85%.
- [ ] Playwright + axe green.
- [ ] Docker amd64/arm64 built; smoke test passed.
- [ ] Standalone artifacts built for Windows/macOS/Linux.
- [ ] Checksums published.
- [ ] README first-run tested on a clean Windows VM (or a friend’s machine).
- [ ] Third-party notices included.
- [ ] No secrets, no debug flags, no `STOW_FAKE` default.
- [x] Tag `v0.4.0`; GitHub Release published; GHCR image tagged.
