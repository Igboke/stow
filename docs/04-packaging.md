# 04 — Packaging & distribution

## Two first-class ways to run Stow

| Path | For | Effort | Result |
|---|---|---|---|
| **Docker image + compose** | Owner, technical friends, home servers | One command | `http://127.0.0.1:8080` |
| **Standalone executable** | The non-technical friend | Double-click | Browser opens to Stow |

Both run the exact same application code. The only differences are the entrypoint, data directories, and how ffmpeg is found.

A third, optional path (`pipx`/`uvx` from PyPI) is useful for developers but is not required for the friend.

---

## Docker

### Image design

- Base: `python:3.12-slim` (Debian).
- Install `ffmpeg` and `ca-certificates` from apt in the runtime stage.
- Install Python dependencies into a virtualenv in a builder stage; copy the venv into runtime to keep the image lean.
- Create a non-root user with **UID/GID 1000** (matches the common desktop user; override in compose if needed).
- Data: `/data` (SQLite, archives, logs, future cookies).
- Downloads: `/downloads`.
- Bind `0.0.0.0:8080` **inside** the container; publish only to `127.0.0.1` on the host by default.
- `HEALTHCHECK` hits `/api/health`.
- Labels: source, version, licenses.
- Target size: **< 400 MB**.
- Multi-arch: `linux/amd64`, `linux/arm64` (Apple Silicon, Raspberry Pi 4/5 64-bit).

### Dockerfile sketch

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.12-slim AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY requirements.txt .
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PATH="/opt/venv/bin:$PATH" \
    STOW_HOST=0.0.0.0 \
    STOW_PORT=8080 \
    STOW_DATA_DIR=/data \
    STOW_DOWNLOAD_DIR=/downloads
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 1000 --create-home --shell /usr/sbin/nologin stow \
 && mkdir -p /data /downloads \
 && chown -R stow:stow /data /downloads
COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY src ./src
COPY pyproject.toml README.md ./
USER stow
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=3)"
CMD ["python", "-m", "stow"]
```

> The exact install line will be finalised when `pyproject.toml` exists. The important constraints: non-root, ffmpeg in the image, `/data` + `/downloads` volumes, healthcheck.

### docker-compose.yml

```yaml
services:
  stow:
    image: ghcr.io/OWNER/stow:latest
    # build: .
    container_name: stow
    ports:
      - "127.0.0.1:8080:8080"
    volumes:
      - ./downloads:/downloads
      - ./data:/data
    environment:
      TZ: ${TZ:-UTC}
      STOW_MAX_JOBS: "1"
    user: "${STOW_UID:-1000}:${STOW_GID:-1000}"
    restart: unless-stopped
    security_opt:
      - no-new-privileges:true
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=3)"]
      interval: 30s
      timeout: 5s
      retries: 3
```

Notes:

- `127.0.0.1:8080:8080` means **only this computer** can reach it. For LAN/phone access, change to `8080:8080` **and** set `STOW_TOKEN` (the app refuses a non-loopback bind without a token).
- On Linux, if the host UID is not 1000, set `STOW_UID`/`STOW_GID` or the container may not be able to write the bind mounts.
- On Windows/macOS with Docker Desktop, ownership is handled by the VM; the defaults work.

### One-click helpers

Ship these next to `docker-compose.yml`:

| File | Behaviour |
|---|---|
| `start-windows.bat` | Checks `docker --version`; if missing, opens Docker Desktop download page; else `docker compose up -d` and opens `http://127.0.0.1:8080` |
| `start-mac.command` | Same, using `open` |
| `start-linux.sh` | Same, using `xdg-open` |

The scripts should be idempotent: if Stow is already running, just open the browser.

### Update story

```bash
docker compose pull
docker compose up -d
```

- `downloads/` and `data/` survive updates.
- yt-dlp is baked into the image. Ship a new image when YouTube breaks (expect this every few weeks/months).
- Tags: `latest`, `0.1.0`, `sha-<short>`, optional `nightly` with the latest yt-dlp.
- README: “If a download suddenly fails after working before, update Stow first.”

### GHCR + CI

- GitHub Actions builds and pushes to `ghcr.io/OWNER/stow`.
- Trigger: tags `v*` and manual dispatch; PRs build without pushing.
- `docker/build-push-action` with `platforms: linux/amd64,linux/arm64`, `provenance: true`, `sbom: true`.
- Cache: GitHub Actions cache (`type=gha`).
- Smoke test in CI: build amd64, run container, wait for health, hit `/api/health`.

### Docker caveats

- Docker Desktop on Windows requires WSL2 and ~1 GB of installation; this is the “too much” case that the standalone build covers.
- Port 8080 may be used by something else; document `STOW_PORT` and compose mapping.
- Binding `0.0.0.0` inside the container is required for the host to reach it; publishing only to loopback keeps it private.
- Do not add `network_mode: host`; it breaks the security model and cross-platform support.

---

## Standalone executable

### Goals

- No Python, Docker, or terminal required.
- Double-click → local server starts → browser opens.
- Bundled ffmpeg, so merging works out of the box.
- Data and downloads in predictable user folders.
- Clean shutdown when the window/process is closed.

### Implementation

- Entry point: `src/stow/desktop.py`.
- PyInstaller `--onefile` (friendlier distribution) or `--onedir` (faster startup, easier debugging). Start with `--onefile`; measure startup; switch to `--onedir` if cold start > 5 s.
- Bundle:
  - `web/templates`, `web/static`, fonts.
  - `yt_dlp` and its data files (`--collect-all yt_dlp`).
  - A platform ffmpeg binary (`--add-binary`).
  - `certifi` CA bundle.
- Startup:
  1. Resolve data/download dirs (`platformdirs`).
  2. Pick a port in `8080–8090` that is free.
  3. Start Waitress in a background thread.
  4. Wait for `/api/health`.
  5. Open the default browser.
  6. Keep the main thread alive; handle Ctrl+C / window close.
- Single instance:
  - If a port in range responds to `/api/health` with `app: stow`, open that URL instead of starting a second server.
  - If all ports are occupied by other apps, show a dialog with the error.
- Logs: `data/stow.log`, rotating 1 MB × 3. On Windows, build with `--noconsole` and surface fatal errors via a native message box (`ctypes.windll.user32.MessageBoxW`); on other platforms, print to stderr and write the log. This avoids adding Tcl/Tk to the bundle.
- macOS: `--windowed` produces a `.app`; unsigned builds trigger Gatekeeper. README: right-click → Open, or `xattr -dr com.apple.quarantine Stow.app`.
- Windows: SmartScreen may warn. README: More info → Run anyway. Publish SHA256.
- Linux: AppImage is a later option; start with a tar.gz containing the binary + README.

### Data locations

| OS | Data | Downloads |
|---|---|---|
| Windows | `%LOCALAPPDATA%\Stow` | `%USERPROFILE%\Downloads\Stow` |
| macOS | `~/Library/Application Support/Stow` | `~/Downloads/Stow` |
| Linux | `~/.local/share/stow` | `~/Downloads/Stow` |

Override with `STOW_DATA_DIR` / `STOW_DOWNLOAD_DIR`. The UI shows the active paths in the library footer.

### ffmpeg bundling

Download static builds in CI from a pinned source and verify checksums:

| OS | Source | Notes |
|---|---|---|
| Windows x64 | gyan.dev “release essentials” | Common, GPL build |
| macOS arm64/x64 | evermeet.cx or osxexperts | Separate arch builds |
| Linux x64 | johnvansickle static builds | GPL build |

- Pin the version and SHA256 in the workflow.
- Include `THIRD_PARTY_NOTICES.md` with ffmpeg's license and source URL.
- If a static build is unavailable for an arch, fail the build rather than shipping without merge support.

### Build matrix

| Runner | Artifact |
|---|---|
| `windows-latest` | `Stow-<version>-windows-x64.zip` |
| `macos-14` | `Stow-<version>-macos-arm64.zip` |
| `macos-13` | `Stow-<version>-macos-x64.zip` |
| `ubuntu-22.04` | `Stow-<version>-linux-x64.tar.gz` |
| `ubuntu-22.04-arm` (optional) | `Stow-<version>-linux-arm64.tar.gz` |

Each artifact ships with:

- The executable/app.
- `README.txt` (run + SmartScreen/Gatekeeper notes).
- `THIRD_PARTY_NOTICES.md`.
- `SHA256SUMS`.

### Release workflow

- Trigger: tag `v*`.
- Build all matrix entries.
- Run a smoke test: launch with `STOW_FAKE=1`, wait for health, fetch `/`, exit.
- Create a GitHub Release with artifacts and checksums.
- Keep the previous release available; no auto-update in v1.

### Why not auto-update?

- Auto-update adds signing, network, and trust complexity.
- yt-dlp breakage is the main reason to update; a clear “Update Stow” link and a new release are enough for a small trusted group.
- Data and downloads are independent of the app binary, so replacing the app is safe.

---

## Optional: PyPI / uvx

For technical users who already have Python 3.12:

```bash
uvx stow-video
# or
pipx install stow-video
stow
```

- Requires `ffmpeg` on `PATH`; if missing, print a clear message and the install link.
- Package name must be checked for availability before publishing (working name `stow-video`).
- This path is a convenience, not the primary distribution.

---

## First-run experience

### Standalone (friend)

1. Download the zip for their OS.
2. Extract; double-click `Stow` (Windows may show SmartScreen → More info → Run anyway).
3. Browser opens to `http://127.0.0.1:8080`.
4. Paste a link; the output folder is shown in the library footer.
5. Files appear in `Downloads/Stow`.

No account, no setup wizard, no terminal.

### Docker (owner)

1. Install Docker Desktop (or use an existing Docker host).
2. Put `docker-compose.yml` in a folder.
3. `docker compose up -d`.
4. Open `http://127.0.0.1:8080`.
5. `./downloads` on the host contains the files.

### Failure modes to handle in the first-run UI

- Port already in use → try the next port, show the actual URL.
- ffmpeg missing → health banner: “Video merging is unavailable. Reinstall Stow.”
- Data dir not writable → dialog with the path and permissions hint.
- Browser fails to open → print/show the URL.
- Disk nearly full → warning before the first download.

---

## Uninstall

- Standalone: delete the app; optionally delete the data dir and `Downloads/Stow`.
- Docker: `docker compose down`; delete the folder (including `downloads/` and `data/` if desired).
- No registry entries, services, or background daemons beyond the app/container.

---

## Versioning and release cadence

- SemVer; `0.x` until the MVP is stable.
- Pin a known-good `yt-dlp` lower bound; use a lockfile for reproducible builds.
- Release when:
  - A milestone ships.
  - YouTube breaks the pinned yt-dlp (ship an update promptly).
  - A security issue affects a dependency.
- Docker tags: `latest`, `x.y.z`, `sha-...`; no mutable `stable` alias beyond `latest`.
- Changelog: user-facing fixes first (“Playlist downloads work again”), technical details second.

---

## Licensing and notices

| Component | License | Action |
|---|---|---|
| Stow | MIT (proposed) | `LICENSE` |
| yt-dlp | Unlicense | Include notice |
| ffmpeg | LGPL/GPL depending on build | Include license + source URL; do not strip notices |
| Bricolage Grotesque | OFL | Include OFL text |
| Public Sans | OFL | Include OFL text |
| IBM Plex Mono | OFL | Include OFL text |

- Do not use the YouTube name/logo as the product brand. Describe compatibility (“works with YouTube links”) instead.
- README includes the personal-use/ToS note.

---

## Support checklist

When a friend reports a problem, ask for:

1. OS + whether they use Docker or the standalone app.
2. Stow version (`/api/health` or the footer).
3. yt-dlp version (`/api/health`).
4. The exact error message in the UI.
5. `data/stow.log` (redact URLs if needed).

Common fixes:

- “Update Stow” (new yt-dlp).
- Retry / restart the app.
- Free disk space.
- Windows: unblock the file / allow through antivirus.
- macOS: Gatekeeper right-click Open.
- Docker: `docker compose pull && docker compose up -d`.
