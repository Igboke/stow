# Third-party notices

Stow is MIT-licensed. It depends on and, in the standalone build, bundles
third-party software:

| Component | License | Source |
|---|---|---|
| yt-dlp | Unlicense | https://github.com/yt-dlp/yt-dlp |
| Flask | BSD-3-Clause | https://github.com/pallets/flask |
| Pydantic | MIT | https://github.com/pydantic/pydantic |
| Waitress | ZPL-2.1 | https://github.com/Pylons/waitress |
| platformdirs | MIT | https://github.com/platformdirs/platformdirs |
| segno | BSD-3-Clause | https://github.com/heuer/segno |
| ffmpeg | GPL/LGPL depending on build | https://ffmpeg.org/ |
| PyInstaller (bootloader) | GPL-2.0 with exception | https://pyinstaller.org/ |
| Bricolage Grotesque | SIL OFL 1.1 | https://fonts.google.com/specimen/Bricolage+Grotesque |
| Public Sans | SIL OFL 1.1 | https://fonts.google.com/specimen/Public+Sans |
| IBM Plex Mono | SIL OFL 1.1 | https://fonts.google.com/specimen/IBM+Plex+Mono |

The standalone builds obtain ffmpeg from the `imageio-ffmpeg` wheel at build
time. That binary is distributed as a separate program; consult its notices
and source for the exact build configuration. The Docker image installs the
distribution's ffmpeg package.

No third-party code is modified by Stow.
