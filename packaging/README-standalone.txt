Stow — local video archive
==========================

Double-click Stow (or Stow.app on macOS). Stow starts a small server on this
computer and opens your browser. No Python installation is required.

Where files go
--------------
- Windows: %USERPROFILE%\Downloads\Stow
- macOS: ~/Downloads/Stow
- Linux: ~/Downloads/Stow

Stow keeps its database and logs in the platform data folder. The library
footer in the app shows the exact download path.

Windows SmartScreen
-------------------
If Windows shows a SmartScreen warning, choose "More info" then "Run anyway".
The build is unsigned; the SHA256SUMS.txt file lets you verify the download.

macOS Gatekeeper
----------------
If macOS blocks the app, right-click Stow.app and choose Open, or run:

  xattr -dr com.apple.quarantine Stow.app

Linux
-----
Make the binary executable if needed:

  chmod +x Stow
  ./Stow

Updating
--------
Replace the application with a newer release. Your data and downloads live in
separate folders and are preserved. If a download suddenly stops working after
it worked before, update Stow first; it bundles a current yt-dlp.

Privacy
-------
Stow runs on this computer. It has no accounts, telemetry, or cloud storage.
Network requests go to YouTube (and whatever hosts yt-dlp needs) only.

This package bundles ffmpeg for convenience. See THIRD_PARTY_NOTICES.md.
