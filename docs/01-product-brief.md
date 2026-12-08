# 01 — Product brief

## One sentence

**Stow is a private, local-first video archive: paste a YouTube link (or another supported site when enabled), choose a quality, and keep the file on your own computer — with a real UI for people who will never touch a CLI.**

## Why this exists

The existing CLI (`Youtube_Playlist_Cli_downloader`) already does the hard part: it wraps `yt-dlp`, handles single videos and playlists, picks formats, merges with ffmpeg, and shows progress. It works for the owner, but it is not something a non-technical friend can use.

Hosting it online was evaluated and rejected:

- Vercel/serverless: 300 s limit, 100 GB bandwidth, no persistent disk, no ffmpeg, datacenter IPs get bot-checked.
- PythonAnywhere free: YouTube is not on the outbound allowlist.
- Any public host: bandwidth, abuse, ToS, and YouTube bot checks make free hosting fragile.
- Paid VPS/PaaS: works, but the owner does not want a monthly bill for a personal tool.

Local-first solves all of it: free, private, residential IP, unlimited disk, and the user already has a computer.

## Users

### Primary — “the friend”

- Has a laptop/desktop (Windows most likely).
- Comfortable installing an app, not comfortable with Python, Docker, terminals, or `yt-dlp`.
- Wants: paste link → pick quality → get a playable file.
- May want a whole playlist or just a few videos from it.

### Secondary — “the owner”

- Technical, already uses the CLI.
- Wants a clean UI, predictable file layout, and no cloud dependency.
- May run it in Docker on a home server or use the standalone build.

### Tertiary — “the trusted circle”

- A few friends/family, not the public.
- No accounts or billing; access is by physical possession of the app.

## Jobs to be done

1. **Single video:** “I have one link. Give me the best MP4, or 1080p/720p, or just the audio.”
2. **Playlist:** “Show me what is in this playlist. Let me pick some or all. Download them into a folder.”
3. **Progress:** “Tell me how long it will take and let me cancel if I change my mind.”
4. **Library:** “Show me what I have downloaded, where it is, and let me remove it.”
5. **Recovery:** “Something failed or the app closed. Let me retry without re-downloading everything.”
6. **Privacy:** “Do not upload my links or files anywhere.”

## Scope

### MVP (must ship)

| Area | Included |
|---|---|
| Input | YouTube watch, share (`youtu.be`), Shorts, playlist, and watch-with-list URLs; other public yt-dlp sites with the Settings toggle or `STOW_ALLOW_ANY_URL=1` |
| Access | Public content with no setup; optional Netscape `cookies.txt` imported in desktop Settings or placed in the data folder for signed-in content |
| Media | Single video, playlist, playlist subset |
| Quality | Best available, 1080p, 720p, 480p, audio-only (M4A), custom format ID |
| Processing | Merge video+audio with bundled ffmpeg; MP4 output by default |
| Progress | Percentage, bytes, speed, ETA, current playlist item, cancel |
| Queue | Sequential jobs, persistent across restarts, retry failed jobs |
| Library | List files, size, date, download again, delete, copy folder path |
| Packaging | Docker image + compose; standalone Windows/macOS/Linux build |
| Phone | QR pairing on the same Wi-Fi; no app, no account, no typing; revocable access |
| UI | Responsive, keyboard accessible, light/dark, no external CDN |
| Safety | YouTube host allowlist by default, private-host rejection for opt-in generic URLs, path traversal protection, loopback bind by default |

### Later (nice to have, not MVP)

- Subtitle download and embedding.
- Audio format choice (MP3/Opus/FLAC) and bitrate.
- Thumbnail/metadata embedding on by default.
- “Open folder” helper for standalone builds.
- Drag-and-drop multiple URLs.
- Channel-as-playlist (read-only) and channel URLs.
- Scheduled/queued downloads at a set time.
- Tailscale/HTTPS remote access for phone pairing.

### Never (for this product)

- Public hosted service with user accounts.
- Monetisation, ads, subscriptions.
- Cloud storage of downloaded media.
- DRM circumvention, live stream recording, or anything beyond what yt-dlp already supports.
- A mobile app (the responsive web UI is enough).

## Product principles

1. **Local by default.** The app works with no internet except the source you paste. No analytics, no accounts, no cloud sync.
2. **One obvious path.** Paste, fetch, choose, download. Advanced options are disclosed, not front-loaded.
3. **The file is the product.** A finished, playable file in a predictable folder matters more than a fancy queue.
4. **Honest states.** Show queued/running/done/failed/cancelled plainly. Never fake progress.
5. **Recoverable.** Retry, resume, and persisted jobs are first-class.
6. **Respect the source.** This is a personal archive tool, not a redistribution service. Keep it private; document the ToS reality.

## Success criteria

### User success

- Friend can install and open Stow in under 10 minutes, with no terminal.
- From paste to playable MP4 in under 30 seconds for a short video on a normal connection.
- A 20-item playlist can be fetched, subset-selected, and queued without confusion.
- Cancel takes effect within a few seconds and leaves no corrupt file in the library.
- A failed job can be retried without re-downloading completed items.

### Engineering success

- `docker compose up -d` works on a clean machine with Docker Desktop.
- Standalone build runs on Windows 10/11 without Python installed.
- Core domain/services test coverage ≥ 85%.
- No test requires network access by default.
- CI is green: lint, types, tests, Docker smoke, standalone build.
- UI passes a keyboard-only pass and `prefers-reduced-motion`.
- Image < 400 MB; standalone < 250 MB compressed.

### Trust success

- The app makes no outbound requests except to YouTube/yt-dlp hosts.
- No telemetry, no remote logging, no hidden uploads.
- The README states exactly where files and data live, and how to uninstall.

## Constraints

| Constraint | Implication |
|---|---|
| Must be free | No paid hosting; local compute and free distribution (GitHub/GHCR) |
| Friend is non-technical | Standalone build is a first-class deliverable, not an afterthought |
| Windows first | Bundle ffmpeg, handle long paths, reserved names, SmartScreen warnings |
| YouTube changes often | Pin a known-good yt-dlp, ship updates, surface a clear “update Stow” path |
| No cloud disk | Files live on the user's disk; library must help manage space |
| Single-user local app | No auth complexity by default; bind loopback; optional token for LAN |
| Cross-platform | Docker multi-arch (amd64/arm64); standalone per-OS builds |

## Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| YouTube changes break yt-dlp | High | High | Pin minimum, release updates, show `yt-dlp` version, link to update instructions |
| YouTube bot-checks the user's IP | Low (residential) | Medium | Clear error, suggest retry/cookies later; never silently fail |
| ffmpeg missing/broken | Low | High | Bundle ffmpeg in Docker and standalone; startup health check |
| Antivirus flags PyInstaller binary | Medium | Medium | Build from source, publish SHA256, document “Run anyway”; code-sign later if needed |
| Windows filename issues | Medium | Medium | `windowsfilenames`, trim names, sanitize, test non-ASCII and long titles |
| Disk fills up | Medium | High | Show free space, warn below threshold, let user delete, never auto-delete without consent |
| Playlist very large | Medium | Medium | Cap resolve list, warn on 100+ items, sequential download, per-item progress |
| Legal/ToS concerns | Certain | Medium | Personal use only, no public hosting, no redistribution features, clear README |
| App closed mid-download | Medium | Medium | Persistent jobs, mark interrupted, retry/resume, keep `.part` files |
| Port 8080 already in use | Medium | Low | Standalone tries 8080–8090 and opens the chosen port; Docker documents mapping |

## Out of scope for the first release

- Accounts, login, multi-user libraries.
- Public sharing links.
- Cloud sync or backup.
- Browser extension or mobile app.
- Editing/trimming/transcoding beyond merge/audio extraction.
- Downloading from non-YouTube sites by default.

## Open questions

1. **Name:** keep “Stow” or use something else? (Working title only.)
2. **Windows priority:** ship Windows first, or all three OSes in the first release?
3. **Cookies:** include upload in MVP, or defer until someone hits an age-restricted video?
4. **Library layout:** flat `downloads/` with playlist subfolders (proposed), or one folder per job?
5. **Audio default:** M4A (no re-encode) vs MP3 (compatibility). Proposed: M4A, with MP3 later.
6. **Port:** 8080 default, or 7860/3000? Proposed: 8080 with automatic fallback for standalone.
