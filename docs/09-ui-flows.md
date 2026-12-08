# 09 — UI flows

One page, four regions: **Intake → Media card → Queue → Library**. No routing, no modals for the main flow, no account screens.

```
┌──────────────────────────────────────────────┐
│ Header: wordmark · disk free · theme         │
├──────────────────────────────────────────────┤
│ Intake: URL field + Fetch                    │
├──────────────────────────────────────────────┤
│ Media card (video or playlist contact sheet) │
├──────────────────────────────────────────────┤
│ Queue (left)          │ Library (right)      │
└──────────────────────────────────────────────┘
```

---

## Screen states

```
                 ┌──────────┐
                 │   IDLE   │◄────────────────────────┐
                 └────┬─────┘                         │
          paste + fetch│                              │
                      ▼                               │
                 ┌──────────┐   error                 │
                 │ FETCHING │──────────► ERROR       │
                 └────┬─────┘                         │
             success  │                               │
                      ▼                               │
        ┌─────────────┴─────────────┐                 │
        ▼                           ▼                 │
  ┌───────────┐               ┌────────────┐          │
  │  VIDEO    │               │  PLAYLIST  │          │
  └─────┬─────┘               └─────┬──────┘          │
        │ download                  │ select + download│
        └─────────────┬─────────────┘                 │
                      ▼                               │
                 ┌──────────┐                         │
                 │ QUEUED   │                         │
                 └────┬─────┘                         │
                      ▼                               │
                 ┌──────────┐   cancel                │
                 │ RUNNING  │──────────► CANCELLED   │
                 └────┬─────┘                         │
             success  │  failure                      │
                      ▼       ▼                       │
                ┌─────────┐ ┌────────┐   retry        │
                │ FILED   │ │ FAILED │──────► QUEUED  │
                └────┬────┘ └────────┘                │
                     │                                │
                     └────────────► LIBRARY ──────────┘
```

- `FILED` is the UI label for the API's `completed` status; the API remains the source of truth.
- The media card is a **preview**, not a job. Changing quality or selection updates the preview and CTA count.
- Starting a download creates a job, clears the media card (or keeps it with a “Queued” note), and puts the job in the queue.
- Completed jobs leave the queue; their files appear in the library.
- The page never navigates away; all states are in-place.

---

## Flow 1 — First run / idle

1. User opens `http://127.0.0.1:8080`.
2. Header shows “Stow”, disk free, theme toggle.
3. Intake headline: “Paste a link. Keep the file.”
4. URL field is visible but **not autofocused on mobile** (avoid keyboard jump); on desktop it may be focused after the load animation.
5. Helper: “A video, a playlist, or a share link. Files stay on this computer.”
6. Queue: “Nothing downloading. Paste a link above.”
7. Library: “No files yet. Your downloads will appear here.” + saving path.

**No setup wizard.** Defaults are sensible; advanced env config is documented.

---

## Flow 2 — Fetch a single video

1. User pastes `https://youtu.be/abc123` and presses Enter or clicks **Fetch**.
2. Input disabled, button “Reading…”, `aria-busy="true"`, thin indeterminate line under the field.
3. `POST /api/resolve {url}`.
4. On success:
   - Media card fades/slides in (one time, 220ms).
   - Thumbnail, title, channel, duration, best available height.
   - Segmented control hidden unless the URL is ambiguous.
   - Quality select: Best available / 1080p / 720p / 480p / Audio only / Custom format…
   - Primary CTA: “Download video”.
   - Options disclosure collapsed.
5. On error:
   - Inline error block under the input: specific message + hint.
   - Focus returns to the URL field.
   - Button re-enabled.

**Quality note:** if the video has no 1080p, the 1080p option still works as “up to 1080p” (yt-dlp falls back), but the UI shows the best available height in the metadata so the user is not misled.

**Ambiguous URL** (`watch?v=...&list=...`):

```
[ Video ] [ Playlist ]
```

- Default Video.
- Switching to Playlist calls `/api/resolve` with `mode: "playlist"` and replaces the card with the contact sheet.
- Switching back calls `mode: "video"`.

---

## Flow 3 — Fetch and select a playlist

1. User pastes a playlist URL (or toggles Playlist on an ambiguous URL).
2. `POST /api/resolve {url, mode: "playlist"}`.
3. Card header: playlist title, channel, “12 videos · 2:14:08”, **Select all** / **Clear**.
4. Contact sheet:
   - 4 columns desktop / 3 tablet / 2 mobile.
   - Each cell: index (mono), thumbnail, title (2-line clamp), duration (mono).
   - Checkbox is a real input, visually hidden; the frame is the label.
   - Hover: border `--rule-strong`.
   - Selected: 2px red outline, red index, check mark.
5. CTA: “Download 3 videos” (or “Download video” when one selected; disabled when none).
6. Quality select applies to all selected items.
7. If `truncated: true`, show: “Showing the first 500 videos. Download all to get the rest.” with a “Select all” that omits `playlist_items` (downloads the full playlist).
8. For large lists (> 60), render the first 60 and a “Show all” button; preserve selection.

**Selection rules:**

- “Select all” selects visible entries; if truncated, it offers “Select all 500” / “Download the full playlist”.
- “Clear” deselects all.
- The CTA count updates live.
- Changing quality does not reset selection.
- Starting a download resets the sheet to unselected after the job is queued (or keeps selection? Proposal: keep it until the job starts, then collapse the card to a “Queued” summary to avoid duplicate clicks).

---

## Flow 4 — Download and queue

1. User clicks **Download video** / **Download 3 videos**.
2. `POST /api/jobs`.
3. On `202`:
   - Media card collapses to a compact “Queued: title” row or is replaced by the queue focus.
   - Queue gets a new row: title, status `QUEUED`, “Waiting for the current download”.
   - The page scrolls the queue into view on mobile only; on desktop the queue is already visible.
4. Worker starts:
   - Status `DOWNLOADING`.
   - Progress bar fills; metadata: `62% · 4.2 MB/s · 0:42 left`.
   - Playlist: “Downloading 3 of 7 — Title”; overall bar; item title below.
   - `PROCESSING` while ffmpeg merges.
5. On completion:
   - Queue row changes to `FILED` briefly (1.5s), then leaves the queue.
   - Library row appears at the top with a subtle highlight (one-time background fade, no bounce).
   - Toast/announcement: “Download complete — Title”.
6. On failure:
   - Status `FAILED`, error message inline, **Retry** button.
   - Partial files remain but are not in the library.
7. Multiple jobs:
   - One runs; the rest show `QUEUED` and a queue position.
   - The UI does not allow drag-reordering in v0.1.

**Progress polling:**

- Poll `GET /api/jobs?status=active` every **1s** while any job is active.
- When idle, stop polling; poll once on page load.
- On network error: backoff 2s, 4s, 8s (max 15s); show a small “Reconnecting…” line after two failures.
- On tab hidden (`document.visibilityState`), pause polling; resume on focus and fetch immediately.
- Do not poll the library every second; refresh it on job completion and on page load.

---

## Flow 5 — Cancel and retry

### Cancel

1. Running or queued job shows **Cancel download**.
2. Click → `POST /api/jobs/:id/cancel`.
3. Queued → immediately `CANCELLED`, row stays with “Cancelled” and **Remove**.
4. Running → button becomes “Cancelling…”, disabled; status stays `DOWNLOADING` until the worker stops (usually < 2s).
5. On `CANCELLED`:
   - Progress bar stops.
   - No library entry.
   - Partial `.part` files remain; not shown in the UI (a future “clean partials” action).
6. If the job completed before cancellation arrived, the API returns 409; the UI refreshes and shows the completed state.

### Retry

1. Failed job shows the error and **Retry**.
2. Click → `POST /api/jobs/:id/retry`.
3. Job returns to `QUEUED` with progress 0; completed playlist items are skipped via the per-job archive.
4. If the failure was `disk_full`, the UI asks the user to free space first; Retry is still available but will fail again.

---

## Flow 6 — Library

1. Library loads `GET /api/library` on page load and after each completion.
2. Rows: title/filename, type (video/audio), size, date, actions.
3. Actions:
   - **Download** → `GET /api/library/:id/file` (browser download).
   - **Copy path** → copies the absolute/relative path; toast “Path copied”.
   - **Remove** → inline confirmation row: “Remove file? This deletes it from this computer.” [Remove file] [Keep].
4. Remove → `DELETE /api/library/:id`, row disappears, empty state if last.
5. Disk warning:
   - If `free_space < 1 GB`, a warning line above the table: “Only 800 MB free. Downloads may fail.”
   - If `< 200 MB`, the warning is red and the intake CTA is disabled with a tooltip/hint (“Free some space first”).
6. Footer: “Saving to /downloads” + **Copy path**.
7. Empty: dashed frame illustration + “No files yet. Your downloads will appear here.”

**Docker path note:** the UI shows `/downloads` inside the container. The README explains that this is `./downloads` on the host. The copy-path button copies the container path; a future enhancement can show the host path via config.

---

## Flow 7 — Errors

Errors appear in context, never as a generic toast alone.

| Situation | Placement | Copy |
|---|---|---|
| Invalid URL | Under intake | “That link isn’t a YouTube video or playlist.” + hint |
| Resolve failure | Under intake | Mapped message (private/unavailable/bot check) + **Try again** |
| No downloadable media | Under intake | “No downloadable video was found in that link.” + edit hint (text/photo post or sign-in required) |
| Job failure | In the queue row | Mapped message + **Retry** |
| Quality unavailable | In the queue row | “The site didn’t offer a matching quality.” + choose Best/lower quality |
| Disk full | Above library + job row | “There isn’t enough space. Free some disk and retry.” |
| ffmpeg missing | Persistent banner under header | “Video merging is unavailable. Reinstall Stow.” |
| Worker down | Persistent banner | “The download service isn’t running. Restart Stow.” |
| Network blip | Small line in queue | “Reconnecting…” |
| 401 (token mode) | Full-page state | “This Stow needs its access token.” + token field |

Rules:

- Focus moves to the first error.
- `aria-live="polite"` announces job completion/failure, not every progress tick.
- Do not show raw stack traces or filesystem paths in error messages.
- Errors do not clear the user’s URL or selection unless the selection is invalid.

---

## Flow 8 — Options and settings

### Options disclosure (per download)

Collapsed by default:

- **Skip files already downloaded** (default on; relevant for playlists/retries).
- **Save thumbnail** (default off).
- **Embed metadata** (default off).
- Audio format: M4A (default) / MP3 (future; disabled with “Coming soon” until implemented).

These map to `POST /api/jobs` `options`.

### Global settings

The header has a **Settings** (gear) button on the computer running Stow. It
opens a native `<dialog>` with two controls:

- **Other sites** — a switch that turns the generic URL path on or off. The
  setting is saved in `desktop.json` and read on each resolve/job request, so no
  restart is needed.
- **Cookies** — shows whether a `cookies.txt` is in use, imports a Netscape
  export (512 KB cap, validated before writing), and removes the imported copy.
  The file contents are never displayed or returned.

The panel is hidden on paired phones, and the mutation routes reject non-loopback
clients. `STOW_ALLOW_ANY_URL` still sets the initial value for headless servers;
once the switch is used, the saved choice wins. When `STOW_COOKIES_FILE` is set,
the panel shows the file as externally managed and disables import/remove.

The UI also shows:

- Version + yt-dlp version in the footer.
- “Saving to …” path.
- Theme toggle (client-side only).

Cookie imports are loopback-only and capped; a future change must keep the CSRF
and expiry design in ADR-015.

---

## Flow 9 — Connect a phone

The **Phone** button sits in the header next to the disk indicator. It opens a
native `<dialog>`; the main page is unchanged underneath.

### Off state

- Lede: “Stow is desktop-only right now.”
- Note explains that restarting with phone access enables a pairing code.
- Managed standalone builds show **Turn on phone access**; Docker/CLI show the
  command (`stow serve --lan`) with **Copy command**.
- Footer: “Your phone must be on the same Wi-Fi. Stow keeps running on this
  computer.”

Turning access on rebinds the server without restarting, then switches the
dialog to the on state. A failure shows the safe error and rolls back.

### On state

- QR code in a white frame, `alt="QR code to open Stow on your phone"`.
- Lede: “Point your phone camera at the code.”
- Expiry: “Same Wi-Fi as this computer. The code expires in N minutes.”
- Read-only address + **Copy**.
- If several LAN addresses exist: a **Network address** select; changing it
  regenerates the QR.
- Actions: **New code**, **Turn off phone access** (two-step confirm), and
  **Forget this device** on the phone.
- Help disclosure covers guest Wi-Fi, Windows firewall, hotspots, and sleep.
- A WSL warning appears above the actions when the address is a WSL virtual
  network address, with the mirrored-network/port-forward/`STOW_PUBLIC_HOST`
  options in troubleshooting. Setting `STOW_PUBLIC_HOST` suppresses it.
- The dialog polls/refreshes when the code expires; **New code** invalidates the
  old QR immediately.
- The dialog has `aria-labelledby`, closes on Escape/backdrop, and returns focus
  to the Phone button.

A phone never sees the Phone button or the off/on controls. If its cookie is
cleared, it shows the normal token gate; scanning a fresh QR is the intended
recovery.

---

## Header and page chrome

- Sticky header with a 1px bottom rule.
- Wordmark “Stow” (Bricolage 24px) + “local video archive” (Plex Mono 11px, muted).
- Right: disk free (mono, updates on load/completion), **Phone**, theme toggle
  (sun/moon, `aria-pressed`). The Phone label collapses to its icon below 768px.
- No navigation tabs. The page is the app.
- Footer: “Runs on this computer. Nothing is uploaded.” + version + yt-dlp version + saving path.
- Footer also has **Check for updates**; results appear inline and link to the
  relevant release page. Nothing is installed automatically.

---

## Keyboard

| Key | Action |
|---|---|
| `/` | Focus the URL field (unless typing in another input) |
| `Enter` | Submit the URL / confirm the inline delete |
| `Esc` | Blur the URL field; close the options disclosure; cancel inline delete |
| `Tab` | Move through intake → media card → playlist cells → queue → library |
| `Space` | Toggle a focused playlist checkbox; press a focused button |
| `Ctrl/Cmd + V` | Paste into the URL field (native) |

- Do not override browser shortcuts.
- Focus ring: 2px blue, 2px offset.
- After a successful fetch, focus moves to the media card heading (screen-reader context).
- After queueing, focus stays on the CTA (now disabled) or moves to the new queue row; announce “Added to queue”.
- After deleting a library row, focus moves to the next row or the empty state.

---

## Responsive behaviour

| Breakpoint | Layout |
|---|---|
| ≥ 1024px | 12-col grid; intake 8/4; lower 7/5; contact sheet 4 cols |
| 768–1023px | Single column; contact sheet 3 cols; library below queue |
| < 768px | Single column; 16px gutters; input/button stack; contact sheet 2 cols; library rows become blocks |
| < 400px | Contact sheet 2 cols with smaller titles; hide the header subtitle; keep the disk indicator |

- No horizontal scroll at 320px.
- Tap targets ≥ 44px.
- The sticky header shrinks to 56px on mobile.

---

## Motion

- One page-load sequence: header, headline, intake, then resolved content. 180–220ms, 8px translate, 40ms stagger.
- Media card appears once after a fetch.
- Progress width 200ms linear; numbers update instantly.
- Status stamp scale 0.96→1, 120ms.
- Library new row: 600ms background fade from `--paper-2` to transparent.
- `prefers-reduced-motion: reduce`: no transforms, no fades; progress updates numerically; indeterminate bar static.

No confetti, no bouncing, no looping shimmer.

---

## Copy deck (source of truth)

| Key | Copy |
|---|---|
| `app.name` | Stow |
| `app.tagline` | local video archive |
| `intake.headline` | Paste a link. Keep the file. |
| `intake.helper` | A video, a playlist, or a share link. Files stay on this computer. |
| `intake.helperAny` | YouTube or another supported site. Files stay on this computer. |
| `intake.placeholder` | https://youtube.com/watch?v=… |
| `intake.placeholderAny` | https://youtube.com/watch?v=… or another supported site |
| `intake.fetch` | Fetch |
| `intake.fetching` | Reading… |
| `pairing.button` | Phone |
| `pairing.title` | Connect your phone |
| `pairing.off` | Stow is desktop-only right now. |
| `pairing.enable` | Turn on phone access |
| `pairing.on` | Point your phone camera at the code. |
| `pairing.expired` | That pairing link has expired. |
| `pairing.help` | Phone can’t connect? |
| `intake.invalid` | That link isn’t a YouTube video or playlist. |
| `intake.invalidAny` | That link isn’t a supported video page. |
| `intake.invalidHint` | Paste a watch, share, or playlist link. |
| `media.videoTab` | Video |
| `media.playlistTab` | Playlist |
| `media.quality` | Quality |
| `media.best` | Best available |
| `media.audio` | Audio only (M4A) |
| `media.custom` | Custom format… |
| `media.customHint` | Use a yt-dlp format ID, e.g. 137+140. |
| `media.download` | Download video |
| `media.downloadCount` | Download {count} videos |
| `media.options` | Options |
| `playlist.meta` | {count} videos · {duration} |
| `playlist.selectHint` | Select the ones you want. |
| `playlist.selectAll` | Select all |
| `playlist.clear` | Clear |
| `playlist.truncated` | Showing the first 500 videos. Download all to get the rest. |
| `queue.title` | Queue |
| `queue.empty` | Nothing downloading. Paste a link above. |
| `queue.waiting` | Waiting for the current download |
| `queue.downloading` | Downloading {index} of {total} — {title} |
| `queue.progress` | {percent}% · {speed} · {eta} left |
| `queue.processing` | Processing… |
| `queue.cancel` | Cancel download |
| `queue.cancelling` | Cancelling… |
| `queue.retry` | Retry |
| `queue.remove` | Remove |
| `library.title` | Library |
| `library.empty` | No files yet. Your downloads will appear here. |
| `library.download` | Download |
| `library.copyPath` | Copy path |
| `library.remove` | Remove |
| `library.removeConfirm` | Remove file? This deletes it from this computer. |
| `library.removeAction` | Remove file |
| `library.keep` | Keep |
| `library.savingTo` | Saving to {path} |
| `library.diskWarning` | Only {space} free. Downloads may fail. |
| `status.queued` | Queued |
| `status.downloading` | Downloading |
| `status.processing` | Processing |
| `status.filed` | Filed |
| `status.failed` | Failed |
| `status.cancelled` | Cancelled |
| `error.botCheck` | YouTube asked for a sign-in check. Try again in a moment. |
| `error.unavailable` | YouTube says this video is unavailable. |
| `error.private` | This video is private. You’ll need access to it. |
| `error.forbidden` | YouTube refused the download. Try again in a moment. |
| `error.diskFull` | There isn’t enough space. Free some disk and retry. |
| `error.ffmpeg` | Video merging is unavailable. Reinstall Stow. |
| `error.generic` | The download failed. Check your connection and retry. |
| `footer.local` | Runs on this computer. Nothing is uploaded. |
| `footer.updateCheck` | Check for updates |
| `footer.checking` | Checking… |
| `footer.upToDate` | {name} is up to date |
| `footer.updateAvailable` | {name} {version} available |

---

## What the UI never does

- Auto-download on paste.
- Auto-delete files.
- Hide progress behind a spinner after a job starts.
- Show a fake percentage when the size is unknown.
- Open a new tab for the main flow.
- Ask for an account, email, or payment.
- Send analytics or error reports.
- Use a browser `alert()` / `confirm()` for the main flow.
