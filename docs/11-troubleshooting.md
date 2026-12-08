# 11 — Troubleshooting

## Stow will not start

### Port already in use

The standalone app tries `8080-8090` and picks the first free port. If you set
`STOW_PORT` explicitly and it is busy, choose another:

```bash
STOW_PORT=8091 stow serve
```

For Docker, change `STOW_PORT` in `.env` (the host port) and run
`docker compose up -d`.

### `Refusing to listen on a non-loopback address without STOW_TOKEN`

This is intentional for `stow serve`. Use `127.0.0.1`, set `STOW_TOKEN`, or set
both. The Docker image uses `STOW_ALLOW_UNAUTHENTICATED_BIND=1` internally
because Docker must forward a container port; keep the Compose host mapping on
`127.0.0.1` unless you also set a token.

### Permission errors on `/data` or `/downloads`

The Docker entrypoint repairs ownership using `STOW_UID` / `STOW_GID`. On Linux,
match them to your host user:

```bash
id -u
id -g
# then in .env:
STOW_UID=1000
STOW_GID=1000
```

Recreate the container after changing them:

```bash
docker compose down
docker compose up -d
```

### Docker cannot find the image

The Compose file defaults to a locally built `stow:local` image. Build it with:

```bash
docker compose up -d --build
```

To use a published image, set `STOW_IMAGE` in `.env` and run
`docker compose pull && docker compose up -d`.

## Downloads fail

### `bot_check`

YouTube asked for a sign-in check. Wait a moment and retry. If it persists,
update Stow/yt-dlp first; YouTube changes break old yt-dlp builds regularly.

### `private`, `age_restricted`, `no_media`, or `unavailable`

Stow does not bypass access controls. Private, members-only, and many
age-restricted videos need a signed-in session. You can supply one as an
advanced, opt-in step:

1. In a browser where you are signed in, export the site's cookies as a
   Netscape `cookies.txt` (browser extensions such as "Get cookies.txt
   LOCALLY" do this; keep the file private).
2. In the desktop app, open **Settings → Cookies** and choose the file. It is
   validated, saved in Stow's data folder, and used by the next job; no restart
   is needed.

   For `stow serve` or Docker, save it in the data folder and restart:

   | Where Stow runs | Put the file here |
   |---|---|
   | Windows | `%LOCALAPPDATA%\Stow\cookies.txt` |
   | macOS | `~/Library/Application Support/Stow/cookies.txt` |
   | Linux | `~/.local/share/Stow/cookies.txt` |
   | Docker | `./data/cookies.txt` on the host (`/data/cookies.txt` in the container) |

   Stow logs `Cookie file enabled: …` when a file is found. If you keep the file
   elsewhere, set `STOW_COOKIES_FILE=/path/to/cookies.txt`; the Settings panel
   then shows it as externally managed. A path that does not exist is ignored
   with a warning, and Stow still starts. In Docker the file must be readable by
   the container user (`STOW_UID`, `1000` by default); read-only mounts work.

Stow copies the file for each job, so your export is never modified. One file
can hold cookies for several sites; yt-dlp only sends the entries that match the
site being downloaded. Leave YouTube cookies out unless anonymous downloads are
already failing, since stale YouTube cookies can make working downloads start
to fail. Cookies expire or are revoked when you sign out, so re-export when
gated links start failing again. Use content you have access to and the rights
to download.

### A non-YouTube link is rejected

Non-YouTube support is off by default. In the desktop app, open **Settings** and
turn on **Other sites**. For `stow serve` or Docker, start Stow with
`STOW_ALLOW_ANY_URL=1` (or set it in `.env`), then restart, and retry. Stow still
rejects `localhost`, `.local`/`.internal` names, IP literals, and hosts that
resolve to private addresses. The site must also have a working yt-dlp
extractor.

Environment variables must be set for the `stow serve` process itself. In the
standalone app, a variable you exported in a terminal elsewhere is not inherited
when you double-click the icon; use the Settings toggle instead. If you must use
the environment variable, quit Stow completely and launch it from PowerShell so
it picks the setting up:

```powershell
$env:STOW_ALLOW_ANY_URL = "1"
.\Stow.exe
```

macOS/Linux standalone builds work the same way from a terminal, or you can set
a system-wide variable and restart the app. Once the Settings switch is used, the
saved choice overrides the environment on later starts.

### `no_media`: “No downloadable video was found”

The extractor resolved the page but found nothing it can download. Common
causes:

- The post is text or photos only.
- The site hides the media behind a login, age confirmation, or
  sensitive-content setting. This is common on X/Twitter. Setting
  `STOW_COOKIES_FILE` (see above) usually fixes it, if the signed-in account is
  allowed to view that content.
- The extractor is stale. Update yt-dlp and try again.

Retrying will not help if the content itself requires a signed-in session and
no cookie file is configured.

### `format_unavailable`: “The site didn't offer a matching quality”

The requested preset filtered out every stream. Choose **Best available** or a
lower quality and start a new download. If Best available also fails, the site's
formats are not compatible with Stow yet; include the link in a bug report.

### Check for updates fails

The check needs outbound HTTPS access to `api.github.com` and `pypi.org`. A
proxy, firewall, or offline machine will produce a per-provider error while the
other result still appears. The check is informational only; update through
your install method (release archive, `docker compose pull`, or `pip`).

### `ffmpeg_missing` or health says `ffmpeg: false`

- Docker: the image includes ffmpeg; rebuild the image if it was customized.
- Standalone: use the official artifact, which bundles ffmpeg.
- Source: install ffmpeg and make sure it is on `PATH`, or set `STOW_FFMPEG`.

### `disk_full`

Free space. Stow refuses new jobs below 200 MB free and the worker checks again
before downloading. Playlist partial files may still exist; they are not shown
in the library.

### Downloads stop after an update

Open the app and check `GET /api/health` through the UI/health endpoint. Update
Stow first. If the local server is running, logs are in the platform data
folder (`stow.log`), or in `./data/stow.log` for Docker.

## Recovering or resetting data

Data and downloads are separate:

- Docker: `./data` and `./downloads`
- Linux: `~/.local/share/Stow`, `~/Downloads/Stow`
- macOS: `~/Library/Application Support/Stow`, `~/Downloads/Stow`
- Windows: `%LOCALAPPDATA%\Stow`, `%USERPROFILE%\Downloads\Stow`

To reset the queue/history without deleting downloads, stop Stow and remove only
the SQLite database and archives folder under the data directory. Do not remove
the downloads folder unless you intend to delete the files.

## Access and tokens

If `STOW_TOKEN` is set, the UI asks for it once per tab. You can also open:

```text
http://127.0.0.1:8080/?token=YOUR_TOKEN
```

The token is kept in `sessionStorage` and removed from the address bar. Direct
library download links use `?token=` because they are normal browser downloads.

## Phone cannot connect

Check, in order:

1. **Same network.** The phone and computer must be on the same Wi-Fi. Guest
   networks often isolate devices; a phone hotspot works if the computer joins
   it (it uses mobile data).
2. **Computer awake and Stow running.** Sleep/suspend stops the server. The
   browser tab on the computer may be closed; the process must stay open.
3. **Firewall.** On Windows, allow Stow on **private networks** when Defender
   asks. On macOS, allow incoming connections for the Stow binary. A corporate
   VPN can also block inbound LAN traffic—disconnect it for pairing.
4. **Wrong address.** A VPN, Docker, WSL, or Tailscale adapter can become the
   first candidate. Use the **Network address** dropdown in the Phone panel.
   If the right address is missing, set `STOW_PUBLIC_HOST` (for example
   `STOW_PUBLIC_HOST=192.168.1.50`) and restart Stow.
5. **Code expired or already used.** Codes are single-use and last 10 minutes.
   Click **New code** and scan the fresh QR. Reusing an old link shows
   “That pairing link has expired.”
6. **Phone lost its cookie** (private browsing, cleared website data). Scan a
   fresh QR; there is no token to type.
7. **Docker.** Publishing to `127.0.0.1` is not reachable from a phone. Map
   `8080:8080` and set `STOW_TOKEN`, as shown in
   [`04-packaging.md`](04-packaging.md).

**Turn off phone access** on the computer returns Stow to loopback and revokes
paired phones immediately. The next enable creates a new token.

### WSL2

If you start Stow **inside WSL2**, the QR contains the WSL virtual-network
address (usually `172.x.x.x`). Windows can reach that through localhost
forwarding, but a phone on your Wi-Fi cannot. Windows and WSL are separate
networks until you bridge them.

Three options, best first:

1. **Run Stow on Windows.** Use the standalone build or install Python on
   Windows. This is the path the non-technical install uses, and it avoids all
   WSL networking.
2. **Use WSL mirrored networking.** Create `%UserProfile%\.wslconfig`:

   ```ini
   [wsl2]
   networkingMode=mirrored
   ```

   Run `wsl --shutdown` in PowerShell, reopen WSL, and start Stow again. WSL
   should now see the Windows Wi-Fi address. Allow Stow on private networks if
   Windows Firewall asks.
3. **Forward the port.** In an Administrator PowerShell:

   ```powershell
   $wslIp = (wsl hostname -I).Trim().Split()[0]
   netsh interface portproxy add v4tov4 listenport=8080 listenaddress=0.0.0.0 connectport=8080 connectaddress=$wslIp
   New-NetFirewallRule -DisplayName "Stow LAN 8080" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow -Profile Private
   ```

   Find the Windows Wi-Fi address:

   ```powershell
   Get-NetIPAddress -AddressFamily IPv4 |
     Where-Object { $_.InterfaceAlias -like "*Wi-Fi*" } |
     Select-Object -ExpandProperty IPAddress
   ```

   Then start Stow with that address pinned:

   ```bash
   STOW_PUBLIC_HOST=192.168.1.23 .venv/bin/stow serve --lan
   ```

   The WSL IP changes after a restart; update the portproxy rule when it does.
   To remove the rule:
   `netsh interface portproxy delete v4tov4 listenport=8080 listenaddress=0.0.0.0`
   and `Remove-NetFirewallRule -DisplayName "Stow LAN 8080"`.

The Phone panel shows a WSL warning when it detects this situation. If
`STOW_PUBLIC_HOST` is set, the warning is suppressed.

## Windows and macOS warnings

- **Windows SmartScreen:** More info → Run anyway.
- **macOS Gatekeeper:** right-click `Stow.app` → Open, or
  `xattr -dr com.apple.quarantine Stow.app`.
- These builds are unsigned. Verify `SHA256SUMS.txt` before running.

## Logs and support

- Source: terminal output.
- Docker: `docker compose logs --tail=200 stow`.
- Standalone: `stow.log` in the data directory (rotating, 1 MB × 3).

Do not paste cookies or tokens into issue reports. Redact local paths if you
share logs publicly.
