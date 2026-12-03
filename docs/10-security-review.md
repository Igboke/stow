# 10 — Security review

**Date:** 2026-12-03
**Scope:** Stow v0.1.0 — Flask API, web UI, job worker, file store, Docker image, standalone entrypoint.

Stow is a local-first application. The primary deployment is loopback-only on the
user's own computer; Docker publishes only `127.0.0.1`. The threat model focuses
on malicious links, malicious filenames/metadata, a confused-deputy API, unsafe
filesystem writes, and accidental network exposure.

## Controls

### URL and SSRF

- `domain/urls.py` accepts only `http`/`https` URL forms for an explicit YouTube
  host allowlist.
- Rejects credentials, non-default ports, Unicode lookalike hosts, IP literals,
  whitespace, and oversized URLs.
- Canonicalizes to `https://www.youtube.com/...` before storing or passing to
  yt-dlp.
- `youtu.be`, watch, shorts, live, embed, and playlist forms are covered by tests.
- `STOW_ALLOW_ANY_URL` exists in the config surface but is **reserved and not
  active in v0.1.0**; passing a non-YouTube URL still fails with `invalid_url`.
  This avoids an accidental SSRF surface.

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
  browser download links.
- `GET /api/health` stays public for healthchecks; other API routes require the
  token when configured.
- `Config` refuses a non-loopback bind without a token. The Docker image uses a
  narrow explicit exception (`STOW_ALLOW_UNAUTHENTICATED_BIND=1`) only because
  the container must bind `0.0.0.0` internally; Compose still publishes to
  `127.0.0.1`.
- No CORS headers are emitted. The UI is same-origin only.
- API errors return user-safe messages; raw yt-dlp and filesystem exceptions are
  logged, not returned.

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
  canonicalization.
- `tests/test_file_store.py` — traversal, absolute/Windows paths, symlinks,
  Unicode and long paths.
- `tests/test_api_resolve.py` — security headers, token behavior, CORS absence,
  error envelopes.
- `tests/test_api_library.py` — path rejection, Unicode content disposition,
  token-protected settings/library.
- `tests/test_config.py` — non-loopback refusal, Docker bind exception,
  configuration bounds.
- `tests/ui/test_ui.py` — axe serious/critical violations, keyboard flow,
  invalid URL, token gate, dark mode, responsive layout.

## Residual risks and follow-ups

- Age-restricted/private videos are not solved in v0.1.0. Cookie upload was not
  approved; those videos will fail with a mapped error.
- Token-in-query download links can appear in browser history or logs. Header
  auth is used for API calls; query auth is only for direct download links.
- The `style-src` CSP policy allows inline styles because the UI updates progress
  widths through the CSSOM. Scripts remain strict.
- Dependency vulnerabilities are not continuously scanned in this repository;
  bump `yt-dlp` regularly and run `pip-audit` before a release.
- Manual OS-level QA (Windows/macOS/Linux, browser matrix) remains part of the
  release checklist.
