# Changelog

## 0.1.0 — unreleased

The first local-first release.

### Added

- Intake Desk web UI at `http://127.0.0.1:8080`:
  - video and playlist link resolution
  - quality presets and custom yt-dlp selectors
  - playlist contact sheet with subset selection
  - live queue with per-item progress, cancel, retry, and remove
  - library with download, copy path, inline delete, and disk warnings
  - light/dark themes, responsive layout, reduced-motion support, token gate
- Flask JSON API:
  - resolve, job create/list/detail/cancel/retry/delete
  - settings, library list/download/delete
  - consistent error envelope and security headers
- SQLite job queue with a durable worker, progress throttling, crash recovery,
  per-job archives, and file registration.
- yt-dlp adapter with safe error mapping, video/playlist downloads, audio
  extraction, metadata/thumbnail options, and bundled-compatible ffmpeg lookup.
- Docker packaging:
  - Alpine image with ffmpeg, non-root app process, healthcheck, 339 MB
  - Compose with loopback publishing, bind mounts, UID/GID repair, and token note
  - Windows/macOS/Linux one-click helpers
- Standalone packaging:
  - desktop entrypoint with port selection, single-instance detection, browser
    open, rotating logs, and native error dialogs
  - PyInstaller one-file build with bundled ffmpeg and assets
  - Windows/macOS/Linux CI matrix and release artifacts
- Test suite:
  - unit, service, repository, API, worker, adapter, Docker smoke, and
    standalone smoke coverage
  - Playwright flows and axe accessibility scans

### Known limitations

- No cookie upload, so private/members-only and many age-restricted videos fail.
- `STOW_ALLOW_ANY_URL` is reserved; non-YouTube URLs are disabled in v0.1.0.
- Audio output is M4A only.
- Manual QA on real Windows/macOS machines is still required before tagging.
- No auto-update. Update Stow when YouTube changes break downloads.
