from __future__ import annotations

from stow.domain.models import FileRecord, FormatInfo, Job, PlaylistInfo, VideoInfo


def _format_dict(fmt: FormatInfo) -> dict[str, object]:
    return {
        "id": fmt.id,
        "ext": fmt.ext,
        "resolution": fmt.resolution,
        "height": fmt.height,
        "fps": fmt.fps,
        "vcodec": fmt.vcodec,
        "acodec": fmt.acodec,
        "filesize": fmt.filesize,
        "note": fmt.note,
    }


def serialize_video(video: VideoInfo) -> dict[str, object]:
    return {
        "kind": "video",
        "id": video.id,
        "title": video.title,
        "channel": video.channel,
        "duration": video.duration,
        "thumbnail": video.thumbnail,
        "webpage_url": video.webpage_url,
        "available_modes": [mode.value for mode in video.available_modes],
        "is_live": video.is_live,
        "age_limit": video.age_limit,
        "presets": [
            {
                "id": preset.id.value,
                "label": preset.label,
                "height": preset.height,
                "filesize": preset.filesize,
            }
            for preset in video.presets
        ],
        "formats": [_format_dict(fmt) for fmt in video.formats],
    }


def serialize_playlist(playlist: PlaylistInfo) -> dict[str, object]:
    return {
        "kind": "playlist",
        "id": playlist.id,
        "title": playlist.title,
        "channel": playlist.channel,
        "count": playlist.count,
        "duration": playlist.duration,
        "thumbnail": playlist.thumbnail,
        "webpage_url": playlist.webpage_url,
        "available_modes": [mode.value for mode in playlist.available_modes],
        "entries": [
            {
                "index": entry.index,
                "id": entry.id,
                "title": entry.title,
                "duration": entry.duration,
                "thumbnail": entry.thumbnail,
                "url": entry.url,
            }
            for entry in playlist.entries
        ],
        "truncated": playlist.truncated,
    }


def serialize_media(media: VideoInfo | PlaylistInfo) -> dict[str, object]:
    if isinstance(media, VideoInfo):
        return serialize_video(media)
    return serialize_playlist(media)


def serialize_job(job: Job) -> dict[str, object]:
    return job.to_dict()


def serialize_file(record: FileRecord) -> dict[str, object]:
    payload = record.to_dict()
    payload["download_url"] = f"/api/library/{record.id}/file"
    return payload
