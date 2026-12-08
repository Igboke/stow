# 08 — API contract

Base URL: `http://127.0.0.1:8080`

- JSON in, JSON out. `Content-Type: application/json; charset=utf-8`.
- Timestamps are ISO-8601 UTC, e.g. `2026-12-03T14:05:09Z`.
- IDs are opaque strings (UUID4 hex).
- The UI is same-origin; CORS is off by default.
- No API version prefix in v0.1. If a breaking change is needed, add `/api/v2` and keep v1 for one release.

---

## Authentication

No auth by default (loopback only).

If `STOW_TOKEN` is set, every route except `GET /api/health` and the HTML
`/pair/<code>` page requires the token. Three forms are accepted:

- Header: `X-Stow-Token: <token>`
- Query parameter: `?token=<token>` (used by browser download links and the
  desktop launch URL)
- Cookie: `stow_token=<token>` (set by a successful pairing; `HttpOnly`,
  `SameSite=Lax`, one-year expiry)

Failures return `401 unauthorized`. Tokens are compared in constant time.

The app refuses to start if `STOW_HOST` is non-loopback and `STOW_TOKEN` is empty.
The standalone app manages this automatically when phone access is toggled on.

---

## Phone pairing

The host displays a QR code for a **single-use** code that expires after 10
minutes. Scanning opens an HTML page that sets the token cookie and redirects to
`/`. Phone pairing does not change the JSON API contract.

All pairing API routes are token-protected like the rest of `/api/`. The two
toggle routes reject requests from non-loopback clients with
`409 pairing_unavailable`, so a paired phone cannot turn access off.

### `GET /api/pairing`

Optional query: `host=<candidate-address>` selects a different network address
for the QR (useful when several adapters are present).

```json
{
  "enabled": true,
  "managed": true,
  "reason": null,
  "host": "192.168.1.50",
  "port": 8080,
  "candidates": ["192.168.1.50", "10.0.0.8"],
  "url": "http://192.168.1.50:8080/pair/<code>",
  "qr": "data:image/svg+xml;charset=utf-8,...",
  "expires_at": "2026-12-05T10:25:00+00:00",
  "expires_in": 600,
  "phone": false,
  "this_device": true,
  "container": false,
  "error": null,
  "warning": null
}
```

- `enabled` — non-loopback bind **and** a token are active.
- `managed` — a desktop supervisor can toggle access from the UI. False for
  `stow serve` and Docker; those use `STOW_HOST`/`STOW_TOKEN`.
- `reason` — `token_required`, `phone_access_off`, or `null`.
- `phone` — the request came from a non-loopback address.
- `this_device` — the request carried a pairing cookie.
- `qr` — a self-contained SVG data URI (safe for the CSP `img-src data:` rule).
- `error` — a user-safe explanation when no address could be found or a rebind
  failed.
- `warning` — a user-safe configuration warning, currently when Stow detects it
  is running inside WSL without `STOW_PUBLIC_HOST`. The UI shows it above the
  actions.

Responses send `Cache-Control: no-store` and `X-Robots-Tag: noindex`.

### `POST /api/pairing/code`

Rotates the code immediately and returns the same payload with `202`. The
previous QR stops working.

### `POST /api/pairing/enable`

Desktop-managed installs only; enables phone access, generates a token if
needed, rebinds the server, sets the auth cookie on the response, and returns the
status payload with `202`. Returns `409 pairing_unavailable` when Stow was
started with explicit `STOW_HOST`/`STOW_TOKEN`, or when called from a phone.

### `POST /api/pairing/disable`

Desktop-managed installs only; returns Stow to loopback-only, clears the saved
token, expires the cookie, and returns the status payload with `202`. If the
rebind fails, the previous mode is restored and `error` explains it.

### `POST /api/pairing/disconnect`

Clears the caller's auth cookie and returns `204`. Used by **Forget this
device** on a phone.

### `GET /pair/<code>` (HTML)

Public by design. On success: `303` to `/` with `Set-Cookie: stow_token=...;
HttpOnly; SameSite=Lax; Path=/`. The code is consumed atomically. Expired, used,
or disabled tokens render a small explanatory page with HTTP `410`.

---

## Error envelope

```json
{
  "error": {
    "code": "invalid_url",
    "message": "That link isn't a YouTube video or playlist.",
    "hint": "Paste a watch, share, or playlist link."
  }
}
```

- `message` is safe to show to a user.
- `hint` is optional and safe.
- Raw exception text is logged, never returned.

### Codes and HTTP status

| Code | HTTP | Meaning |
|---|---|---|
| `bad_request` | 400 | Malformed JSON/body |
| `invalid_url` | 400 | Not an allowed URL (YouTube-only unless the Other sites toggle or `STOW_ALLOW_ANY_URL=1` is on) |
| `unsupported_url` | 422 | yt-dlp does not support the URL |
| `unavailable` | 422 | Video/playlist unavailable |
| `private` | 422 | Private/login-required content |
| `age_restricted` | 422 | Needs cookies/sign-in |
| `bot_check` | 422 | YouTube asked for a sign-in check |
| `forbidden` | 422 | YouTube refused (403) |
| `ffmpeg_missing` | 422 | Merge/audio extraction unavailable |
| `disk_full` | 422 | Not enough disk space |
| `resolve_failed` | 422 | Other metadata failure |
| `no_media` | 422 | Link resolved but contains no downloadable video (text/photo post or login-gated media) |
| `format_unavailable` | 422 | No format matched the requested quality |
| `download_failed` | 422 | Other download failure |
| `invalid_quality` | 422 | Unknown preset or bad custom selector |
| `invalid_playlist_items` | 422 | Bad selection syntax |
| `invalid_path` | 400 | Unsafe library path (traversal/symlink escape) |
| `unauthorized` | 401 | Missing/wrong token |
| `pairing_unavailable` | 409 | Phone access cannot be changed in this mode or from this device |
| `local_only` | 403 | Settings can only be changed from the computer running Stow |
| `not_found` | 404 | Unknown job/file/route |
| `conflict` | 409 | Illegal state transition (e.g. cancel a completed job) |
| `payload_too_large` | 413 | Body over the limit |
| `internal_error` | 500 | Unexpected failure |
| `worker_unavailable` | 503 | Worker is disabled or stopped |
| `timeout` | 504 | Upstream took too long |

---

## Health

### `GET /api/health`

Public (no token). Minimal; no filesystem paths.

```json
{
  "status": "ok",
  "app": "stow",
  "version": "0.4.0",
  "ytdlp": "2026.12.01",
  "ffmpeg": true,
  "worker": true
}
```

- `status`: `ok` or `degraded` (worker dead or ffmpeg missing).
- Used by Docker healthcheck and the first-run UI.

---

## Updates

### `GET /api/updates`

Requires token if configured. On-demand only; no background or startup calls.

```json
{
  "status": "ok",
  "checked_at": "2026-12-06T12:00:00Z",
  "stow": {
    "current": "0.3.0",
    "latest": "v0.4.0",
    "update_available": true,
    "url": "https://github.com/Igboke/stow/releases/tag/v0.4.0",
    "error": null
  },
  "ytdlp": {
    "current": "2026.12.01",
    "latest": "2026.12.10",
    "update_available": true,
    "url": "https://pypi.org/project/yt-dlp/",
    "error": null
  }
}
```

- `status`: `ok`, `partial`, or `unavailable`.
- Each provider is checked independently; `error` is a safe message and `latest`
  is `null` when that feed could not be read.
- `update_available` compares numeric version components, so `v0.3.0`,
  `0.3.0`, and date-style yt-dlp versions all work.
- The endpoint reports versions and links only. It never downloads, replaces,
  or restarts Stow.

---

## Settings / environment

### `GET /api/settings`

Requires token if configured.

```json
{
  "version": "0.5.0",
  "ytdlp": "2026.12.01",
  "ffmpeg": true,
  "worker": true,
  "max_jobs": 1,
  "allow_any_url": false,
  "local": true,
  "cookies": {
    "configured": true,
    "updated_at": "2026-12-08T09:14:02Z",
    "managed": true
  },
  "data_dir": "/data",
  "downloads_dir": "/downloads",
  "disk": {
    "free_bytes": 133143986176,
    "total_bytes": 256060514304
  }
}
```

- Paths are shown in the UI footer so the user knows where files go.
- `allow_any_url` reflects the runtime switch. When true, `/api/resolve` and
  `/api/jobs` accept public non-YouTube URLs supported by yt-dlp.
- `local` is true when the request came from loopback. The Settings gear is
  hidden when false.
- `cookies` reports status only. `updated_at` is the file mtime in UTC or
  `null`, `managed` is false when `STOW_COOKIES_FILE` owns the source, and the
  file contents are never returned.
- Theme is client-side (`localStorage`), not an API setting.

### `PATCH /api/settings`

Editable from loopback only. Requires the token when one is configured.

```json
{ "allow_any_url": true }
```

Returns the same payload as `GET /api/settings`. The choice is saved in
`desktop.json` and applied to later requests and restarts. A non-loopback
request returns `403 local_only`.

### `POST /api/settings/cookies`

Editable from loopback only. Multipart form field `file` containing a Netscape
`cookies.txt` (maximum 512 KB). The import is validated, written atomically to
`<data dir>/cookies.txt` with `0600`, and used by the next resolve/download
without a restart.

```bash
curl -F "file=@cookies.txt" http://127.0.0.1:8080/api/settings/cookies
```

```json
{
  "cookies": {
    "configured": true,
    "updated_at": "2026-12-08T09:14:02Z",
    "managed": true
  }
}
```

- Empty, oversized, non-UTF-8, or malformed files return `400 bad_request`.
- When `STOW_COOKIES_FILE` points elsewhere, returns `409 conflict` and leaves
  that file untouched.
- The response never contains cookie names, values, or the path.

### `DELETE /api/settings/cookies`

Editable from loopback only. Removes the managed `<data dir>/cookies.txt`.
Returns `204`, and is idempotent. An externally managed source returns
`409 conflict`.

---

## Resolve

### `POST /api/resolve`

Turn a URL into a video or playlist description. Does not download.

**Request**

```json
{
  "url": "https://www.youtube.com/watch?v=abc123",
  "mode": "auto"
}
```

| Field | Type | Required | Notes |
|---|---|---|---|
| `url` | string | yes | Max 2048 chars; must pass the YouTube allowlist |
| `mode` | `"auto" \| "video" \| "playlist"` | no | Default `auto` |

**Behaviour**

- Pure video URL → video.
- Pure playlist URL → playlist.
- Watch URL with `list=` (ambiguous) → video by default, with `available_modes: ["video", "playlist"]`. The UI shows the Video/Playlist toggle; choosing Playlist calls this endpoint again with `"mode": "playlist"`.
- `mode: "video"` on a playlist URL → 422 `invalid_url`.
- `mode: "playlist"` on a pure video URL → 422 `invalid_url`.
- Playlists are resolved flat; up to **500** entries are returned. `truncated: true` means more exist; the UI offers “Download all” (omit `playlist_items`) after a warning.

**Video response**

```json
{
  "kind": "video",
  "id": "abc123",
  "title": "A video title",
  "channel": "Channel name",
  "duration": 724,
  "thumbnail": "https://i.ytimg.com/vi/abc123/hqdefault.jpg",
  "webpage_url": "https://www.youtube.com/watch?v=abc123",
  "available_modes": ["video"],
  "is_live": false,
  "age_limit": 0,
  "presets": [
    { "id": "best", "label": "Best available", "height": null, "filesize": null },
    { "id": "1080", "label": "1080p", "height": 1080, "filesize": 184000000 },
    { "id": "720",  "label": "720p",  "height": 720,  "filesize": 92000000 },
    { "id": "480",  "label": "480p",  "height": 480,  "filesize": 41000000 },
    { "id": "audio","label": "Audio only (M4A)", "height": null, "filesize": 12000000 },
    { "id": "custom","label": "Custom format…", "height": null, "filesize": null }
  ],
  "formats": [
    {
      "id": "137",
      "ext": "mp4",
      "resolution": "1920x1080",
      "height": 1080,
      "fps": 30,
      "vcodec": "avc1.640028",
      "acodec": "none",
      "filesize": 150000000,
      "note": "1080p video only"
    },
    {
      "id": "140",
      "ext": "m4a",
      "resolution": "audio only",
      "height": null,
      "fps": null,
      "vcodec": "none",
      "acodec": "mp4a.40.2",
      "filesize": 12000000,
      "note": "medium audio"
    }
  ]
}
```

- `duration` is seconds.
- `filesize` is bytes; may be `null` when unknown.
- `presets[].filesize` is approximate; the UI renders it with “~”.
- `formats` is for the advanced custom selector, not the main picker.

**Playlist response**

```json
{
  "kind": "playlist",
  "id": "PLabc123",
  "title": "Playlist title",
  "channel": "Channel name",
  "count": 12,
  "duration": 8048,
  "thumbnail": "https://i.ytimg.com/vi/abc123/hqdefault.jpg",
  "webpage_url": "https://www.youtube.com/playlist?list=PLabc123",
  "available_modes": ["playlist"],
  "entries": [
    {
      "index": 1,
      "id": "abc123",
      "title": "First video",
      "duration": 724,
      "thumbnail": "https://i.ytimg.com/vi/abc123/hqdefault.jpg",
      "url": "https://www.youtube.com/watch?v=abc123"
    }
  ],
  "truncated": false
}
```

- Entry `index` is **1-based** and matches yt-dlp's `playlist_items` syntax.
- Entries may have `duration: null` if flat extraction did not provide it.
- `thumbnail` may be `null`; the UI shows a neutral frame.

**Errors**

- 400 `invalid_url`
- 422 `unsupported_url`, `unavailable`, `private`, `age_restricted`, `bot_check`, `forbidden`, `resolve_failed`, `no_media`
- 504 `timeout`

---

## Jobs

### `POST /api/jobs`

Create a download job. Returns `202 Accepted`.

**Request**

```json
{
  "url": "https://www.youtube.com/playlist?list=PLabc123",
  "kind": "playlist",
  "quality": "1080",
  "custom_format": null,
  "playlist_items": "1,3,5-7",
  "options": {
    "skip_existing": true,
    "write_thumbnail": false,
    "embed_metadata": false
  }
}
```

| Field | Type | Required | Notes |
|---|---|---|---|
| `url` | string | yes | YouTube allowlist; canonicalized server-side |
| `kind` | `"video" \| "playlist"` | yes | Must match the URL; video uses `noplaylist` |
| `title` | string? | no | Resolved title shown in the queue; max 500 chars |
| `quality` | preset | yes | `best`, `1080`, `720`, `480`, `audio`, `custom` |
| `custom_format` | string? | if quality=custom | yt-dlp selector, max 200 chars, strict charset |
| `playlist_items` | string? | no | e.g. `1,3,5-7`; 1-based; max 2000 chars |
| `options.skip_existing` | bool | no | Default `true` for retries |
| `options.write_thumbnail` | bool | no | Default `false` |
| `options.embed_metadata` | bool | no | Default `false` |

`playlist_items` is rejected for `kind: "video"`.

**Response**

```json
{
  "job": {
    "id": "9f2c...",
    "url": "https://www.youtube.com/playlist?list=PLabc123",
    "kind": "playlist",
    "quality": "1080",
    "custom_format": null,
    "playlist_items": "1,3,5-7",
    "status": "queued",
    "progress": 0,
    "speed": null,
    "eta": null,
    "downloaded_bytes": null,
    "total_bytes": null,
    "current_title": null,
    "current_index": null,
    "total_items": 12,
    "cancel_requested": false,
    "error": null,
    "created_at": "2026-12-03T14:05:09Z",
    "started_at": null,
    "finished_at": null
  }
}
```

**Errors**

- 400 `bad_request`
- 422 `invalid_url`, `invalid_quality`, `invalid_playlist_items`, `disk_full`
- 503 `worker_unavailable` (if the worker is disabled)

---

### `GET /api/jobs`

```json
{
  "jobs": [ { "...job..." } ],
  "active": 1,
  "queued": 2
}
```

Query parameters:

| Param | Default | Notes |
|---|---|---|
| `limit` | 50 | 1–200 |
| `status` | all | `queued`, `running`, `completed`, `failed`, `cancelled`, or `active` (queued+running) |

Newest first by `created_at`.

---

### `GET /api/jobs/:id`

Returns one job. 404 `not_found` if unknown.

```json
{
  "job": {
    "id": "9f2c...",
    "status": "running",
    "progress": 42.5,
    "speed": 4300000,
    "eta": 38,
    "downloaded_bytes": 72000000,
    "total_bytes": 169000000,
    "current_title": "Third video",
    "current_index": 3,
    "total_items": 7,
    "error": null,
    "...": "other fields as above"
  }
}
```

- `progress` is 0–100, playlist-aware.
- `speed` is bytes/second.
- `eta` is seconds.
- `error` is `null` or `{ "code", "message", "hint"? }`.

---

### `POST /api/jobs/:id/cancel`

- Allowed for `queued` and `running`.
- Queued → `cancelled` immediately.
- Running → `cancel_requested=true`; the worker stops at the next progress tick and transitions to `cancelled`.
- Returns `202` with the job.
- 409 `conflict` if the job is already terminal.

```json
{ "job": { "...": "...", "status": "running", "cancel_requested": true } }
```

The UI shows “Cancelling…”.

---

### `POST /api/jobs/:id/retry`

- Allowed for `failed`, `cancelled`, and `interrupted` failures.
- Resets the same job: `status=queued`, `progress=0`, error cleared, timestamps cleared.
- Keeps the job ID; uses the per-job archive to skip completed playlist items.
- Returns `202` with the job.
- 409 `conflict` if the job is queued/running/completed.

---

### `DELETE /api/jobs/:id`

- Allowed for terminal jobs (`completed`, `failed`, `cancelled`).
- Removes the job row and its archive file.
- **Does not delete library files**; files are managed via `/api/library`.
- 204 on success; 409 if active.

---

## Library

### `GET /api/library`

```json
{
  "files": [
    {
      "id": "c1a2...",
      "job_id": "9f2c...",
      "title": "First video",
      "filename": "First video [abc123].mp4",
      "relative_path": "Playlist title/01 - First video [abc123].mp4",
      "size": 184000000,
      "mime": "video/mp4",
      "created_at": "2026-12-03T14:12:40Z",
      "download_url": "/api/library/c1a2.../file"
    }
  ],
  "total_size": 184000000,
  "free_space": 133143986176
}
```

- Missing files (deleted outside Stow) are skipped and logged; the DB row is marked stale on the next scan.
- Files are sorted newest first.

---

### `GET /api/library/:id/file`

Returns the file as an attachment.

- `Content-Type`: stored MIME (e.g. `video/mp4`).
- `Content-Disposition: attachment; filename*=UTF-8''...`
- Supports conditional requests; range support is best-effort.
- 404 `not_found` if the record or file is missing.
- 400 `invalid_path` if the resolved path escapes the downloads root.

---

### `DELETE /api/library/:id`

- Deletes the file, the DB row, and an empty playlist folder.
- Never follows symlinks; never deletes outside the downloads root.
- 204 on success; 404 if unknown; 400 `invalid_path` if unsafe.

---

## Example flows

### Single video

```bash
curl -s http://127.0.0.1:8080/api/resolve \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://youtu.be/abc123"}'

curl -s http://127.0.0.1:8080/api/jobs \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://youtu.be/abc123","kind":"video","quality":"1080"}'

curl -s http://127.0.0.1:8080/api/jobs/<id>
```

### Playlist subset

```bash
curl -s http://127.0.0.1:8080/api/resolve \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://www.youtube.com/playlist?list=PLabc123","mode":"playlist"}'

curl -s http://127.0.0.1:8080/api/jobs \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://www.youtube.com/playlist?list=PLabc123","kind":"playlist","quality":"720","playlist_items":"2,5-7"}'
```

### Cancel

```bash
curl -s -X POST http://127.0.0.1:8080/api/jobs/<id>/cancel
```

### Download a file

```bash
curl -OJ http://127.0.0.1:8080/api/library/<id>/file
```

---

## Limits and validation

| Limit | Value |
|---|---|
| URL length | 2048 chars |
| JSON body | 64 KB |
| Cookie import request | 576 KB (multipart overhead; file cap below) |
| Cookie file | 512 KB |
| Playlist entries resolved | 500 (truncated flag beyond) |
| `playlist_items` length | 2000 chars |
| Custom format length | 200 chars |
| Custom format charset | `A-Za-z0-9+_./\[\]=<>:-` |
| Library page size | 500 files (v0.1; paginate later) |

- Unknown JSON fields are rejected (`extra="forbid"`) to catch typos.
- Booleans must be real booleans, not `"true"`.
- URLs are canonicalized before storage; the original is not trusted.

---

## Future endpoints (not in v0.1)

- `PATCH /api/settings` — additional keys such as `max_jobs` and `skip_existing`.
- `POST /api/jobs/:id/pause` / `resume` (yt-dlp resume is file-based; pausing is not trivial).
- `GET /api/library/:id/thumbnail` — cached thumbnail for the library.
- `POST /api/library/:id/reveal` — desktop-only “open folder”.
- `GET /api/events` — SSE progress stream (if polling is ever insufficient).
