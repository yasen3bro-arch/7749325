"""YouTube search and audio URL extraction using yt-dlp."""

import asyncio
import logging
from typing import Optional
from queue_manager import Song

logger = logging.getLogger(__name__)

YDL_OPTS = {
    "format": "bestaudio/best",
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "default_search": "ytsearch1",   # search mode: return first result
    "extract_flat": False,
}


async def search_and_get(query: str, requested_by: str) -> Optional[Song]:
    """
    Search YouTube for `query` and return a Song with a direct audio URL.
    Runs yt-dlp in a thread pool so it doesn't block the event loop.
    """
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _sync_search, query, requested_by)


def _sync_search(query: str, requested_by: str) -> Optional[Song]:
    try:
        import yt_dlp  # type: ignore

        opts = dict(YDL_OPTS)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"ytsearch1:{query}", download=False)

        if not info or "entries" not in info or not info["entries"]:
            return None

        entry = info["entries"][0]
        if entry is None:
            return None

        # Get the best audio-only format URL
        audio_url = _pick_audio_url(entry)
        if not audio_url:
            return None

        return Song(
            title=entry.get("title", query),
            url=audio_url,
            webpage_url=entry.get("webpage_url", ""),
            duration=int(entry.get("duration") or 0),
            requested_by=requested_by,
        )

    except Exception as exc:
        logger.error("yt-dlp error: %s", exc)
        return None


def _pick_audio_url(entry: dict) -> Optional[str]:
    """Return the best audio-only stream URL from an entry."""
    formats = entry.get("formats") or []
    # Prefer audio-only formats sorted by quality (highest abr first)
    audio_formats = [
        f for f in formats
        if f.get("vcodec") == "none" and f.get("acodec") != "none" and f.get("url")
    ]
    if audio_formats:
        audio_formats.sort(key=lambda f: f.get("abr") or 0, reverse=True)
        return audio_formats[0]["url"]

    # Fallback: any format with a URL
    if entry.get("url"):
        return entry["url"]

    return None
