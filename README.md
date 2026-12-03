# youtube-downloader-webapp

A local-first web UI for the YouTube Playlist CLI downloader.

**Status:** Milestone 1 complete — foundation and domain logic. The web UI and download engine are next. See [`docs/06-roadmap.md`](docs/06-roadmap.md).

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

## Next step

Approve the plan, then scaffold Milestone 1: foundation, domain logic, and tests.
