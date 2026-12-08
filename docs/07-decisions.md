# 07 — Decisions (ADRs)

Lightweight Architecture Decision Records. Each entry states the context, the decision, and the consequences. Add a new ADR when a decision changes; do not rewrite history silently.

---

## ADR-001 — Local-first, no hosted backend

**Status:** accepted

**Context:** The owner wants a free tool for themselves and a friend. Hosted options fail on cost, timeouts, bandwidth, disk, or YouTube bot checks. A public downloader also carries abuse and ToS risk.

**Decision:** Stow runs on the user's computer. The only network calls are the requests yt-dlp makes to YouTube. There is no cloud database, no account system, and no telemetry.

**Consequences:**

- Free to run; uses the user's residential IP (best chance of YouTube working).
- Unlimited local disk/CPU; ffmpeg is bundled.
- The app is unavailable when the computer is off; the friend must install it.
- File sharing between users is manual (send a file, not a link).
- ToS risk is limited to personal use, but still exists; keep it private.

---

## ADR-002 — Flask + Jinja instead of Next.js

**Status:** accepted

**Context:** The original idea was a Next.js web app. The final product is a local, single-user tool distributed as a Docker image and a standalone executable. Next.js would add a Node runtime, a build step, and significant bundle size for a UI that is forms, lists, and polling.

**Decision:** Use Flask 3 + Jinja templates + small vanilla ES modules. The JSON API is separate and stable, so a future SPA (including a static Next.js export) can be added without changing the backend.

**Consequences:**

- One Python runtime in Docker and PyInstaller; no Node in production.
- Smaller image/binary; faster cold start; easier offline use.
- No React ecosystem or component library; the design system is hand-built CSS.
- If the UI grows into a complex SPA, revisit this decision with an ADR; the API already supports it.

**Alternatives considered:**

- Next.js server in the container: heavier, two processes, unnecessary SSR.
- Next.js static export served by Flask: possible, but adds a Node build for little benefit.
- FastAPI + React: more moving parts; the app is I/O-bound and a sync WSGI stack is simpler.

---

## ADR-003 — SQLite over Redis/Celery

**Status:** accepted

**Context:** Jobs must survive restarts and be processed in the background. A local single-user app does not need a message broker.

**Decision:** SQLite in WAL mode, with a `jobs` table as the queue and a single worker thread. Stdlib `sqlite3`; no ORM.

**Consequences:**

- Zero extra services; the database is one file in the data dir.
- Atomic claim via `UPDATE ... RETURNING`; easy to test.
- Not suitable for high concurrency; that is not a goal.
- Schema migrations are manual SQL files with `PRAGMA user_version`.

**Alternatives considered:**

- Redis + RQ/Celery: extra service, packaging pain, overkill.
- In-memory queue: loses jobs on restart.
- JSON files: race conditions, harder queries.

---

## ADR-004 — One worker by default

**Status:** accepted

**Context:** A personal downloader shares one internet connection and one disk. Parallel downloads compete for bandwidth and can trigger YouTube throttling.

**Decision:** One sequential worker by default; `STOW_MAX_JOBS` can raise it, but the UI does not encourage it.

**Consequences:**

- Predictable progress and disk usage.
- A long playlist blocks later single videos; the UI shows queue position.
- Cancellation and retries are simpler.
- Atomic `claim_next()` leaves room for more workers later.

---

## ADR-005 — Docker and PyInstaller as first-class distributions

**Status:** accepted

**Context:** The owner is comfortable with Docker; the friend is not. A single distribution path would exclude one of them.

**Decision:** Ship both. Docker for technical users/home servers; PyInstaller standalone builds for everyone else. The same app code and data model.

**Consequences:**

- Two build pipelines and two sets of docs.
- Docker gives reproducible ffmpeg and isolation.
- Standalone requires bundling ffmpeg and dealing with OS signing warnings.
- CI must test both.

**Alternatives considered:**

- Docker only: too much for the friend.
- Standalone only: less convenient for a home server.
- Electron/Tauri: more work, larger surface, no clear benefit.

---

## ADR-006 — YouTube host allowlist by default

**Status:** accepted; extended in v0.3 for opt-in non-YouTube sites

**Context:** A local web API that accepts arbitrary URLs can be abused for SSRF if exposed, and YouTube remains the primary product scope.

**Decision:** Validate and normalize URLs against a YouTube host allowlist by default. Reject credentials, non-standard ports, IP literals, Unicode lookalikes, and private hosts. `STOW_ALLOW_ANY_URL=1` is an explicit advanced opt-in for other public yt-dlp sites. The generic path still rejects IP literals, local suffixes, credentials, non-standard ports, and hostnames resolving to non-global addresses. It is a best-effort DNS guard, not a complete DNS-rebinding defense.

**Consequences:**

- Safer default; clearer errors.
- Users cannot paste a random site without changing config.
- Generic links use engine metadata to decide video vs playlist.
- The allowlist must be maintained if YouTube domains change.
- Enabling arbitrary URLs expands the outbound-request surface and should only be used on a trusted network.

---

## ADR-007 — Loopback by default; token required for LAN

**Status:** accepted (extended for phone pairing in v0.2)

**Context:** The app has no accounts. Binding to `0.0.0.0` without auth would expose downloads and the job API to the local network.

**Decision:** Bind `127.0.0.1` by default. Docker publishes `127.0.0.1:8080:8080`. If `STOW_HOST` is non-loopback, `STOW_TOKEN` is required; the app refuses to start otherwise. The token is checked on API and file routes. In v0.2 the standalone app can toggle LAN mode from the **Phone** panel: it generates a token, rebinds Waitress live, and shows a single-use QR code. The phone exchanges the code for an `HttpOnly`, `SameSite=Lax` cookie, so the token stays out of the address bar after pairing. The toggle is loopback-only; disabling rotates the token and revokes paired phones.

**Consequences:**

- Safe out-of-the-box.
- Phone/LAN access needs an explicit opt-in, a token, and a computer that stays awake.
- No user accounts, password reset, or server-side sessions to maintain.
- The pairing cookie is long-lived; **Forget this device** or turning access off is the revocation path.
- LAN traffic is plain HTTP; it is a trusted-home-network feature, not internet-facing security.
- The token is visible in the desktop launch URL once; the UI strips it and logs redact it. Download links still use `?token=`.

---

## ADR-008 — Bundle ffmpeg

**Status:** accepted

**Context:** High-quality YouTube downloads need separate video/audio streams merged. Relying on the host's ffmpeg breaks the “double-click and it works” promise.

**Decision:** Install ffmpeg in the Docker image and bundle a static ffmpeg binary in standalone builds. Resolve it via `STOW_FFMPEG` or the bundled path; report availability in `/api/health`.

**Consequences:**

- Merge works everywhere; no user setup.
- Image/binary size grows (~80 MB).
- Must comply with ffmpeg's license and include notices/source links.
- CI must fetch pinned binaries per OS/arch and verify checksums.

---

## ADR-009 — Polling over WebSockets/SSE

**Status:** accepted

**Context:** Progress updates are frequent but not real-time-critical. WebSockets add server complexity and are awkward behind some proxies; SSE ties up a worker connection.

**Decision:** The UI polls `/api/jobs` every 1 second while any job is active, with backoff when idle or on errors. Progress is persisted at ≤ 4 writes/second.

**Consequences:**

- Simple, robust, easy to test, works in every browser.
- Slight delay (≤ 1 s) and extra requests; negligible locally.
- No long-lived connections to manage.
- If sub-second progress is ever needed, add SSE behind a flag.

**Alternatives considered:**

- WebSocket: overkill for a local single-user app.
- SSE: fine, but no real benefit over polling here.

---

## ADR-010 — No telemetry, no accounts, no cloud

**Status:** accepted

**Context:** The product is a private archive tool. Trust is part of the value.

**Decision:** No analytics, crash reporting, remote logging, accounts, or cloud sync. Logs stay local. The README states this plainly.

**Consequences:**

- Strong privacy story; nothing to opt out of.
- No usage data to guide development; rely on user feedback.
- Debugging requires the user to share logs manually.
- No remote kill switch or forced updates; releases are opt-in.

---

## ADR-011 — Contact-sheet playlist picker

**Status:** accepted

**Context:** A playlist is a collection of videos; a text list is hard to scan, and “download all” is often not what the user wants.

**Decision:** Resolve playlists with flat metadata and render a contact-sheet grid with thumbnails, indices, durations, and checkboxes. Selecting a subset maps to yt-dlp's `playlist_items`.

**Consequences:**

- Fast, visual selection; no per-video resolution required.
- Large playlists need a cap and “Show all” to avoid a huge DOM.
- Thumbnails require network requests to YouTube's image CDN; the UI must handle failures gracefully.
- Selection state is client-side until the job is created.

---

## ADR-012 — Retry resets the same job and uses a per-job archive

**Status:** accepted

**Context:** Playlists can fail halfway; re-downloading completed items wastes time and bandwidth. Users expect Retry to continue, not start over.

**Decision:** Retry resets the existing job to `QUEUED`, clears the error, and keeps the job ID. Use a per-job yt-dlp `download_archive` to skip completed items deterministically. Keep `.part` files for resume.

**Consequences:**

- Retry is fast and idempotent for completed items.
- The archive file lives in `data/archives/<job_id>.txt`; deleting the job can delete it.
- If the user changes quality, it is a new job (different output), not a retry.
- Partial files may remain after a permanent failure; the UI offers “Remove partial files” later.

---

## ADR-013 — On-demand update checks, no auto-install

**Status:** accepted (v0.3)

**Context:** Users need to know when Stow or yt-dlp is stale, but the app is
local-first, ships in four packaging formats, and has no signing or update
infrastructure. Silent self-replacement would add a large security and support
surface.

**Decision:** Add an explicit **Check for updates** action. It compares Stow
with the latest GitHub release and yt-dlp with the latest PyPI release, then
shows version links. There is no startup check, background timer, telemetry, or
automatic install. Users update through their existing install method (release
archive, Docker pull, or `pip`).

**Consequences:**

- The only new outbound requests happen after a user action.
- One release feed failing does not hide the other result.
- Stow never writes to its own installation or restarts itself.
- Users still need to follow platform-specific update instructions.

---

## ADR-014 — Cookies as an opt-in file, never a UI feature

**Status:** accepted (v0.4); the UI/import parts are superseded by ADR-015 (v0.5)

**Context:** Gated content (X/Twitter sensitive posts, private videos, some
TikTok links) needs a signed-in session. yt-dlp supports two mechanisms:
`cookiesfrombrowser` (reads a local browser profile) and `cookiefile` (a
Netscape `cookies.txt`). Browser-profile access cannot work inside Docker or a
standalone bundle, and it is OS/browser specific.

**Decision:** Support `cookiefile` only. Stow reads `cookies.txt` from its data
directory automatically and lets `STOW_COOKIES_FILE` override the location.
Each resolve/download gets a private temp copy of the file; yt-dlp's
refreshed-cookie write-back lands in that copy, never in the operator's export.
A missing explicit path logs a warning and falls back to the data folder (or to
no cookies), rather than refusing to start: an optional feature must not take
public downloads down with it. A file that disappears at runtime degrades the
same way. A local-only import surface was added later in ADR-015; it targets the
same data-folder file.

**Consequences:**

- Basic users never see cookies unless they open Settings; public downloads are
  unchanged.
- The data-folder convention works in every packaging mode, including
  double-click standalone apps where setting an environment variable would be
  unreasonable. Docker uses the already-mounted `./data` folder.
- One file can serve many sites; yt-dlp filters by domain automatically.
- Cookie refresh does not persist back to the source, so an operator may need to
  re-export occasionally. That is preferable to rewriting their only copy or
  racing across concurrent jobs.
- A typo in `STOW_COOKIES_FILE` shows up as a startup warning in `stow.log`, not
  as a crash. `/api/health` stays free of cookie details; the log line is the
  diagnostic.
- No cross-site cookie leakage: the jar only sends cookies whose domain matches
  the URL being downloaded.
- The local import in ADR-015 keeps the credential surface limited to the
  computer running Stow: loopback-only, size-capped, validated, and `0600`.

---

## ADR-015 — Desktop Settings panel for other sites and cookies

**Status:** accepted (v0.5)

**Context:** ADR-014 made cookies a file-drop feature and ADR-008 made other
sites an environment-variable opt-in. Both are reasonable for `stow serve` and
Docker, but the standalone Windows app is the non-technical path. A friend who
double-clicks an icon cannot export a shell variable, and expecting them to find
`%LOCALAPPDATA%\Stow` is a support burden. The alternative — a curated default
host allowlist — would not fix cookies and would grow a security-sensitive list.

**Decision:** Add a local-only **Settings** dialog with two controls:

- **Other sites** toggles `allow_any_url` at runtime. `ResolveService` and
  `JobService` read a callable, not a value captured at construction. The choice
  is stored in `desktop.json` as tri-state: absent means the environment default
  still applies; after the user flips it, the saved boolean wins on later starts.
- **Cookies** imports a Netscape `cookies.txt`. The file is validated, capped at
  512 KB, written atomically to `<data dir>/cookies.txt` with `0600`, and picked
  up by the downloader's per-job existence check without a restart. The API
  returns only `{configured, updated_at, managed}` — never names, values, or the
  path.

Both mutation routes (and the toggle) require a loopback `remote_addr`, matching
the pairing enable/disable guard. The dialog is hidden when `/api/settings`
reports `local: false`. `STOW_COOKIES_FILE` remains authoritative: the panel
reports that source as unmanaged and disables import/remove, so a user's export
is never replaced or deleted.

**Consequences:**

- The Windows/macOS app works without environment variables or a terminal.
- Headless `stow serve` and Docker keep the file/env workflow; the Settings
  panel appears but is only reachable from the host itself.
- Persistence is a small private JSON file, not the unused SQLite `settings`
  table. A corrupt file falls back to defaults without blocking startup.
- Importing is not the same as refreshing: expired cookies still require a new
  export, and Stow never logs in or manages sessions.
- The body limit stays 64 KB for JSON; only the cookie route accepts a larger
  multipart body, capped at 576 KB including overhead.
- The logging fix that keeps `stow.log` alive in the desktop build ships with
  this panel so the new feature is diagnosable.

---

## Open questions

| # | Question | Proposed default | Decide by |
|---|---|---|---|
| 1 | Product name | “Stow” (working title) | Before M4 |
| 2 | Windows-only first release? | Build all three, but test Windows first | M7 |
| 3 | Cookies upload in MVP? | Decided: local-only Settings import; `STOW_COOKIES_FILE` overrides (ADR-014, ADR-015) | Done |
| 4 | Library layout | Flat root; playlist subfolders | M1 |
| 5 | Audio default | M4A (no re-encode) | M1 |
| 6 | Default port | 8080, auto-fallback standalone | M1 |
| 7 | Code signing | Defer; document warnings | M7 |
| 8 | Non-YouTube sites | Decided: Settings toggle, or `STOW_ALLOW_ANY_URL=1` for servers | v0.5 |
