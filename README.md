# youtube-downloader-webapp

A local-first web UI for the YouTube Playlist CLI downloader.

**Status:** Milestone 5 complete — the Intake Desk UI, playlist contact sheet, live queue, library, copy path, disk warnings, and browser tests work end to end. See [`docs/06-roadmap.md`](docs/06-roadmap.md).

## What it will be

- Paste a YouTube video or playlist link.
- Pick a quality; download with `yt-dlp` + bundled `ffmpeg`.
- Watch progress, cancel, retry.
- Keep files on your own computer; no accounts, no cloud, no telemetry.
- Run it with Docker (`docker compose up -d`) or as a standalone app (double-click).

## Planned stack

- Flask + Jinja + small vanilla ES modules
- SQLite job queue + one worker thread
- `yt-dlp` + `ffmpeg`
- Docker (amd64/arm64) and PyInstaller standalone builds
- pytest, Playwright, ruff, mypy, GitHub Actions

## Docs

| Doc | Contents |
|---|---|
| [Product brief](docs/01-product-brief.md) | Users, scope, success criteria, risks |
| [Architecture](docs/02-architecture.md) | Modules, ports, job lifecycle, security |
| [Design system](docs/03-design-system.md) | Visual direction, tokens, layout, components |
| [Packaging](docs/04-packaging.md) | Docker, standalone, CI, releases |
| [Testing](docs/05-testing.md) | Test pyramid, fakes, quality gates |
| [Roadmap](docs/06-roadmap.md) | Milestones and acceptance criteria |
| [Decisions](docs/07-decisions.md) | ADRs and open questions |
| [API](docs/08-api.md) | Endpoints, schemas, errors |
| [UI flows](docs/09-ui-flows.md) | Screens, states, copy, interactions |

## Run it

```bash
make install
.venv/bin/stow serve
# or, with the deterministic fake engine (no network):
STOW_FAKE=1 .venv/bin/stow serve
```

Then open `http://127.0.0.1:8080`. Paste a video or playlist link, choose a quality,
and download. Files go to the configured downloads folder; job state lives in SQLite.

The API supports resolve, job create/list/cancel/retry/delete, settings, and library
download/remove. The UI is same-origin and uses no build step.

UI tests use Playwright:

```bash
make ui-install   # once: downloads Chromium
make ui
```

Next: Docker packaging and one-click helpers (Milestone 6).
