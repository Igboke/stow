# 03 — Design system

> Working name: **Stow** — “a local video archive.”
> If the name changes, keep the concepts; they are tied to the job, not the word.

## The brief

**Product:** a private, local YouTube downloader for one person and a few trusted friends.
**Audience:** the owner (technical) and a non-technical friend on Windows.
**Primary job:** paste a link, choose a quality, get a playable file, find it later.
**Feeling:** calm, trustworthy, tactile, local. Not a streaming site, not a SaaS dashboard, not a sketchy downloader.

The interface is not a marketing page. The first thing on screen is the thing you came to use: the link field. The design should feel like a well-run small archive — a place where a link is **received, logged, processed, and filed**.

---

## Design concept: The Intake Desk

A private archive has a desk at the front. Links arrive, get a record, wait in a queue, and are filed into the library. The visual language comes from contact sheets, film frames, timecodes, catalog cards, and grease-pencil marks — not from generic web dashboards.

**The one memorable element:** the **playlist contact sheet**. A grid of video frames with index numbers, where selecting an item draws a grease-pencil red frame around it. Everything else stays quiet and utilitarian.

### What we deliberately rejected

| Default | Why we avoided it |
|---|---|
| Warm cream + high-contrast serif + terracotta CTA | The current AI-design tell; reads as a lifestyle brand, not a tool |
| Near-black + acid green/vermilion | The second tell; feels like a crypto dashboard |
| Broadsheet hairline rules, zero radius, dense columns | Wrong for a form-driven utility; would feel like a newspaper |
| Identical rounded cards with soft shadows | SaaS kit; hides hierarchy and adds visual noise |
| All-caps eyebrow labels above every section | Decoration pretending to be structure |
| Gradient washes and decorative blobs | No information; fights the content |
| A big number + small label + gradient accent hero | Default landing-page treatment; this app has no marketing hero |

The hero is the **URL field**, because that is the most characteristic thing in the product’s world.

---

## Color

### Light (default)

| Token | Hex | Use |
|---|---|---|
| `--paper` | `#F1F2ED` | Page background (cool bone, not warm cream) |
| `--paper-2` | `#E7E8E1` | Hover rows, progress track, subtle fills |
| `--surface` | `#FBFBF8` | Inputs, raised rows |
| `--ink` | `#161A17` | Primary text, primary button |
| `--ink-2` | `#3D443E` | Secondary text |
| `--muted` | `#6A7169` | Metadata, helper text |
| `--rule` | `#CFD2C8` | Hairlines, borders |
| `--rule-strong` | `#A9AFA4` | Emphasis borders |
| `--red` | `#B83A2B` | Live/downloading, destructive, grease-pencil selection |
| `--red-ink` | `#8E2A1F` | Red text on paper |
| `--blue` | `#2C5B86` | Links, focus ring, secondary accent |
| `--ok` | `#2F5D3A` | Success text if needed (rare) |
| `--warn` | `#8A5A16` | Warnings |

### Dark

| Token | Hex |
|---|---|
| `--paper` | `#121512` |
| `--paper-2` | `#181C18` |
| `--surface` | `#1C211C` |
| `--ink` | `#ECEEE7` |
| `--ink-2` | `#C3C8BE` |
| `--muted` | `#8A9287` |
| `--rule` | `#2B312B` |
| `--rule-strong` | `#414941` |
| `--red` | `#E06A57` |
| `--red-ink` | `#F08A78` |
| `--blue` | `#7FA8D0` |
| `--ok` | `#84B894` |
| `--warn` | `#D0A25A` |

**Rules**

- Red is for **live, destructive, and selected** states, not for every primary action.
- Primary buttons are ink on paper; secondary buttons are outlined; danger actions are red text.
- No color-only meaning: every status also has a text label.
- No gradients. No shadows. Hierarchy comes from type, rules, and spacing.
- Dark mode is a token swap; thumbnails and images keep their own color.

Contrast targets: body ≥ 4.5:1, large text ≥ 3:1, focus ring ≥ 3:1 against both paper and surface.

---

## Typography

| Role | Family | Why |
|---|---|---|
| Display / UI | **Bricolage Grotesque** | Slightly irregular, humanist-technical, memorable at large sizes; not Inter or Space Grotesk |
| Body | **Public Sans** | Calm, highly legible, neutral without being generic |
| Metadata | **IBM Plex Mono** | Timecodes, file sizes, format IDs, job IDs, paths |

All three are open-licensed (OFL) and self-hosted as WOFF2 in `web/static/fonts/`. No Google Fonts request at runtime. Subset Latin; preload the display weight used in the wordmark.

### Scale

| Token | Size / line-height | Use |
|---|---|---|
| `--text-xs` | 11 / 1.4 | Stamps, tiny metadata |
| `--text-sm` | 13 / 1.5 | Helper text, table metadata |
| `--text-base` | 16 / 1.6 | Body, inputs |
| `--text-lg` | 18 / 1.5 | Lead paragraph |
| `--text-xl` | 24 / 1.25 | Section heading |
| `--text-2xl` | 32 / 1.15 | Page heading |
| `--text-3xl` | 48 / 1.05 | Large heading (wide screens only) |
| `--text-display` | clamp(40px, 6vw, 64px) / 1.0 | Rare; only if a real empty/landing state needs it |

- Display: `font-weight: 600; letter-spacing: -0.03em;`
- Body: `font-weight: 400;`
- Mono metadata: `font-size: 12–13px; letter-spacing: 0.01em;`
- Line length: 60–75 characters for prose; the intake column maxes at 720px.
- Sentence case everywhere. Uppercase is reserved for physical status stamps (QUEUED, DOWNLOADING, FILED) and never used for section labels.

---

## Layout

- Max content width **1180px**, 24px gutters.
- 12-column grid; gaps 24px.
- Vertical rhythm: 8px base; section gaps 48–64px.
- Header 64px, sticky on scroll with a 1px rule and paper background.
- Desktop: intake full width; resolved card full width; lower section 7/5 split (queue / library).
- Tablet: single column; queue and library stack.
- Mobile: 16px gutters; input and button stack; contact sheet 2 columns; library rows become blocks.

### Desktop wireframe

```
┌──────────────────────────────────────────────────────────────────────┐
│ Stow    local video archive                    ● 12.4 GB free   ◐   │
├──────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  Paste a link. Keep the file.                                        │
│                                                                      │
│  ┌────────────────────────────────────────────────┐  ┌───────────┐  │
│  │ https://youtube.com/watch?v=...                │  │   Fetch   │  │
│  └────────────────────────────────────────────────┘  └───────────┘  │
│  A video, a playlist, or a share link. Files stay on this computer.  │
│                                                                      │
├──────────────────────────────────────────────────────────────────────┤
│                                                                      │
│  ┌──────────────────┐   Video title                                  │
│  │                  │   Channel · 12:04 · 1080p                      │
│  │   thumbnail      │                                                │
│  │                  │   [ Video ] [ Playlist ]                       │
│  └──────────────────┘   Quality  [ Best available        ▾ ]         │
│                         [ Download ]        Options ▾                │
│                                                                      │
├──────────────────────────────────────────────────────────────────────┤
│  Queue                                            Library            │
│  ┌────────────────────────────────────────────┐   ┌───────────────┐ │
│  │ Title                        DOWNLOADING   │   │ file.mp4      │ │
│  │ ████████████████░░░░░░░  62%               │   │ 1.2 GB · today│ │
│  │ 4.2 MB/s · 0:42 left                       │   │               │ │
│  └────────────────────────────────────────────┘   │ file2.mp4     │ │
│                                                   │ 840 MB · 2d   │ │
│  Nothing waiting.                                 │               │ │
│                                                   └───────────────┘ │
└──────────────────────────────────────────────────────────────────────┘
```

### Playlist wireframe

```
┌──────────────────────────────────────────────────────────────────────┐
│  Playlist title                                                      │
│  Channel · 12 videos · 2:14:08          [ Select all ] [ Clear ]     │
│                                                                      │
│  ┌────────────┐ ┌────────────┐ ┌────────────┐ ┌────────────┐        │
│  │ 01      ✓  │ │ 02         │ │ 03      ✓  │ │ 04         │        │
│  │  thumbnail │ │  thumbnail │ │  thumbnail │ │  thumbnail │        │
│  ├────────────┤ ├────────────┤ ├────────────┤ ├────────────┤        │
│  │ Title      │ │ Title      │ │ Title      │ │ Title      │        │
│  │ 12:04      │ │ 8:31       │ │ 21:10      │ │ 5:02       │        │
│  └────────────┘ └────────────┘ └────────────┘ └────────────┘        │
│                                                                      │
│  Quality [ 1080p ▾ ]        [ Download 2 videos ]                    │
└──────────────────────────────────────────────────────────────────────┘
```

Selected items: 2px `--red` outline, red index number, small check mark. Unselected: 1px `--rule`, muted index. Hover: border `--rule-strong`; no lift.

### Mobile wireframe

```
┌──────────────────────────────┐
│ Stow             ◐           │
├──────────────────────────────┤
│ Paste a link.                │
│ Keep the file.               │
│ ┌──────────────────────────┐ │
│ │ https://...              │ │
│ └──────────────────────────┘ │
│ ┌──────────────────────────┐ │
│ │          Fetch           │ │
│ └──────────────────────────┘ │
│                              │
│ ┌──────────────────────────┐ │
│ │ thumbnail                │ │
│ └──────────────────────────┘ │
│ Title                        │
│ Channel · 12:04              │
│ [ Video ] [ Playlist ]       │
│ Quality [ Best ▾ ]           │
│ [ Download ]                 │
│                              │
│ Queue                        │
│ ...                          │
│ Library                      │
│ ...                          │
└──────────────────────────────┘
```

---

## Components

### Header

- Wordmark “Stow” in Bricolage 24px, tight tracking.
- Subtitle “local video archive” in Plex Mono 11px, muted.
- Right side: disk-free indicator (mono, updates on load), **Phone** (opens the pairing dialog), **Settings** (gear, local computer only), and theme toggle (sun/moon icon, `aria-pressed`).
- 1px bottom rule. No logo mark needed; the wordmark is the mark.

### URL intake

- Label “Paste a link” (visually hidden if the headline already says it).
- 48px input, mono 14px, `--surface`, 1px rule, 2px radius.
- “Fetch” primary button, 48px, ink fill, paper text.
- Helper line: “A video, a playlist, or a share link. Files stay on this computer.”
- Paste-to-fill does not auto-submit; Enter or Fetch submits.
- While fetching: button shows “Reading…”, input disabled, `aria-busy="true"`, a 2px indeterminate line under the field.

### Media card

- 16:9 thumbnail, 1px rule, no radius; duration in the bottom-right in mono on a paper chip.
- Title 24px Bricolage; channel + duration + best resolution in mono 12px muted.
- Segmented control: Video / Playlist. Only shown when the URL is ambiguous (watch URL with `list=`).
- Quality: native `<select>` styled to match; options are presets plus “Custom format…”.
- Custom format: mono input, helper “Use a yt-dlp format ID, e.g. 137+140.”
- Primary CTA: “Download video” or “Download 3 videos”; ink fill.
- Secondary “Options” disclosure: skip existing, save thumbnail, embed metadata, audio format (future).
- Error block below the card, red left rule, specific message + Retry.

### Playlist contact sheet

- 4 / 3 / 2 columns.
- Each cell: checkbox (visually hidden but focusable), 16:9 thumbnail, index number in mono, title 13px, duration mono 11px.
- Selection: 2px red outline; index turns red; check mark in the corner.
- Keyboard: Tab moves between cells; Space toggles; focus ring on the whole frame.
- Header: count, total duration, Select all / Clear.
- Large playlists: show first 60 with “Show all” to avoid a 1000-cell DOM; resolve cap documented.

### Queue

- Rows separated by 1px rules, not cards.
- Title 16px; status stamp right-aligned; progress bar 4px; metadata mono 12px.
- Progress bar: `--paper-2` track, `--red` fill; indeterminate uses a slow pulse (static under reduced motion).
- Actions: Cancel (running/queued), Retry (failed), Remove from queue (completed? completed moves to library).
- `aria-live="polite"` on the queue summary, not on every percentage tick (avoid screen-reader spam).
- Completed jobs leave the queue and appear in the library.

### Library

- Table-like rows: title/filename, type, size, date, actions.
- Title 15px; metadata mono 12px muted.
- Actions: Download, Copy path, Remove. Remove opens a small inline confirmation, not a browser `confirm()`.
- Empty: “No files yet. Your downloads will appear here.” with a simple dashed frame illustration.
- Footer: “Saving to …” path + Copy path. In Docker, this is `/downloads` inside the container; the README explains the host path.
- If free space < 1 GB, a warning line appears above the table.

### Settings dialog

- Same native `<dialog>` sheet as pairing: ruled section blocks, no card shadows.
- **Other sites:** label, one-line explanation, and a 46×26 switch built from a real checkbox; the track and knob are the only rounded shapes.
- **Cookies:** status stamp (`On` in `--ok`, `Not set` in muted), a `Choose cookies.txt` secondary button, and a two-step red **Confirm: remove cookies** action.
- Copy stays plain: “Needed for private or signed-in content.” The file name is shown, never its contents.
- Hidden from paired phones; shown only when `GET /api/settings` reports `local: true`.

### Status stamps

Small bordered labels in Plex Mono 10px uppercase:

| Status | Border/text |
|---|---|
| QUEUED | `--rule-strong` / `--muted` |
| DOWNLOADING | `--red` / `--red-ink` |
| PROCESSING | `--blue` / `--blue` |
| FILED (completed) | `--ink` / `--ink` |
| FAILED | `--red` / `--red-ink` |
| CANCELLED | `--rule-strong` / `--muted` |

Stamps are the only uppercase text in the UI; they are a physical metaphor, not decorative eyebrows.

### Buttons

| Variant | Style |
|---|---|
| Primary | Ink fill, paper text, 40–48px height, 2px radius |
| Secondary | Transparent, 1px `--rule-strong`, ink text |
| Ghost | No border, ink text, underline on hover |
| Danger | Red text, transparent; red fill only for the final confirm |

Focus: 2px `--blue` outline, 2px offset, visible on both themes.

### Forms

- Labels above inputs, 13px medium.
- Inputs 44–48px, 1px rule, surface, 2px radius.
- Errors: 2px red left rule, message below, `aria-describedby`.
- No placeholder-only labels.

---

## Motion

- **One page-load sequence:** header, headline, intake, then the resolved card. 180–220ms, 8px translate, staggered 40ms. This is the only orchestrated entrance.
- **Progress:** width transition 200ms linear; numeric text updates without animation.
- **Status change:** stamp scale 0.96 → 1 over 120ms.
- **Selection:** outline appears instantly; a 120ms background fade on the thumbnail.
- No hover lift, no shadow bloom, no parallax, no looping decoration.
- `prefers-reduced-motion: reduce`: remove transforms and non-essential transitions; progress still updates numerically, indeterminate bar becomes static.

---

## Accessibility

- WCAG 2.2 AA contrast for text and UI.
- All controls reachable by keyboard; visible focus everywhere.
- Real `<input type="checkbox">` in the contact sheet; the label is the frame.
- `aria-live="polite"` for “Download complete”, “Download failed”, and queue count. Do not announce every progress tick.
- `role="progressbar"` with `aria-valuenow`, `aria-valuemin`, `aria-valuemax`, and an accessible name.
- Error messages tied with `aria-describedby`; focus moves to the first invalid field.
- Status is never color-only; the stamp text carries the meaning.
- 44×44px minimum targets.
- Thumbnails have alt text: video title + “thumbnail”; decorative frames are `alt=""`.
- Reduced motion respected.
- Dark mode respects `prefers-color-scheme` and persists an explicit choice.
- Zoom to 200% without horizontal scrolling at 1280px.

---

## Copy

Voice: plain, calm, specific. No hype, no exclamation marks, no emoji.

| Moment | Copy |
|---|---|
| Page headline | “Paste a link. Keep the file.” |
| Intake helper | “A video, a playlist, or a share link. Files stay on this computer.” |
| Fetching | “Reading the link…” |
| Fetch error | “That link isn’t a YouTube video or playlist.” |
| Playlist header | “12 videos · 2:14:08” |
| Playlist prompt | “Select the ones you want.” |
| Download CTA | “Download video” / “Download 3 videos” |
| Downloading | “Downloading 3 of 12 — Title” |
| Progress meta | “4.2 MB/s · 0:42 left” |
| Cancel | “Cancel download” → “Cancelling…” |
| Queue empty | “Nothing downloading. Paste a link above.” |
| Library empty | “No files yet. Your downloads will appear here.” |
| Delete | “Remove file? This deletes it from this computer.” → “Remove file” |
| Disk warning | “Only 800 MB free. Downloads may fail.” |
| Bot check | “YouTube asked for a sign-in check. Try again in a moment.” |
| Generic failure | “The download failed. Check your connection and retry.” |
| Local note | “Runs on this computer. Nothing is uploaded.” |

Rules:

- Name the action, not the system: “Download”, not “Submit job”.
- The same action keeps its name through the flow.
- Errors say what happened and what to do next; they don’t apologize.
- Empty states invite the next action.

---

## Design tokens (implementation sketch)

```css
:root {
  --paper: #f1f2ed;
  --paper-2: #e7e8e1;
  --surface: #fbfbf8;
  --ink: #161a17;
  --ink-2: #3d443e;
  --muted: #6a7169;
  --rule: #cfd2c8;
  --rule-strong: #a9afa4;
  --red: #b83a2b;
  --red-ink: #8e2a1f;
  --blue: #2c5b86;
  --ok: #2f5d3a;
  --warn: #8a5a16;

  --radius: 2px;
  --gutter: 24px;
  --max-width: 1180px;

  --font-display: "Bricolage Grotesque", system-ui, sans-serif;
  --font-body: "Public Sans", system-ui, sans-serif;
  --font-mono: "IBM Plex Mono", ui-monospace, monospace;
}

@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --paper: #121512;
    --paper-2: #181c18;
    --surface: #1c211c;
    --ink: #eceee7;
    --ink-2: #c3c8be;
    --muted: #8a9287;
    --rule: #2b312b;
    --rule-strong: #414941;
    --red: #e06a57;
    --red-ink: #f08a78;
    --blue: #7fa8d0;
    --ok: #84b894;
    --warn: #d0a25a;
  }
}
```

---

## Review against the brief

**What is distinctive:** the intake-desk framing and the contact-sheet playlist picker. The UI looks like a working archive, not a landing page or a dashboard. The mono metadata and grease-pencil red make the video/archive subject legible.

**What is quiet:** the rest. One type family for display, one for body, one for data. No shadows, no gradients, no card grid, no decorative labels. The URL field gets the visual weight.

**Risk:** the archive metaphor can become costume. Mitigation: keep controls plain and conventional; the metaphor lives in the contact sheet, stamps, and copy, not in unusual navigation.

**Changes made after critique:**

- Primary CTA changed from red to ink, so red stays meaningful for live/destructive states.
- Removed decorative numbering except real playlist order and frame indices.
- Section labels are sentence case; only status stamps are uppercase.
- Replaced the card grid with rules and rows; only media frames and inputs have borders.
- Reduced radius to 2px; no pill buttons or soft shadows.
- The hero is the input, not a big-number marketing block.
- Chose Bricolage Grotesque instead of a high-contrast serif; the tool should feel contemporary and technical, not editorial.
