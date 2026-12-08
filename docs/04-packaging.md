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

> Implemented: `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`,
> and the `start-windows.bat` / `start-mac.command` / `start-linux.sh` helpers.

### Image design

- Base: `python:3.12-alpine` (lean, with a compact ffmpeg package).
- Install `ffmpeg`, `ca-certificates`, `su-exec`, and `tzdata` with `apk` in the runtime stage.
- Install Python dependencies into a virtualenv in a builder stage; copy the venv into runtime to keep the image lean.
- A tiny entrypoint starts as root only to repair bind-mount ownership, then uses `su-exec` to run the app as **UID/GID 1000** by default (override with `STOW_UID`/`STOW_GID`).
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
FROM python:3.12-alpine AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --upgrade pip \
 && /opt/venv/bin/pip install .

FROM python:3.12-alpine AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    STOW_HOST=0.0.0.0 \
    STOW_PORT=8080 \
    STOW_DATA_DIR=/data \
    STOW_DOWNLOAD_DIR=/downloads
RUN apk add --no-cache ca-certificates ffmpeg libstdc++ su-exec tzdata \
 && adduser -D -u 1000 -h /home/stow stow \
 && mkdir -p /data /downloads \
 && chown -R stow:stow /data /downloads
COPY --from=builder /opt/venv /opt/venv
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh
WORKDIR /home/stow
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('STOW_PORT', '8080') + '/api/health', timeout=3)"
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["stow", "serve"]
```

> The actual image is built from the repository root; the entrypoint repairs bind-mount ownership and drops to the configured UID/GID before the app starts. The important constraints: non-root app process, ffmpeg in the image, `/data` + `/downloads` volumes, healthcheck.

### docker-compose.yml

```yaml
services:
  stow:
    image: ${STOW_IMAGE:-stow:local}
    build:
      context: .
    container_name: stow
    init: true
    ports:
      - "127.0.0.1:${STOW_PORT:-8080}:8080"
    volumes:
      - ./downloads:/downloads
      - ./data:/data
    environment:
      TZ: ${TZ:-UTC}
      STOW_HOST: 0.0.0.0
      STOW_MAX_JOBS: "1"
      STOW_ALLOW_ANY_URL: ${STOW_ALLOW_ANY_URL:-0}
      STOW_COOKIES_FILE: ${STOW_COOKIES_FILE:-}
      STOW_UID: ${STOW_UID:-1000}
      STOW_GID: ${STOW_GID:-1000}
      # Docker needs a container-internal 0.0.0.0 bind. The host mapping
      # remains loopback-only; set STOW_TOKEN before exposing it on a LAN.
      STOW_ALLOW_UNAUTHENTICATED_BIND: "1"
    restart: unless-stopped
    security_opt:
      - no-new-privileges:true
    healthcheck:
      test: ["CMD", "python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('STOW_PORT', '8080') + '/api/health', timeout=3)"]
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

> Implemented: `src/stow/desktop.py`, `stow.spec`, `scripts/fetch_ffmpeg.py`,
> `scripts/smoke_standalone.py`, `scripts/package_standalone.py`, and
> `.github/workflows/standalone.yml`.

- Entry point: `src/stow/desktop.py`.
- PyInstaller one-file build through `stow.spec`.
- Bundle:
  - `web/templates`, `web/static`, fonts via `collect_data_files("stow")`.
  - `yt_dlp` and its data files via `collect_all("yt_dlp")`.
  - A platform ffmpeg binary copied into `_MEIPASS`; Stow points `STOW_FFMPEG`
    at it automatically.
- Startup:
  1. Resolve data/download dirs (`platformdirs`).
  2. Load `data/desktop.json`; if phone access was enabled, restore the
     `0.0.0.0` bind and its token. Explicit `STOW_HOST`/`STOW_TOKEN` values
     override the saved choice.
  3. Pick a port in `8080-8090` that is free (or honor an explicit `STOW_PORT`).
  4. Start Waitress on a background thread and start the worker.
  5. Wait for `/api/health`.
  6. Open the default browser, already authenticated when a token is active.
  7. Keep the main thread alive; handle Ctrl+C / window close.
- Live toggle: `DesktopRuntime` owns the Waitress server so the phone-access
  switch can stop and rebind without restarting the process. A failed rebind
  rolls back to the previous mode and reports it in the dialog.
- Single instance:
  - If a port in range responds to `/api/health` with `app: stow`, open that URL instead of starting a second server.
  - If all ports are occupied by other apps, show a dialog with the error.
- Logs: rotating `data/stow.log` (1 MB × 3). Windows fatal errors use a native
  message box (`ctypes.windll.user32.MessageBoxW`); macOS uses `osascript`;
  other platforms print to stderr.
- macOS: `BUNDLE` produces `Stow.app`; unsigned builds trigger Gatekeeper. README: right-click → Open, or `xattr -dr com.apple.quarantine Stow.app`.
- Windows: SmartScreen may warn. README: More info → Run anyway. Publish SHA256.
- Linux: tar.gz containing the binary + README.

### Phone access (standalone)

Phone access is built into the standalone app; the friend never types an IP
address or a token.

1. The friend opens Stow and clicks **Phone** in the header.
2. If access is off, click **Turn on phone access**. Stow generates an access
   token, saves it in `data/desktop.json`, and rebinds the local server to
   `0.0.0.0`.
3. A QR code appears. The friend scans it with the phone camera and lands in
   Stow on the same Wi-Fi.
4. The choice survives restarts. **Turn off phone access** returns Stow to
   loopback-only and revokes every paired phone; the next enable creates a new
   token.

Notes:

- Windows may show a Defender Firewall prompt the first time. Allow Stow on
  **private networks** only.
- The computer must stay awake while the phone is downloading. Stow keeps
  running when the browser tab is closed.
- If the computer has several adapters (VPN, Docker, WSL, Tailscale), the
  pairing panel lists candidate addresses. Set `STOW_PUBLIC_HOST` to pin the
  address the phone should use.
- Pairing codes are single-use and expire after 10 minutes. **New code**
  invalidates the previous one immediately.
- The phone gets an `HttpOnly`, `SameSite=Lax` cookie. It does not receive the
  token in a URL.
- Running Stow inside WSL2 puts it on WSL's virtual network; the phone cannot
  reach that address directly. Run Stow on Windows, enable WSL mirrored
  networking, or forward the port and set `STOW_PUBLIC_HOST`. See
  [`11-troubleshooting.md`](11-troubleshooting.md).
- This is LAN-only. Tailscale/remote access is intentionally deferred.

### Phone access (Docker)

The default Compose file publishes the port on `127.0.0.1`, so phones cannot
reach it. To expose Stow on the LAN, set a token and publish the port:

```yaml
services:
  stow:
    ports:
      - "8080:8080"
    environment:
      STOW_TOKEN: ${STOW_TOKEN:?set a long random token}
      # Optional: pin the address shown in the pairing QR.
      STOW_PUBLIC_HOST: ${STOW_PUBLIC_HOST:-}
```

Then open Stow on the host at `http://127.0.0.1:8080/?token=<token>`, open the
**Phone** panel, and scan the QR. `STOW_ALLOW_UNAUTHENTICATED_BIND=1` remains
required only because the container binds `0.0.0.0` internally; never publish a
LAN port without `STOW_TOKEN`.

### Phone access (CLI)

For developers running from source:

```bash
stow serve --lan
```

`--lan` binds `0.0.0.0`, generates a token if `STOW_TOKEN` is unset, and prints
the local token URL. The **Phone** panel shows the pairing QR.

### Data locations

| OS | Data | Downloads |
|---|---|---|
| Windows | `%LOCALAPPDATA%\Stow` | `%USERPROFILE%\Downloads\Stow` |
| macOS | `~/Library/Application Support/Stow` | `~/Downloads/Stow` |
| Linux | `~/.local/share/Stow` | `~/Downloads/Stow` |

Override with `STOW_DATA_DIR` / `STOW_DOWNLOAD_DIR`. The UI shows the active paths in the library footer. `data/desktop.json` stores the phone-access choice, token, and **Other sites** toggle; it is written atomically with `0600` permissions where supported.

A Netscape `cookies.txt` in the data directory is picked up automatically. In
the standalone app, **Settings → Cookies** imports it and the next job uses it
without a restart; servers can drop the file in the data directory or set
`STOW_COOKIES_FILE`. Standalone users never have to set an environment variable.

### ffmpeg bundling

CI installs `imageio-ffmpeg` and copies its platform ffmpeg binary to
`vendor/ffmpeg` (or `vendor/ffmpeg.exe`) with `scripts/fetch_ffmpeg.py`.
PyInstaller embeds it; `desktop.py` sets `STOW_FFMPEG` to the extracted path.

- The fallback is the system `ffmpeg` on `PATH` when running from source.
- Include `THIRD_PARTY_NOTICES.md` with ffmpeg's license and source URL.
- If no ffmpeg binary is available, fail the build rather than shipping without
  merge support.

### Build matrix

| Runner | Artifact |
|---|---|
| `windows-latest` | `Stow-windows-x64.zip` |
| `macos-15` (arm64) | `Stow-macos-arm64.zip` |
| `macos-15-intel` (x64) | `Stow-macos-x64.zip` |
| `ubuntu-22.04` | `Stow-linux-x64.tar.gz` |
| `ubuntu-22.04-arm` (optional) | `Stow-linux-arm64.tar.gz` |

Each artifact ships with:

- The executable/app.
- `README.txt` (run + SmartScreen/Gatekeeper notes).
- `THIRD_PARTY_NOTICES.md`.
- `SHA256SUMS.txt`.

### Release workflow

- Trigger: tag `v*`.
- Build all matrix entries.
- Run a smoke test: launch with `STOW_FAKE=1` and `STOW_NO_BROWSER=1`, wait
  for health, fetch `/`, exit.
- Create a GitHub Release with artifacts and checksums.
- Keep the previous release available; no auto-update in v1.

> GitHub retires runner images; pin the current labels above. When an image is
> retired, jobs either cancel before starting (arm64) or queue forever (x64).
> Check [`actions/runner-images`](https://github.com/actions/runner-images#available-images)
> before a release and update the matrix and this table together.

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
