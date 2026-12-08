# Stow — planning docs

> **Working title:** Stow. Rename before release if you prefer something else.
> **Status:** v0.5.0 in progress; automated gates green. Manual OS/browser QA remains.
> **Last updated:** 2026-12-08

Stow is a **local-first video downloader** that runs on your own computer — in Docker for technical users, or as a standalone app for everyone else. It has a small web UI for single videos and playlists, keeps files on your disk, and sends nothing to a third-party server except the requests needed for the link you paste and the on-demand update check.

The hosted/Vercel route was rejected because it is either unreliable (datacenter IPs, timeouts, bandwidth caps, no persistent disk) or paid. Local-first is free, private, and gives the best chance of YouTube working because it uses the user's own residential connection.

---

## Read in this order

| # | Doc | What it answers |
|---|---|---|
| 01 | [Product brief](01-product-brief.md) | Who it is for, what is in scope, what success looks like |
| 02 | [Architecture](02-architecture.md) | Modules, data flow, job lifecycle, security, configuration |
| 03 | [Design system](03-design-system.md) | Visual direction, palette, type, layout, components, copy |
| 04 | [Packaging & distribution](04-packaging.md) | Docker image, compose, standalone executable, CI/releases |
| 05 | [Testing strategy](05-testing.md) | Unit/integration/UI/Docker tests, fakes, quality gates |
| 06 | [Roadmap](06-roadmap.md) | Milestones, acceptance criteria, rough effort |
| 07 | [Decisions](07-decisions.md) | ADR-style record of the choices and their trade-offs |
| 08 | [API contract](08-api.md) | Endpoints, payloads, errors, status codes |
| 09 | [UI flows](09-ui-flows.md) | Screens, states, wireframes, interactions, copy |
| 10 | [Security review](10-security-review.md) | SSRF, path traversal, token mode, headers, residual risk |
| 11 | [Troubleshooting](11-troubleshooting.md) | Common install, Docker, download, and token problems |
| 12 | [Privacy and terms](12-privacy-and-terms.md) | Data flow, network calls, responsible use |
| 13 | [Release checklist](13-release-checklist.md) | Automated gates, manual QA matrix, release commands |

---

## The plan in one screen

```
Friend's computer
┌─────────────────────────────────────────────────────┐
│  Browser  →  http://127.0.0.1:8080                  │
│                 │                                   │
│                 ▼                                   │
│  Stow (Flask + Jinja + vanilla JS)                  │
│    ├── Resolve service  → yt-dlp metadata           │
│    ├── Job service      → SQLite queue + worker     │
│    ├── Worker thread    → yt-dlp + bundled ffmpeg   │
│    └── Library service  → files on local disk       │
└─────────────────────────────────────────────────────┘
```

- **No accounts, no cloud, no telemetry.**
- **Docker:** `docker compose up -d`, open `localhost:8080`.
- **Standalone:** double-click, browser opens, no Python or Docker needed.
- **Files:** stay on the user's machine; playlists go into a named folder.
- **Quality:** presets for best/1080p/720p/audio plus a custom format field.
- **Playlists:** contact-sheet picker, select all/none, per-item progress.

---

## The stack

| Layer | Choice | Why |
|---|---|---|
| Web | Flask 3 + Jinja + vanilla ES modules | No Node build, tiny bundle, easy to PyInstaller |
| Validation | Pydantic v2 | Clear request schemas and good errors |
| Persistence | SQLite (stdlib `sqlite3`, WAL) | Zero services, survives restarts, easy to test |
| Download engine | `yt-dlp` + `ffmpeg` | Same engine as the CLI; bundled so it just works |
| Serving | Waitress | Production-ish WSGI server, no dev-server warnings |
| Packaging | Docker + PyInstaller | One command for technical users, one double-click for friends |
| Tests | pytest + Playwright + ruff + mypy | Fast core tests, real browser tests, static checks |

**Why not Next.js:** this is a single-user local tool, not a hosted product. Next.js adds a Node runtime, a build step, and ~200 MB to the image/binary for UI that is mostly forms, lists, and polling. A server-rendered Flask UI with small JS modules is easier to test, bundle, and run offline. If the UI later needs a richer SPA, the API is already separated and a static Next.js export can be served alongside it. This is recorded in [ADR-002](07-decisions.md#adr-002-flask--jinja-instead-of-nextjs).

---

## Definition of done (whole project)

- A non-technical friend can go from download to first MP4 without touching a terminal.
- Single videos and playlists both work, including selecting a subset of playlist items.
- Progress, speed, ETA, cancel, retry, and clear errors are visible in the UI.
- Files are organised on disk and can be downloaded/deleted from the library.
- `docker compose up` works on Linux/macOS/Windows with Docker Desktop.
- The standalone build works on Windows (primary), macOS, and Linux.
- No network calls except to the source site/yt-dlp's expected hosts and the on-demand update feeds.
- CI: lint, types, tests, Docker build, and a standalone smoke build are green.
- Core test coverage ≥ 85%; UI has a keyboard and reduced-motion pass.
- The docs in this folder match the shipped behaviour.

---

## How we will use these docs

1. Review and approve the direction.
2. Build milestone by milestone; update the roadmap checkboxes.
3. Add an ADR whenever a decision changes.
4. Keep the API doc and UI flow doc in sync with the code.
5. Treat the testing doc as a contract, not an afterthought.

**Next step:** approve this plan, then scaffold Milestone 1 (foundation, domain logic, tests).
