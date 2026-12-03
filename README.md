# youtube-downloader-webapp

A local-first web UI for the YouTube Playlist CLI downloader.

**Status:** Milestone 8 automated hardening complete — security headers, disk and playlist guards, axe accessibility checks, security/privacy/release docs, and the release checklist are in place. Manual Windows/macOS/browser QA and the `v0.1.0` tag remain. See [`docs/13-release-checklist.md`](docs/13-release-checklist.md).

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
| [Security review](docs/10-security-review.md) | Threat model, controls, residual risks |
| [Troubleshooting](docs/11-troubleshooting.md) | Common install and download problems |
| [Privacy and terms](docs/12-privacy-and-terms.md) | Data flow, network calls, responsible use |
| [Release checklist](docs/13-release-checklist.md) | Quality gates and manual QA matrix |
| [Changelog](CHANGELOG.md) | User-facing changes |

## Run with Docker

Docker is the recommended path for a normal install.

```bash
cp .env.example .env        # optional; edit the port or UID/GID
docker compose up -d --build
```

Open `http://127.0.0.1:8080`. Downloads appear in `./downloads`; the SQLite
database, logs, and download archives live in `./data`.

Double-click helpers are included:

- `start-windows.bat`
- `start-mac.command`
- `start-linux.sh`

The compose port is published on `127.0.0.1` only. To use Stow from another
device on your LAN, change the mapping to `8080:8080` **and** set `STOW_TOKEN`
in `.env` first. The container binds `0.0.0.0` internally only because Docker
needs that to forward the published port.

The container starts briefly as root to fix ownership of the bind-mounted
`data/` and `downloads/` folders, then runs the app as `STOW_UID:STOW_GID`
(`1000:1000` by default). It includes ffmpeg and runs as a non-root process.

Data and downloads survive updates:

```bash
docker compose pull
docker compose up -d
```

If downloads suddenly stop working after YouTube changes something, update
Stow first; it ships a current yt-dlp.

## Run standalone (no Docker)

Download the release archive for your platform, extract it, and double-click
`Stow.exe` (Windows) or `Stow` / `Stow.app` (macOS/Linux). Stow starts on the
first free port in `8080-8090` and opens your browser. No Python or Docker is
required.

Unsigned-build notes:

- **Windows:** SmartScreen → More info → Run anyway.
- **macOS:** right-click `Stow.app` → Open, or run
  `xattr -dr com.apple.quarantine Stow.app`.
- **Linux:** `chmod +x Stow && ./Stow`.

Build a standalone binary locally:

```bash
python -m pip install -e ".[build]"
python scripts/fetch_ffmpeg.py
STOW_BUNDLED_FFMPEG=vendor/ffmpeg pyinstaller --clean --noconfirm stow.spec
python scripts/smoke_standalone.py dist/Stow
```

The GitHub `Standalone` workflow builds Windows x64, macOS arm64/x64, and
Linux x64 archives with ffmpeg included and attaches them to `v*` releases.

## Run locally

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

Next: hardening, accessibility, security review, and the v0.1.0 release checklist (Milestone 8).
