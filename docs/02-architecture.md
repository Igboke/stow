# 02 — Architecture

## Goals

- **Modular monolith.** One deployable process, clean internal boundaries, no microservices.
- **Deterministic tests.** The web/UI layer never talks to YouTube directly; the download engine sits behind a protocol and can be faked.
- **Local-first.** No cloud services, no Redis, no external database, no telemetry.
- **Boring and durable.** SQLite + a worker thread + standard library where possible.
- **Packaging-friendly.** The same code runs under Docker, PyInstaller, and `uv run` without changes.

## Principles

1. **Dependencies point inward.** `domain` knows nothing about Flask, SQLite, or yt-dlp. `services` depend on domain types and ports. `infra` implements ports. `web` is a delivery mechanism.
2. **The composition root is explicit.** `create_app()` receives a config and optional collaborators; tests inject fakes.
3. **No hidden globals.** No module-level mutable state. The worker and repositories are owned by the app.
4. **Every external effect is behind a port.** Downloading, clock, disk, file storage, and persistence are interfaces.
5. **Fail visibly.** Errors become typed domain errors with a code, a user message, and an optional hint.
6. **One job at a time by default.** Predictable bandwidth/disk; configurable but not encouraged.

---

## Context

```
┌──────────────────────────────────────────────────────────────────┐
│                         User's computer                          │
│                                                                  │
│   Browser (Chrome/Edge/Firefox/Safari)                           │
│      │  HTTP, same origin                                        │
│      ▼                                                           │
│   Stow web process (Waitress, 127.0.0.1:8080)                    │
│      ├── Flask routes / API                                      │
│      ├── Job worker thread ──► yt-dlp ──► YouTube                │
│      │                          └──────► ffmpeg (local merge)    │
│      ├── SQLite (data/stow.db)                                   │
│      └── Downloads (downloads/)                                  │
│                                                                  │
│   Everything except YouTube requests stays on this machine.      │
└──────────────────────────────────────────────────────────────────┘
```

No cloud. No accounts. No outbound calls except what yt-dlp makes to the source.

---

## Module layout

```
src/stow/
├── __init__.py              # version
├── __main__.py              # python -m stow
├── cli.py                   # `stow serve` (including --lan)
├── desktop.py               # standalone entrypoint, live server supervisor
├── desktop_settings.py      # persisted phone-access choice
├── config.py                # env parsing, paths, defaults
├── logging.py               # structured logging setup
│
├── domain/                  # pure logic, no I/O
│   ├── models.py            # VideoInfo, PlaylistInfo, FormatInfo, Job, FileRecord
│   ├── enums.py             # JobStatus, JobKind, QualityPreset, ErrorCode
│   ├── urls.py              # classify + validate + normalize URLs
│   ├── formats.py           # quality presets → yt-dlp selectors
│   ├── progress.py          # playlist-aware progress aggregation
│   └── errors.py            # StowError hierarchy
│
├── ports/                   # protocols the services depend on
│   ├── downloader.py        # Downloader protocol
│   ├── repository.py        # JobRepository, FileRepository protocols
│   ├── files.py             # FileStore protocol
│   └── system.py            # Clock, DiskInfo protocols
│
├── services/
│   ├── resolve.py           # URL → VideoInfo / PlaylistInfo
│   ├── jobs.py              # enqueue, claim, transition, cancel, retry
│   ├── worker.py            # background loop, progress bridge, completion
│   └── library.py           # list, resolve download, delete
│
├── infra/
│   ├── ytdlp_downloader.py  # yt-dlp adapter (the only yt_dlp import)
│   ├── sqlite.py            # connection factory, migrations
│   ├── job_repository.py    # SQLite job store
│   ├── file_repository.py   # SQLite file store
│   ├── file_store.py        # safe paths, atomic writes, disk usage
│   └── system.py            # real clock/disk implementations
│
└── web/
    ├── __init__.py          # blueprint registration
    ├── api.py               # JSON endpoints
    ├── pairing.py           # QR codes, cookie auth, LAN detection, /pair
    ├── security.py          # token guard
    ├── schemas.py           # Pydantic request/response models
    ├── pages.py             # GET / shell
    ├── errors.py            # error handlers → JSON envelope
    ├── templates/
    │   ├── index.html
    │   └── pair.html
    └── static/
        ├── css/app.css
        ├── js/api.js
        ├── js/app.js
        ├── js/pairing.js
        └── fonts/*.woff2
```

**Dependency rule**

```
web ──────► services ──────► domain
 │              │
 │              ▼
 └──────────► ports ◄────── infra
                            │
                            └── implements ports
```

`domain` imports only the standard library. `infra` is the only place that imports `yt_dlp`, `sqlite3`, or `flask` (Flask only in `web`).

---

## Ports

```python
# ports/downloader.py
class Downloader(Protocol):
    def resolve(self, url: str) -> VideoInfo | PlaylistInfo: ...
    def download(
        self,
        request: DownloadRequest,
        on_progress: Callable[[ProgressUpdate], None],
        is_cancelled: Callable[[], bool],
    ) -> DownloadResult: ...
    def version(self) -> str: ...
```

```python
# ports/repository.py
class JobRepository(Protocol):
    def add(self, job: Job) -> Job: ...
    def get(self, job_id: str) -> Job | None: ...
    def list(self, limit: int = 50) -> list[Job]: ...
    def claim_next(self) -> Job | None: ...
    def update(self, job: Job) -> None: ...
    def request_cancel(self, job_id: str) -> bool: ...
    def reset_interrupted(self) -> int: ...


class FileRepository(Protocol):
    def add_many(self, files: list[FileRecord]) -> None: ...
    def list(self) -> list[FileRecord]: ...
    def get(self, file_id: str) -> FileRecord | None: ...
    def delete(self, file_id: str) -> None: ...
```

```python
# ports/files.py
class FileStore(Protocol):
    def safe_path(self, relative: str) -> Path: ...
    def register(self, job: Job, paths: list[Path]) -> list[FileRecord]: ...
    def delete(self, record: FileRecord) -> None: ...
    def free_space(self) -> int: ...
    def disk_usage(self) -> int: ...
```

`Clock` and `DiskInfo` are tiny protocols so job timestamps and free-space warnings are testable.

---

## Domain model

### Enums

```python
class JobKind(StrEnum):
    VIDEO = "video"
    PLAYLIST = "playlist"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class QualityPreset(StrEnum):
    BEST = "best"
    P1080 = "1080"
    P720 = "720"
    P480 = "480"
    AUDIO = "audio"
    CUSTOM = "custom"
```

### Job

| Field | Type | Notes |
|---|---|---|
| `id` | str | UUID4 hex |
| `url` | str | canonical URL |
| `kind` | JobKind | video/playlist |
| `title` | str? | resolved title, shown in the queue |
| `quality` | QualityPreset | preset |
| `custom_format` | str? | required when `quality=custom` |
| `playlist_items` | str? | yt-dlp syntax, e.g. `1,3,5-7` |
| `status` | JobStatus | state machine |
| `progress` | float | 0–100, playlist-aware |
| `speed` | int? | bytes/s |
| `eta` | int? | seconds |
| `downloaded_bytes` | int? | current item |
| `total_bytes` | int? | current item, may be approximate |
| `current_title` | str? | current item title |
| `current_index` | int? | 1-based playlist index |
| `total_items` | int? | playlist size |
| `output_dir` | str? | relative to downloads root |
| `error_code` | str? | stable code |
| `error_message` | str? | user-facing |
| `cancel_requested` | bool | cooperative |
| `created_at` | datetime | UTC |
| `started_at` | datetime? | UTC |
| `finished_at` | datetime? | UTC |

### FileRecord

| Field | Type | Notes |
|---|---|---|
| `id` | str | UUID4 hex |
| `job_id` | str | origin job |
| `relative_path` | str | from downloads root; never absolute |
| `title` | str | display title |
| `size` | int | bytes |
| `mime` | str | guessed |
| `created_at` | datetime | UTC |

### State machine

```
                 enqueue
                    │
                    ▼
                ┌───────┐
                │ QUEUED│
                └───┬───┘
          claim     │
                    ▼
                ┌───────┐   cancel requested   ┌───────────┐
                │RUNNING├─────────────────────►│ CANCELLED │
                └───┬───┘                      └───────────┘
          success   │   failure
                    ▼
        ┌───────────┴───────────┐
        ▼                       ▼
   ┌──────────┐           ┌──────────┐
   │COMPLETED │           │  FAILED  │
   └──────────┘           └────┬─────┘
                               │ retry
                               ▼
                           ┌───────┐
                           │QUEUED │
                           └───────┘
```

Illegal transitions raise `InvalidTransition` and are covered by tests.

### Progress aggregation

For a playlist item `i` of `n` with item fraction `f`:

```
overall = ((i - 1) + f) / n * 100
```

`ProgressUpdate` carries both item and overall values so the UI can show “3 of 12” and a single bar. Missing totals fall back to indeterminate, never a fake percentage.

---

## Data flow

### 1. Resolve

```
Browser ──POST /api/resolve {url}──► ResolveService
                                      ├─ validate_url()  (domain/urls)
                                      ├─ Downloader.resolve()
                                      └─ normalize to VideoInfo/PlaylistInfo
Browser ◄──────── JSON ───────────────┘
```

- Playlist resolution uses `extract_flat="in_playlist"` so it is fast and does not resolve every video.
- Video resolution extracts formats; normalized to a small `FormatInfo` list plus preset availability.
- The raw yt-dlp dict never reaches the web layer.

### 2. Enqueue

```
POST /api/jobs → JobService.create()
                  ├─ validate URL/quality/items
                  ├─ Job(status=QUEUED)
                  ├─ repository.add()
                  └─ worker.wake()
```

Returns `202 Accepted` with the job. Duplicate active URLs are allowed; the UI can warn, but the user may intentionally download a different quality.

### 3. Download

```
Worker loop
  ├─ job = repository.claim_next()      # atomic UPDATE ... RETURNING
  ├─ status = RUNNING
  ├─ downloader.download(request, on_progress, is_cancelled)
  │     ├─ yt-dlp progress hook → ProgressUpdate
  │     │     ├─ runtime registry (latest, lock-protected)
  │     │     └─ repository.update() throttled to 4/s
  │     ├─ cancel flag checked in hook → raise DownloadCancelled
  │     └─ result paths
  ├─ file_store.register(job, paths)
  └─ status = COMPLETED | FAILED | CANCELLED
```

### 4. Library

```
GET /api/library          → repository.list() + size/mtime refresh
GET /api/library/:id/file → FileStore.safe_path() + send_file(as_attachment)
DELETE /api/library/:id   → FileStore.delete() + repository.delete()
```

Delete is explicit and confirmed in the UI. No automatic deletion of user files.

---

## Worker design

- One daemon thread started by the app factory unless `STOW_WORKER=0` (tests/CLI tools).
- DB-backed queue; no in-memory job loss.
- `threading.Event` wakes the worker on enqueue and on shutdown.
- `claim_next()` uses a single SQL statement so a second worker could be added later without races.
- Progress is written to an in-memory registry for fast reads and to SQLite at most 4×/second.
- Cancellation is cooperative: a per-job `threading.Event`; the yt-dlp progress hook checks it and raises `DownloadCancelled`.
- On shutdown: stop event set, current job gets `cancel_requested`, thread joined with a timeout. If it does not stop, the process exits; the next start marks it interrupted.
- On startup: `reset_interrupted()` turns `RUNNING` rows into `FAILED` with `error_code=interrupted`, preserving partial files. The UI offers Retry; yt-dlp's default resume continues `.part` files.

### Retry semantics

- Retry creates a **new job** referencing the same URL/preset, or resets the existing job to `QUEUED`? Decision: reset the same job to `QUEUED`, clear error/progress, keep the ID so the UI can follow it. Partial files stay; `--continue` resumes.
- A completed item inside a failed playlist is skipped only if `skip_existing` is enabled (default on for retries). Implemented via yt-dlp `download_archive` per job output folder, or by checking existing final files. Prefer `download_archive` at `data/archives/<job_id>.txt` so retries skip completed items deterministically.

---

## Persistence

SQLite, WAL mode, foreign keys on, busy timeout 5 s.

```sql
PRAGMA user_version = 3;

CREATE TABLE jobs (
  id                TEXT PRIMARY KEY,
  url               TEXT NOT NULL,
  kind              TEXT NOT NULL,
  title             TEXT,
  quality           TEXT NOT NULL,
  custom_format     TEXT,
  playlist_items    TEXT,
  status            TEXT NOT NULL,
  progress          REAL NOT NULL DEFAULT 0,
  speed             INTEGER,
  eta               INTEGER,
  downloaded_bytes  INTEGER,
  total_bytes       INTEGER,
  current_title     TEXT,
  current_index     INTEGER,
  total_items       INTEGER,
  output_dir        TEXT,
  error_code        TEXT,
  error_message     TEXT,
  error_hint        TEXT,
  cancel_requested  INTEGER NOT NULL DEFAULT 0,
  created_at        TEXT NOT NULL,
  started_at        TEXT,
  finished_at       TEXT
);

CREATE INDEX idx_jobs_status_created ON jobs(status, created_at);

CREATE TABLE files (
  id             TEXT PRIMARY KEY,
  job_id         TEXT NOT NULL REFERENCES jobs(id) ON DELETE SET NULL,
  relative_path  TEXT NOT NULL UNIQUE,
  title          TEXT NOT NULL,
  size           INTEGER NOT NULL,
  mime           TEXT NOT NULL,
  created_at     TEXT NOT NULL
);

CREATE INDEX idx_files_created ON files(created_at DESC);

CREATE TABLE settings (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
```

- Migrations are numbered SQL files (`migrations/001_init.sql`) applied in a transaction using `PRAGMA user_version`.
- One connection per thread (`sqlite3.connect(..., check_same_thread=False)` is avoided; use a small connection factory and close per operation, or thread-local connections).
- Datetimes stored as ISO-8601 UTC strings for portability.
- The `settings` table is reserved for future server-side preferences. Local UI preferences (the **Other sites** toggle, phone access, and the phone token) live in a private `desktop.json` in the data directory; theme stays in `localStorage`.

---

## Download adapter

`infra/ytdlp_downloader.py` is the only module that imports `yt_dlp`.

### Resolve options

```python
{
    "quiet": True,
    "no_warnings": True,
    "noplaylist": kind == "video",
    "extract_flat": "in_playlist" if playlist else False,
    "skip_download": True,
    "cachedir": False,  # deterministic, no shared cache surprises
}
```

### Download options

```python
{
    "outtmpl": template,
    "format": selector,
    "merge_output_format": "mp4",
    "windowsfilenames": True,
    "trim_file_name": 120,
    "continuedl": True,
    "retries": 10,
    "fragment_retries": 10,
    "concurrent_fragment_downloads": 4,
    "ignoreerrors": kind == "playlist",
    "noplaylist": kind == "video",
    "yes_playlist": kind == "playlist",
    "playlist_items": request.playlist_items,
    "download_archive": archive_path,
    "progress_hooks": [hook],
    "postprocessor_hooks": [pp_hook],
    "logger": adapter_logger,
    "quiet": True,
    "no_warnings": True,
}
```

- **Single video template:** `%(title)s [%(id)s].%(ext)s`
- **Playlist template:** `%(playlist_title)s/%(playlist_index)02d - %(title)s [%(id)s].%(ext)s`
- **Height presets:** `bestvideo[height<=N]+bestaudio/best[height<=N]/best`. The trailing `best` keeps generic sites working when they omit height metadata or expose only progressive formats.
- **Audio preset:** `format="bestaudio/best"` + `FFmpegExtractAudio` (`preferredcodec="m4a"`, `preferredquality="0"`). MP3 is a later option.
- **Custom format:** raw yt-dlp selector, validated against a conservative regex (`[A-Za-z0-9+_./\[\]=<>:-]+`) to avoid option injection.
- **ffmpeg:** resolved from `STOW_FFMPEG` or the bundled binary; the adapter checks `ffmpeg -version` at startup and reports `ffmpeg: false` in `/api/health` if missing.

### Error mapping

| yt-dlp signal | Domain code | User message |
|---|---|---|
| `Unsupported URL` | `unsupported_url` | “That link isn’t a YouTube video or playlist.” |
| `Video unavailable` | `unavailable` | “YouTube says this video is unavailable.” |
| `No video could be found` | `no_media` | “No downloadable video was found in that link.” (text/photo post or login-gated media) |
| `Private video` | `private` | “This video is private. You’ll need access to it.” |
| `Sign in to confirm` | `bot_check` | “YouTube asked for a sign-in check. Try again, or update Stow.” |
| `Requested format is not available` | `format_unavailable` | “The site didn’t offer a matching quality.” |
| `403` / `Forbidden` | `forbidden` | “YouTube refused the download. Try again in a moment.” |
| `ffmpeg` missing | `ffmpeg_missing` | “The video merger is missing. Reinstall Stow.” |
| Disk full / `ENOSPC` | `disk_full` | “There isn’t enough space. Free some disk and retry.” |
| Anything else | `download_failed` | “The download failed. Check your connection and retry.” |

Raw exception text is logged, never shown verbatim (it can contain paths/URLs). Resolve and download both install the adapter logger, so yt-dlp diagnostics are formatted by Stow instead of printing raw `ERROR:` lines to stderr.

---

## Security

### URL validation (SSRF)

- Default allowlist by host: `youtube.com`, `www.youtube.com`, `m.youtube.com`, `music.youtube.com`, `youtu.be`, `youtube-nocookie.com`, `www.youtube-nocookie.com`.
- Require `http`/`https`; reject credentials, ports other than 80/443, IP literals, `localhost`, `.local`, and private/reserved addresses.
- Normalize YouTube links to a canonical watch/playlist URL before storing.
- `STOW_ALLOW_ANY_URL=1` (or the desktop **Other sites** toggle) enables generic
  public URLs for sites supported by yt-dlp. The validator still rejects IP
  literals, local suffixes, credentials, non-standard ports, and any hostname
  that resolves to a non-global address. DNS is checked before handing the URL
  to yt-dlp; this is a best-effort SSRF guard, not a full defense against DNS
  rebinding. Generic URLs are therefore a trusted-network opt-in, off by default.
- Generic URLs are stored as `UrlKind.UNKNOWN`; the engine inspects metadata to
  decide whether the link is a video or a playlist.

### Update checks

- `GET /api/updates` is the only release-network call. It runs when the user
  clicks **Check for updates**; there is no timer, startup check, or telemetry.
- Stow reads `https://api.github.com/repos/Igboke/stow/releases/latest` and
  compares `tag_name` with `stow.__version__`.
- yt-dlp reads `https://pypi.org/pypi/yt-dlp/json` and compares
  `info.version` with the installed engine version.
- Requests use a 6-second timeout and a `Stow/<version>` user agent. Failures
  are returned per provider as a safe message, so one outage does not hide the
  other result.
- The endpoint reports available versions and release links only. It never
  downloads, replaces, or restarts anything.

### Local binding

- Default host `127.0.0.1`. Docker publishes `127.0.0.1:8080:8080`.
- If `STOW_HOST` is non-loopback and `STOW_TOKEN` is empty, **refuse to start** with a clear message. LAN/phone access requires a token.
- `STOW_ALLOW_UNAUTHENTICATED_BIND=1` is the one explicit exception, used by the Docker image because the container must bind `0.0.0.0` for Docker to forward the published port. Compose still publishes only to `127.0.0.1`. Do not combine it with a public port mapping unless `STOW_TOKEN` is set.
- Optional token: accepted as `X-Stow-Token` header, `token` query parameter (for download links), or the `stow_token` cookie set by pairing. Compared with `hmac.compare_digest`.
- No CORS headers by default. Same-origin UI only.
- CSRF: JSON API, `SameSite=Lax` cookie, and a custom header/token for mutating requests when a token is set; loopback-only by default.

### Phone pairing

- `PairingManager` holds one in-memory code (18 random bytes, 10-minute TTL).
  A scan atomically consumes it and the `/pair/<code>` page sets the cookie.
- The QR encodes `http://<lan-ip>:<port>/pair/<code>`. Host candidates come from
  the default route and hostname records, excluding loopback, link-local,
  Docker/VirtualBox, and public addresses; `STOW_PUBLIC_HOST` pins the value.
- `DesktopRuntime` owns the Waitress server so phone access can rebind from
  `127.0.0.1` to `0.0.0.0` (and back) without restarting the process. The saved
  choice lives in `data/desktop.json`; explicit `STOW_HOST`/`STOW_TOKEN` wins.
- Toggling off rotates the token, so paired phones lose access immediately.
- A failed rebind restores the previous config and surfaces an error.

### Filesystem

- All file operations go through `FileStore.safe_path()`, which resolves and verifies the result is under the downloads root (no `..`, no absolute paths, no symlink escapes).
- Display names are derived from the basename; `Content-Disposition` uses Flask's `download_name`.
- Downloads root and data dir are created `0700`; files `0600` where the OS allows.
- No directory listing endpoint.
- Delete only removes files recorded in the DB and still under the root; empty playlist folders are pruned.

### Process

- No `shell=True`, no user-controlled command arguments. yt-dlp is called through its Python API; format selectors are validated.
- Non-root user in Docker; `no-new-privileges`.
- No secrets in logs. A cookie file is optional; desktop Settings can import
  one, but the route is loopback-only, the size is capped, and the file is
  written `0600`. Stow copies it to a private per-job snapshot, never logs its
  contents, and never returns it. yt-dlp writes refreshed cookies into that
  snapshot only, so the operator's export is never rewritten.

---

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `STOW_HOST` | `127.0.0.1` | Bind address |
| `STOW_PORT` | `8080` | Bind port |
| `STOW_TOKEN` | empty | Optional access token; required for non-loopback |
| `STOW_PUBLIC_HOST` | empty | Hostname/IP shown in the pairing QR when auto-detection picks the wrong adapter |
| `STOW_ALLOW_UNAUTHENTICATED_BIND` | `0` | Docker-only escape hatch for a container-internal `0.0.0.0` bind |
| `STOW_DATA_DIR` | platform default | SQLite, archives, logs, cookies |
| `STOW_DOWNLOAD_DIR` | platform default | Finished media |
| `STOW_FFMPEG` | bundled/`ffmpeg` | ffmpeg binary |
| `STOW_COOKIES_FILE` | `<data dir>/cookies.txt` | Optional Netscape cookie file for content that needs a signed-in session. The data-folder file is picked up automatically; this variable overrides it and makes the desktop import read-only (`managed: false`). Copied per job; never modified and never returned by the API |
| `STOW_MAX_JOBS` | `1` | Concurrent worker jobs |
| `STOW_WORKER` | `1` | Set `0` to disable the worker (tests/tools) |
| `STOW_ALLOW_ANY_URL` | `0` | Accept public URLs for other yt-dlp sites; still blocks private/local targets. A saved desktop Settings choice overrides it on later starts |
| `STOW_LOG_LEVEL` | `INFO` | Logging |
| `STOW_FAKE` | `0` | Use the fake downloader (tests/demo) |
| `STOW_FAKE_DELAY` | `0` | Seconds between fake progress ticks; for UI tests/demos |

Platform defaults:

| OS | Data | Downloads |
|---|---|---|
| Linux | `~/.local/share/Stow` | `~/Downloads/Stow` |
| macOS | `~/Library/Application Support/Stow` | `~/Downloads/Stow` |
| Windows | `%LOCALAPPDATA%\Stow` | `%USERPROFILE%\Downloads\Stow` |
| Docker | `/data` | `/downloads` |

A Netscape `cookies.txt` dropped in the data directory is used automatically,
including a file imported later through desktop Settings; `STOW_COOKIES_FILE`
overrides the location. A configured path that does not exist logs a warning and
is ignored so the app still starts. The default path is checked per job, so an
import needs no restart.

---

## Logging and observability

- Stdlib `logging`, one line per event, key=value style: `event=job.start job_id=... url=...`.
- Levels: `DEBUG` for yt-dlp internals (opt-in), `INFO` for lifecycle, `WARNING` for recoverable issues, `ERROR` for failures.
- Log to stdout in Docker; standalone also writes `data/stow.log` with rotation (1 MB × 3).
- `/api/health` returns app version, yt-dlp version, ffmpeg availability, worker alive, disk free.
- No metrics endpoint, no telemetry.

---

## Performance targets

| Operation | Target |
|---|---|
| Initial page load | < 300 ms locally, < 1 s TTI on a mid-range laptop |
| Resolve a single video | 1–5 s (network-bound) |
| Resolve a 100-item playlist (flat) | < 5 s |
| Progress UI update | ≤ 1 s poll interval |
| Job DB write | ≤ 4/s per job |
| Memory while idle | < 150 MB |
| Docker image | < 400 MB |
| Standalone binary | < 250 MB compressed |

---

## Future-proofing

- **Multiple workers:** `claim_next()` is atomic; increasing `STOW_MAX_JOBS` is safe once disk/bandwidth limits are enforced.
- **Separate worker process:** the service/repository boundary allows moving the worker out without changing the web layer.
- **Other frontends:** the JSON API is stable; a static Next.js export or mobile wrapper can be added later.
- **Other sites:** the desktop **Other sites** toggle and `STOW_ALLOW_ANY_URL` enable the generic URL path; a curated per-site allowlist could later replace or supplement it without changing the worker.
- **Cookies/PO tokens:** the adapter is the only place that changes; the job schema does not need to know.

---

## Architecture decisions

See [07-decisions.md](07-decisions.md) for the ADR records, including why Flask over Next.js, SQLite over Redis, and polling over WebSockets.
