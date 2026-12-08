# 12 — Privacy and terms

## Privacy

Stow is local-first.

- **No accounts, telemetry, analytics, or crash reporting.**
- **No Stow cloud service.** The app runs on your computer.
- **No uploads off this machine.** Media is written to the folder you configure.
  A cookies file imported in desktop Settings is copied into the local data
  folder; it never leaves the computer.
- **Cookies stay local.** If you choose to use signed-in content, you import a
  Netscape `cookies.txt` in desktop Settings or place it in the data folder.
  Stow reads it locally, never sends it anywhere except to the site being
  downloaded (through yt-dlp's normal cookie header), and never returns its
  contents from the API.
- **No third-party scripts** in the UI. Fonts are self-hosted.
- **Logs stay local** in the platform data folder (`stow.log`) and Docker
  `./data`.
- **The job database stays local** in SQLite under the data folder.

### Network requests

Stow makes network requests only for the work you ask it to do:

- YouTube pages and media through yt-dlp (and whatever hosts yt-dlp needs for
  the requested video).
- Other public sites through yt-dlp when **Other sites** is enabled in desktop
  Settings or `STOW_ALLOW_ANY_URL=1` is set.
- Thumbnail images in the browser, when metadata includes them.
- GitHub and PyPI release metadata when you click **Check for updates**. This is
  on demand only; there is no startup check or background polling.
- Docker image pulls when you run `docker compose pull` / `up`.
- There is no health reporting, analytics, or remote logging.

If you expose Stow on a LAN address, set `STOW_TOKEN`. Without it, anyone who can
reach the port can use the app and access the library.

### Data you can delete

Stop Stow and remove:

- the downloads folder for media;
- the data folder for SQLite, archives, and logs.

Deleting the data folder is a full reset of queue/history. The app recreates it
on the next start.

## Terms and responsible use

Stow is a personal tool, provided under the MIT license, without warranty.

- Download only content you own or have permission to download.
- Respect YouTube's and any other site's Terms of Service, copyright law, and
  the rights of creators.
- Stow does not bypass DRM, paywalls, private videos, or age/region restrictions.
- Stow is not affiliated with YouTube or Google.
- You are responsible for where files are stored, who can reach the local port,
  and any token you configure.

The software is provided “as is”, without warranty of any kind. See the project
license for the full text.

Third-party components and licenses are listed in
[`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md).
