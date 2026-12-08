<div align="center">

# Stow

**Paste a link. Keep the file.**

A local-first video downloader for your computer — YouTube by default, other
yt-dlp sites when you opt in — and, with one scan, your phone. No account, no
cloud, no telemetry.

[![CI](https://github.com/Igboke/stow/actions/workflows/ci.yml/badge.svg)](https://github.com/Igboke/stow/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Igboke/stow?display_name=tag)](https://github.com/Igboke/stow/releases)
[![License](https://img.shields.io/badge/license-MIT-2f6f5e.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12-3776ab.svg)](pyproject.toml)
[![Docker](https://img.shields.io/badge/docker-amd64%20%7C%20arm64-2496ed.svg)](Dockerfile)

[Download](#install) · [Phone access](#phone-access) · [How it works](#how-it-works) · [Docs](#documentation)

</div>

![Stow desktop interface showing a resolved video, the queue, and the library](docs/assets/stow-hero.png)

Stow is a small web app that turns a video link into a file on your own
computer. Paste a video or playlist, choose a quality, and watch it download.
The work happens locally with `yt-dlp` and `ffmpeg`; the UI is served from
`127.0.0.1` and nothing is uploaded anywhere.

It is built for two people: a technical user who wants a clean, inspectable
tool, and a non-technical friend who wants to double-click an icon, paste a
link, and be done. Phone access exists so that friend can scan a QR code and use
Stow from the sofa without typing an IP address or a token.

## What it does

- **Videos and playlists.** Paste a watch, share, Shorts, live, embed, or
  playlist link. Long playlists load as a contact sheet so you can pick a subset.
- **Other sites, on your terms.** YouTube is the default. In the desktop app,
  open **Settings** and turn on **Other sites** to accept public links supported
  by `yt-dlp`; servers can set `STOW_ALLOW_ANY_URL=1` instead. Private, loopback,
  link-local, and IP-literal targets stay blocked.
- **Signed-in content, if you ask for it.** Public links need no setup. For
  private posts or age-gated videos, export a `cookies.txt` from your browser and
  import it under **Settings → Cookies** in the desktop app. On a server, drop
  the file in Stow's data folder and restart. Optional, and Stow never modifies
  the file.
- **Quality you can reason about.** Best available, 1080p, 720p, audio-only, or
  a custom `yt-dlp` format selector. File-size estimates appear where available.
- **A queue that behaves.** Live per-item progress, playlist aggregation,
  cancel, retry, remove, and crash recovery from a durable SQLite queue.
- **A library, not a downloads folder in disguise.** Download again, copy the
  path, or delete from Stow. Disk-space warnings appear before you run out.
- **Phone access without an app.** A single-use QR code pairs a phone on the
  same Wi-Fi. The phone gets an `HttpOnly` cookie; it never handles a token.
- **Local by construction.** Loopback by default, no accounts, no analytics, no
  telemetry. Outbound traffic is limited to the site you asked Stow to read,
  its thumbnails and media, plus the release APIs when you click **Check for
  updates**.
- **Light and dark, keyboard and screen-reader aware.** The UI respects
  `prefers-reduced-motion`, has visible focus states, a skip link, and passes
  `axe` serious/critical checks in every major state.

## Install

### Windows / macOS / Linux — standalone

Download the archive for your platform from
[Releases](https://github.com/Igboke/stow/releases), extract it, and double-click:

| Platform | File |
|---|---|
| Windows x64 | `Stow-windows-x64.zip` → `Stow.exe` |
| macOS Apple silicon | `Stow-macos-arm64.zip` → `Stow.app` |
| macOS Intel | `Stow-macos-x64.zip` → `Stow.app` |
| Linux x64 | `Stow-linux-x64.tar.gz` → `Stow` |

No Python, Docker, or terminal is required. Stow opens its own browser window on
the first free port in `8080–8090`. Downloads go to `Downloads/Stow`; data lives
in the platform data directory (shown in the footer).

The builds are unsigned. On Windows, choose **More info → Run anyway** if
SmartScreen appears. On macOS, right-click `Stow.app → Open`, or run
`xattr -dr com.apple.quarantine Stow.app`. Verify `SHA256SUMS.txt` first.

### Docker (recommended for a server or always-on machine)

```bash
git clone https://github.com/Igboke/stow.git
cd stow
cp .env.example .env        # optional: change port, UID/GID
docker compose up -d --build
```

Open `http://127.0.0.1:8080`. Downloads land in `./downloads`; SQLite, logs, and
job archives live in `./data`. The image runs as a non-root user and includes
`ffmpeg`. Multi-arch images are published to GHCR on tagged releases.

One-click helpers for Docker Desktop users are included: `start-windows.bat`,
`start-mac.command`, and `start-linux.sh`.

### From source

```bash
git clone https://github.com/Igboke/stow.git
cd stow
make install
.venv/bin/stow serve
```

Open `http://127.0.0.1:8080`. To run against the deterministic fake backend with
no network access:

```bash
STOW_FAKE=1 .venv/bin/stow serve
```

## Phone access

Phone access is for the common case: Stow is running on a laptop or desktop, and
you want to add a link from your phone on the same Wi-Fi.

1. Open Stow on the computer and click **Phone** in the header.
2. Click **Turn on phone access**. Stow generates a token, saves the choice, and
   rebinds the local server to the LAN without restarting.
3. Scan the QR code with the phone camera. The phone opens Stow, already signed
   in. No app, no IP address, no token to type.
4. Close the tab and come back later — the cookie lasts a year. To revoke it,
   use **Forget this device** on the phone or **Turn off phone access** on the
   computer.

Pairing codes are single-use and expire after 10 minutes. **New code**
invalidates the previous QR immediately. Only the computer can turn phone access
on or off or rotate the token; a paired phone cannot extend its own access.

A few practical notes:

- The computer must stay awake and Stow must keep running. Closing the browser
  tab is fine; closing Stow is not.
- On Windows, allow Stow on **private networks** when Defender Firewall asks.
  Guest Wi-Fi networks often isolate devices and will not work.
- This is LAN-only HTTP. A VPN, Docker, WSL, or Tailscale adapter can win address
  auto-detection; use the **Network address** dropdown or set
  `STOW_PUBLIC_HOST` to pin the right one. Running inside WSL2 is a special case:
  the QR points at WSL's virtual network, which a phone cannot reach. Run Stow on
  Windows, enable WSL mirrored networking, or forward the port. See
  [Troubleshooting](docs/11-troubleshooting.md).
- Remote access over Tailscale/HTTPS is deliberately deferred. Stow is not
  intended to be exposed to the public internet.

For Docker, the default Compose file publishes the port on `127.0.0.1`, so phones
cannot reach it. To opt in, set a long `STOW_TOKEN`, map `8080:8080`, and restart:

```yaml
services:
  stow:
    ports:
      - "8080:8080"
    environment:
      STOW_TOKEN: ${STOW_TOKEN:?set a long random token}
```

Then open `http://127.0.0.1:8080/?token=<token>` on the host and use the **Phone**
panel. See [Packaging](docs/04-packaging.md) for the full walkthrough.

### Screenshots

| Phone pairing | Playlist selection |
|:---:|:---:|
| ![Pairing dialog with a QR code, address, and network selector](docs/assets/stow-pairing.png) | ![Playlist contact sheet with three videos selected](docs/assets/stow-playlist.png) |

<p align="center">
  <img src="docs/assets/stow-mobile.png" width="360" alt="Stow on a phone: paste a link, pick a quality, and download">
  <br>
  <sub>The same UI on a phone, with host-only controls removed.</sub>
</p>

## How it works

Stow is a Flask app with a deliberately boring architecture: a single process, a
SQLite queue, and one background worker. That is enough for a personal archive,
and it keeps the operational surface small.

```text
Browser (Jinja + vanilla ES modules)
        │  JSON API
        ▼
Flask  ──►  JobService  ──►  SQLite queue
        │                        │
        │                        ▼
        └──►  LibraryService  ◄── Worker  ──►  yt-dlp + ffmpeg
                                     │
                                     ▼
                             Downloads + file store
```

- **Domain logic is pure.** URL classification, quality presets, progress
  aggregation, and the job state machine have no I/O and are unit-tested
  directly.
- **External tools sit behind ports.** `Downloader`, `JobRepository`, `FileStore`,
  `Clock`, and `DiskInfo` are protocols. Tests use a deterministic fake
  downloader; production uses yt-dlp. The same API paths drive both.
- **The queue is durable.** Jobs survive restarts, interrupted downloads are
  marked failed and can be retried, and progress writes are throttled so SQLite
  is not hammered.
- **Paths are treated as hostile.** Uploaded titles never become raw paths. Every
  file access is resolved and checked against the downloads root.
- **The frontend has no build step.** Small ES modules, templates in the HTML,
  CSS custom properties, and no framework. It is easy to read and quick to load.

More detail: [Architecture](docs/02-architecture.md) and
[Decisions](docs/07-decisions.md).

## Other sites and signed-in content (optional)

Both are off by default and local to the computer running Stow. In the desktop
app, open **Settings** (the gear in the header):

- **Other sites** accepts public links beyond YouTube that `yt-dlp` supports.
  YouTube-only remains the default.
- **Cookies** imports a Netscape `cookies.txt` for private, age-gated, or
  signed-in content. Stow copies it for each job, never logs its contents, and
  never returns it from the API.

The Settings panel is available only on the computer itself, not from a paired
phone. Choices are saved in the data folder and take effect immediately; no
restart is needed.

### Servers and Docker

For `stow serve` on a remote box or in Docker, use the same data-folder
convention. Drop the file as `cookies.txt` here:

| Where Stow runs | Put the file here |
|---|---|
| Windows | `%LOCALAPPDATA%\Stow\cookies.txt` |
| macOS | `~/Library/Application Support/Stow/cookies.txt` |
| Linux | `~/.local/share/Stow/cookies.txt` |
| Docker | `./data/cookies.txt` on the host, which is `/data/cookies.txt` in the container |

Then restart the process (or the container). `stow.log` (or
`docker compose logs stow`) should show `Cookie file enabled: …`. For other
sites on a server, set `STOW_ALLOW_ANY_URL=1` in the environment or `.env`.

- Use the Netscape `cookies.txt` format. Extensions such as **Get cookies.txt
  LOCALLY** export exactly this; avoid random cookie extensions.
- One file can hold cookies for several sites. yt-dlp only sends the entries
  that match the site being downloaded.
- Leave YouTube cookies out unless anonymous downloads already fail; stale
  YouTube cookies can make working downloads start to fail.
- `STOW_COOKIES_FILE=/path/to/file` overrides the default location. A missing
  path is ignored with a warning, so public downloads keep working. When that
  variable is set, the Settings panel shows the file as externally managed.
- Cookies expire or are revoked when you sign out. Re-export when gated links
  start failing again.
- Treat the file like a password.

## Security and privacy

- **Loopback by default.** Stow binds `127.0.0.1` unless you explicitly enable
  LAN mode. Docker publishes on `127.0.0.1` by default.
- **A token is mandatory off-loopback.** The app refuses to start on a
  non-loopback address without `STOW_TOKEN`.
- **Phone pairing is short-lived.** Codes are ~144-bit, single-use, expire after
  10 minutes, and are compared in constant time. The phone receives an
  `HttpOnly`, `SameSite=Lax` cookie, not a token in the URL.
- **Only the host can change access.** Enable/disable routes accept loopback
  requests only; turning access off rotates the token and revokes paired phones.
- **YouTube-only by default.** The URL validator accepts an explicit host
  allowlist and rejects credentials, non-standard ports, Unicode lookalikes, and
  IP literals. Turning on **Other sites** in desktop Settings (or setting
  `STOW_ALLOW_ANY_URL=1`) opts into other public sites; private, loopback,
  link-local, and reserved targets are still rejected. Enable it only on a
  trusted network.
- **Cookies stay local and optional.** The desktop Settings panel can import a
  cookies file, but the import route is loopback-only; files are capped at
  512 KB, validated as Netscape format, and written `0600`. A cookie file is
  never uploaded off the machine, never logged, and never returned by the API.
  Stow reads it and hands yt-dlp a private temporary copy, so the original is
  not rewritten and concurrent jobs cannot corrupt it. No cookie file means no
  cookie behaviour.
- **Defensive web defaults.** No CORS, a strict CSP, `no-store` on pairing
  responses, safe error envelopes, and no telemetry.

The full threat model, residual risks, and test mapping are in the
[Security review](docs/10-security-review.md). The short version: treat phone
access as a trusted-home-network feature, not as internet-facing security.

## Quality

Every push runs formatting, linting, type checking, the backend suite, browser
flows, and an accessibility scan.

```bash
make check          # ruff format --check, ruff check, mypy, pytest
make ui-install     # once: install Chromium for Playwright
make ui             # browser flows + axe
```

The suite is 473 backend tests plus 19 Playwright/axe UI tests, with
91.7% statement coverage. The tests avoid real YouTube: the downloader is a
port, the fake is deterministic, and the browser tests run against a real Stow
process.

The UI is checked in light and dark mode, at desktop and phone widths, with
keyboard navigation and `axe` serious/critical rules. Packaging is exercised by
a Docker build and a standalone smoke test in CI.

## Documentation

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
| [Troubleshooting](docs/11-troubleshooting.md) | Install, download, and phone-connection help |
| [Privacy and terms](docs/12-privacy-and-terms.md) | Data flow, network calls, responsible use |
| [Release checklist](docs/13-release-checklist.md) | Quality gates and manual QA matrix |

## Known limitations

- **No accounts or session management.** Private, members-only, and many
  age-restricted videos fail with a clear error unless you supply a cookies
  file. The desktop Settings panel can import one, and servers can use the data
  folder (see [Other sites and signed-in content](#other-sites-and-signed-in-content-optional)),
  but Stow will not log in for you or refresh expired cookies.
- **M4A audio only.** MP3 is shown as “coming soon” rather than silently doing
  something else.
- **No automatic install.** **Check for updates** in the footer compares Stow
  and yt-dlp with their release feeds and links to the update instructions, but
  Stow never downloads or replaces its own binaries.
- **Other sites are best-effort.** Non-YouTube support depends on yt-dlp
  extractors and is opt-in; sites that require a login may need a cookie file,
  and some still fail.
- **Unsigned binaries.** SmartScreen and Gatekeeper warnings are expected.
- **Phone access is plain HTTP on the LAN.** Use it on a trusted network. HTTPS
  and Tailscale are deferred.
- **One process, one worker by default.** Fine for a personal archive, not a
  multi-tenant service.

## License

MIT. See [LICENSE](LICENSE).

Stow is an independent project and is not affiliated with YouTube or Google.
Download only content you have the rights to keep. See
[Privacy and terms](docs/12-privacy-and-terms.md).
