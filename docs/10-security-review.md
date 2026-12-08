# 10 — Security review

**Date:** 2026-12-06
**Scope:** Stow v0.3 — Flask API, web UI, pairing, job worker, file store, update checks, Docker image, standalone entrypoint.

Stow is a local-first application. The default deployment is loopback-only on
the user's own computer; Docker publishes only `127.0.0.1`. Phone access is an
explicit opt-in that adds a token and a short-lived pairing flow. The threat
model focuses on malicious links, malicious filenames/metadata, a confused-deputy
API, unsafe filesystem writes, and accidental network exposure.

## Controls

### URL and SSRF

- `domain/urls.py` accepts only `http`/`https` URL forms for an explicit YouTube
  host allowlist by default.
- Rejects credentials, non-default ports, Unicode lookalike hosts, IP literals,
  whitespace, and oversized URLs.
- Canonicalizes YouTube links to `https://www.youtube.com/...` before storing or
  passing to yt-dlp.
- `youtu.be`, watch, shorts, live, embed, and playlist forms are covered by tests.
- `STOW_ALLOW_ANY_URL=1` (or the desktop **Other sites** switch) is an explicit
  opt-in for other public yt-dlp sites. It remains off by default. The generic
  path:
  - rejects IP literals, `localhost`, `.local`, `.internal`, `.home.arpa`, and
    `.lan`;
  - rejects credentials, non-default ports, whitespace, and non-HTTP(S) schemes;
  - resolves the hostname and rejects the URL if any returned address is not
    globally routable;
  - stores the link as `UrlKind.UNKNOWN` and lets yt-dlp decide video vs
    playlist.
- The DNS preflight is best-effort and does **not** fully prevent DNS rebinding.
  Treat `STOW_ALLOW_ANY_URL=1` as a trusted-network feature and do not combine it
  with an internet-facing bind.

### Update checks

- `GET /api/updates` is user-triggered. There is no startup check, background
  timer, or telemetry.
- The service contacts only fixed HTTPS endpoints:
  `api.github.com/repos/Igboke/stow/releases/latest` and
  `pypi.org/pypi/yt-dlp/json`.
- Responses are treated as untrusted JSON. Only string version fields and an
  HTTPS release URL are read; malformed payloads become a safe per-provider
  error.
- Requests time out after 6 seconds and send a `Stow/<version>` user agent.
- The endpoint returns version numbers and links only. It never downloads or
  installs an update, so a compromised feed cannot execute code through Stow.

### Filesystem and path traversal

- `infra/file_store.py` resolves every path and verifies it stays under the
  downloads root.
- Rejects `..`, absolute paths, Windows drive paths, NUL bytes, and symlink
  escapes.
- Library downloads and deletes resolve through the same `safe_path`.
- Database file paths are relative and stored separately from the absolute root.
- Tests cover traversal, symlink escape, Unicode/long names, and unsafe library
  records.

### API and token mode

- `STOW_TOKEN` uses constant-time comparison (`hmac.compare_digest`).
- Header `X-Stow-Token` is accepted for API calls; `?token=` is accepted for
  browser download links and the desktop launch URL; the `stow_token` cookie is
  accepted after pairing.
- The cookie is `HttpOnly`, `SameSite=Lax`, `Path=/`, and `Secure` whenever the
  request is HTTPS. Pairing over plain LAN HTTP cannot set `Secure`.
- `GET /api/health` stays public for healthchecks; other API routes require the
  token when configured. The `/pair/<code>` HTML page is public by design and
  only performs a single-use code exchange.
- `Config` refuses a non-loopback bind without a token. The Docker image uses a
  narrow explicit exception (`STOW_ALLOW_UNAUTHENTICATED_BIND=1`) only because
  the container must bind `0.0.0.0` internally; Compose still publishes to
  `127.0.0.1`.
- No CORS headers are emitted. The UI is same-origin only.
- API errors return user-safe messages; raw yt-dlp and filesystem exceptions are
  logged, not returned.

### Phone pairing

- Codes are 18 random bytes (`secrets.token_urlsafe`, ~144 bits), stored in
  memory, single-use, and expired after 10 minutes. Comparison is constant-time.
- Only one code is valid at a time. **New code**, expiry, or a successful scan
  invalidates the previous one. A second scan gets `410`.
- The pairing page sets the same long-lived token cookie used by the API. A
  phone never receives the token in a URL.
- `POST /api/pairing/enable` and `/disable` are accepted only from loopback.
  A paired phone can neither extend its access nor disable the host.
- **Turn off phone access** clears the saved token, so existing phone cookies
  stop working and the next enable rotates the secret.
- The desktop token is saved in `data/desktop.json` (atomic write, `0600` where
  supported) and also passed to the local browser as `?token=` for first launch;
  logs redact the query string.
- Host addresses shown in the QR are validated as a DNS name or IPv4 literal
  (`STOW_PUBLIC_HOST` cannot inject a scheme, port, path, or credentials).
- Pairing API responses send `no-store` and `noindex`; the QR is an inline SVG
  data URI, allowed by CSP `img-src 'self' data: https:`.
- The desktop live toggle owns the Waitress server and rolls back to the
  previous bind if the new one fails, rather than leaving the app offline.

### Local settings and cookie import

- `PATCH /api/settings`, `POST /api/settings/cookies`, and
  `DELETE /api/settings/cookies` accept loopback requests only. A paired phone
  gets `403 local_only` even with a valid token.
- The import is multipart with a hard 512 KB cookie cap (576 KB request cap).
  Rows must parse as Netscape cookies; the value is never logged or echoed.
- Import writes to `<data dir>/cookies.txt` through a same-directory temporary
  file, `0600`, then `os.replace`. An existing export is not read, rewritten, or
  followed through a symlink.
- `DELETE` removes only the managed data-folder copy. When `STOW_COOKIES_FILE`
  points elsewhere, the panel reports the source as unmanaged and refuses to
  replace or delete it.
- The **Other sites** choice is stored in `desktop.json` beside the phone token
  (atomic, `0600`) and applied on later starts, overriding the env default.

### Browser hardening

- `web/headers.py` sends:
  - `Content-Security-Policy` with `default-src 'self'`, `script-src 'self'`,
    `object-src 'none'`, `frame-ancestors 'none'`, and image access limited to
    self/data/https.
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Referrer-Policy: no-referrer`
  - `Permissions-Policy` disabling camera, geolocation, and microphone.
- JavaScript is external ES modules; there are no inline event handlers or
  third-party scripts.
- Thumbnail images are remote HTTPS URLs from YouTube's metadata; no script from
  those hosts runs in the page.

### Command and process safety

- yt-dlp is called through its Python API; no shell invocation.
- User-supplied custom formats are checked against a conservative selector
  charset and cannot begin with `-`.
- The only subprocess in the desktop entrypoint is a fixed macOS `osascript`
  alert with static text. Errors are written to the log.
- Docker runs the app process as `STOW_UID:STOW_GID` (1000:1000 by default).
  The entrypoint starts as root only to repair bind-mount ownership, then drops
  privileges with `su-exec`. `no-new-privileges` is enabled.

### Disk and resource guards

- New jobs are refused with `disk_full` below 200 MB free; the worker repeats
  the check before starting.
- Playlist resolution is capped at 500 entries.
- A single job may select at most 500 explicit playlist items.
- The UI warns below 1 GB and disables downloads below 200 MB.
- Upload body size is capped at 64 KB.

## Automated tests

- `tests/test_urls.py` — allowlist, schemes, ports, credentials, lookalikes,
  canonicalization, generic opt-in, local/private DNS rejection.
- `tests/test_updates.py` — version comparison, partial/total feed failures,
  malformed payloads, and the on-demand endpoint.
- `tests/test_file_store.py` — traversal, absolute/Windows paths, symlinks,
  Unicode and long paths.
- `tests/test_api_resolve.py` — security headers, token behavior, CORS absence,
  error envelopes.
- `tests/test_api_library.py` — path rejection, Unicode content disposition,
  token-protected settings/library.
- `tests/test_config.py` — non-loopback refusal, Docker bind exception,
  `STOW_PUBLIC_HOST` validation, configuration bounds.
- `tests/test_pairing.py` — single-use/expiry/rotation, LAN address filtering,
  QR generation, cookie auth, pairing page exchange, remote toggles rejected,
  token cookie clearing.
- `tests/test_desktop_settings.py`, `tests/test_desktop_pairing.py` — settings
  persistence, token repair, live rebind, failed-rebind rollback.
- `tests/ui/test_ui.py` — axe serious/critical violations, keyboard flow,
  invalid URL, token gate, pairing dialog off/on states, dark mode, responsive
  layout.

## Residual risks and follow-ups

- Age-restricted/private videos are unsolved by default. Those links fail with
  a mapped error. An operator can opt into a Netscape `cookies.txt` in the data
  folder (or via `STOW_COOKIES_FILE`), which lets yt-dlp reuse an existing
  signed-in session. Stow treats that file as a bearer secret: it is copied once
  per job into a private `0600` temp snapshot, the contents are never logged or
  returned by the API, and the original is never rewritten (yt-dlp's cookie
  refresh goes to the snapshot). The desktop **Settings → Cookies** import is
  loopback-only, caps the upload at 512 KB, validates Netscape rows, and writes
  the copy `0600`; a server must still place the file on disk. A missing or
  unreadable file is ignored with a warning so the app still starts for public
  downloads. Without cookies, X/Twitter posts that hide adult or sensitive media
  still return `no_media`.
- A cookie file carries the same authority as a signed-in browser session.
  Anyone who can read the data directory can act as that account on that site.
  Prefer a secondary account, keep the data directory private, and remove
  `cookies.txt` when it is no longer needed. Stow cannot detect revocation
  ahead of time; expired cookies simply produce the usual gated-content errors.
- Token-in-query download links can appear in browser history or logs. Header
  auth is used for API calls; query auth is only for direct download links. The
  desktop launch URL also carries the token once; the page strips it from the
  address bar immediately and logs redact the query string.
- Phone access is plain HTTP on the LAN. Anyone who can observe the Wi-Fi can
  capture the cookie or a pairing URL and use Stow until phone access is toggled
  off. This is acceptable for a trusted home network; a future Tailscale/HTTPS
  path removes it. Guest Wi-Fi and port forwarding are explicitly unsupported.
- Pairing codes appear in the browser history of the phone that scans them.
  They are single-use and expire; the long-lived cookie remains. **Forget this
  device** clears the cookie on that phone.
- `STOW_ALLOW_ANY_URL=1` expands the backend's outbound-request surface to any
  public host supported by yt-dlp. The DNS preflight blocks obvious private
  targets but cannot fully prevent DNS rebinding. Keep the app loopback/LAN-only
  when this is enabled.
- Update metadata comes from GitHub and PyPI. Stow validates the shape and only
  renders version text plus an HTTPS link; it does not execute or install
  anything from those feeds.
- The `style-src` CSP policy allows inline styles because the UI updates progress
  widths through the CSSOM. Scripts remain strict.
- Dependency vulnerabilities are not continuously scanned in this repository;
  bump `yt-dlp` regularly and run `pip-audit` before a release.
- Manual OS-level QA (Windows/macOS/Linux, browser matrix) remains part of the
  release checklist.
