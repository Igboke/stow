# Changelog

## 0.5.0 — 2026-12-08

Settings you can reach without a terminal, and a desktop log that survives.

### Added

- **Settings panel in the desktop app.** A gear in the header opens a local-only
  dialog with two controls, so Windows and macOS users no longer need
  environment variables or a terminal.
- **Other sites toggle.** Turn on public links from X/Twitter, TikTok, and other
  sites yt-dlp supports. YouTube-only stays the default. The change applies to
  the next link immediately, is saved in `desktop.json`, and is ignored on
  paired phones.
- **Cookies import.** Choose a Netscape `cookies.txt` to download private,
  age-gated, or signed-in content. The file is validated, capped at 512 KB,
  saved privately to Stow's data folder, used by the next job without a restart,
  and can be removed again. Stow never displays, logs, or returns its contents.
- **Cookie status without secrets.** `GET /api/settings` now reports
  `{configured, updated_at, managed}`. When `STOW_COOKIES_FILE` points at another
  file, the panel marks it externally managed and refuses to replace or delete
  it.
- `PATCH /api/settings`, `POST /api/settings/cookies`, and
  `DELETE /api/settings/cookies` are loopback-only and require the token when
  one is configured.

### Fixed

- **Desktop logging no longer disappears.** The standalone app now preserves
  its file handler instead of replacing it during startup, so `stow.log` keeps
  receiving entries for the whole session. This makes the new Settings panel
  and any download failure diagnosable.
- The desktop startup log line now includes the server URL (`event=desktop.start
  url=…`) so support can confirm which address was opened.

### Changed

- A saved **Other sites** choice overrides `STOW_ALLOW_ANY_URL` on later starts;
  before the switch is used, the environment default still applies.
- The request body limit stays 64 KB for JSON; only the cookie import route
  accepts the larger multipart body needed for a file.

## 0.4.0 — 2026-12-07

### Added

- **Optional cookies for signed-in content.** Place a Netscape `cookies.txt`
  in Stow's data folder (`%LOCALAPPDATA%\Stow`, `~/Library/Application
  Support/Stow`, `~/.local/share/Stow`, or `./data` for Docker) and Stow can
  download content that needs a session: private posts, age-gated videos, and
  X/Twitter media hidden behind a sensitive-content gate. `STOW_COOKIES_FILE`
  overrides the location. Off by default, no upload UI, and unchanged behaviour
  for anonymous downloads. One file can hold cookies for several sites; yt-dlp
  sends only the entries matching the site being downloaded.
- A missing or unreadable cookie file is logged as a warning and ignored, so
  public downloads keep working instead of the app refusing to start.
- Stow hands yt-dlp a private per-job copy of the cookie file, so the original
  export is never rewritten by yt-dlp's cookie refresh, read-only mounts work,
  and concurrent jobs cannot race on the same file.

## 0.3.1 — 2026-12-07

### Fixed

- Generic-site downloads no longer fail when a quality preset filters out every
  format: height selectors now end with a plain `best` fallback. This covers
  sites (such as X/Twitter) that omit height metadata or expose only
  progressive streams.
- `Requested format is not available` maps to `format_unavailable` with
  actionable copy instead of the misleading connection/retry error.
- `No video could be found` maps to `no_media`, which explains that the link may
  be a text/photo post or media that needs a signed-in session. X's
  adult/sensitive posts fall into this case because Stow does not send cookies.
- Resolve-time yt-dlp diagnostics now go through Stow's logger instead of
  printing unformatted `ERROR:` lines to stderr.
- Formats that yt-dlp reports without codec fields (progressive X HTTP streams)
  or with `resolution: "audio only"` are normalized again, so preset size
  estimates and audio detection work for those sites.
- X/Twitter share links drop tracking query parameters (`?a=…&s=…`) before they
  are stored.

## 0.3.0 — 2026-12-06

Other sites, on your terms — plus an update check that never installs anything.

### Added

- **Other sites.** `STOW_ALLOW_ANY_URL=1` enables public links supported by
  yt-dlp, not just YouTube. Stow asks the engine whether the link is a video or
  a playlist and uses the same queue, quality presets, and library.
- **Private-host protection for generic URLs.** IP literals, `localhost`,
  `.local`, `.internal`, `.home.arpa`, `.lan`, credentials, non-standard ports,
  and hostnames resolving to non-global addresses are rejected.
- **Check for updates.** A footer action compares Stow with the latest GitHub
  release and yt-dlp with the latest PyPI release, then links to the relevant
  page. It runs only when clicked and never downloads or installs an update.
- UI copy switches between YouTube-only and “YouTube or another supported
  site” based on the setting.

### Changed

- Version is now 0.3.0.
- Generic URLs are classified as `unknown` until the engine returns metadata.
- Queue fallbacks now say “Video” / “Playlist” instead of “YouTube video” /
  “YouTube playlist”.
- Error messages no longer assume every engine is YouTube when a generic URL is
  involved.

### Security

- Generic URL support is off by default and remains a trusted-network opt-in.
  The DNS preflight is best-effort and does not fully prevent DNS rebinding.
- Update checks contact only fixed HTTPS release endpoints, validate the JSON
  shape, use a 6-second timeout, and return safe per-provider errors.

### Known limitations

- Other sites depend on yt-dlp extractors; sites that require a login or cookies
  may fail.
- No automatic update install. Use **Check for updates**, then update through
  your install method (release archive, Docker pull, or `pip`).
- Phone access is still plain HTTP on the LAN.

## 0.2.0 — 2026-12-05

Phone access, without an app, an account, or typing an IP address.

### Added

- **Connect your phone.** A header button opens a pairing panel with a
  single-use QR code, LAN address, expiry, and a network-address picker.
- The standalone app can turn phone access on/off live: it rebinds Waitress to
  the LAN (or back to loopback), persists the choice in `data/desktop.json`,
  restores it on restart, and rolls back safely if the port cannot be rebound.
- Phone clients receive an `HttpOnly`/`SameSite=Lax` auth cookie, so the token
  never appears in the phone's address bar and downloads just work.
- `stow serve --lan` for source/CLI users; Docker/LAN instructions in the
  packaging guide.
- `STOW_PUBLIC_HOST` to pin the address shown in the QR when a VPN or container
  adapter wins auto-detection.
- LAN address detection (default route + hostname records) with Docker,
  VirtualBox, link-local, and public addresses filtered out.
- Friendly `/pair/<code>` success/expiry page, phone-specific controls, and
  Windows-firewall/guest-Wi-Fi troubleshooting.
- WSL detection warns when the QR would point at a WSL virtual-network address,
  with mirrored-networking and port-forwarding guidance.
- Startup logs now include the actual bind address and detected LAN addresses.

### Changed

- Version is now 0.2.0.
- The token guard accepts the pairing cookie in addition to the header and
  query parameter.
- The standalone launch URL is authenticated automatically and logs redact the
  query string.

### Security

- Pairing codes are ~144-bit, single-use, and expire after 10 minutes.
- Only the computer can enable or disable phone access; paired phones cannot.
- Turning phone access off rotates the token and revokes paired devices.
- `STOW_PUBLIC_HOST` is validated as a hostname or IPv4 literal.

### Known limitations

- Phone access is plain HTTP on the LAN; use a trusted home network. Tailscale
  and HTTPS remote access are deferred.
- No cookie upload, so private/members-only and many age-restricted videos fail.
- Audio output is M4A only.
- No auto-update. Update Stow when YouTube changes break downloads.

## 0.1.0 — 2026-12-05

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
