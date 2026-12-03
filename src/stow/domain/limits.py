from __future__ import annotations

# Refuse new work below this much free space. The UI warns at the same point.
MIN_FREE_BYTES = 200 * 1024**2

# A single job may select at most this many videos. Playlist resolution already
# caps the contact sheet at 500 entries.
MAX_PLAYLIST_SELECTION = 500
