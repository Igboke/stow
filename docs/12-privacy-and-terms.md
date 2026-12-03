# 12 — Privacy and terms

## Privacy

Stow is local-first.

- **No accounts, telemetry, analytics, or crash reporting.**
- **No Stow cloud service.** The app runs on your computer.
- **No file uploads.** Media is written to the folder you configure.
- **No third-party scripts** in the UI. Fonts are self-hosted.
- **Logs stay local** in the platform data folder (`stow.log`) and Docker
  `./data`.
- **The job database stays local** in SQLite under the data folder.

### Network requests

Stow makes network requests only for the work you ask it to do:

- YouTube pages and media through yt-dlp (and whatever hosts yt-dlp needs for
  the requested video).
- YouTube thumbnail images in the browser, when metadata includes them.
- Docker image pulls when you run `docker compose pull` / `up`.
- There is no in-app update check, no health reporting, and no remote logging.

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
- Respect YouTube's Terms of Service, copyright law, and the rights of creators.
- Stow does not bypass DRM, paywalls, private videos, or age/region restrictions.
- Stow is not affiliated with YouTube or Google.
- You are responsible for where files are stored, who can reach the local port,
  and any token you configure.

The software is provided “as is”, without warranty of any kind. See the project
license for the full text.

Third-party components and licenses are listed in
[`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md).
