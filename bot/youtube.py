"""Music search and audio URL extraction using yt-dlp (SoundCloud backend)."""

import asyncio
import logging
from typing import Optional
from queue_manager import Song

logger = logging.getLogger(__name__)

# SoundCloud: no bot-detection, works reliably from servers
_OPTS = {
    "format": "bestaudio/best",
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "extract_flat": False,
}


async def search_and_get(query: str, requested_by: str) -> Optional[Song]:
    """Search SoundCloud for *query* and return a Song ready for streaming."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _sync_search, query, requested_by)


def _sync_search(query: str, requested_by: str) -> Optional[Song]:
    try:
        import yt_dlp  # type: ignore

        with yt_dlp.YoutubeDL(_OPTS) as ydl:
            info = ydl.extract_info(f"scsearch1:{query}", download=False)

        if not info or not info.get("entries"):
            logger.warning("No SoundCloud results for: %s", query)
            return None

        entry = info["entries"][0]
        if entry is None:
            return None

        audio_url = entry.get("url") or _pick_audio_url(entry)
        if not audio_url:
            logger.warning("No audio URL for: %s", query)
            return None

        return Song(
            title=entry.get("title", query),
            url=audio_url,
            webpage_url=entry.get("webpage_url") or entry.get("url", ""),
            duration=int(entry.get("duration") or 0),
            requested_by=requested_by,
        )

    except Exception as exc:
        logger.error("yt-dlp error for '%s': %s", query, exc)
        return None


def _pick_audio_url(entry: dict) -> Optional[str]:
    formats = entry.get("formats") or []
    audio_only = [
        f for f in formats
        if f.get("vcodec") == "none" and f.get("acodec") != "none" and f.get("url")
    ]
    if audio_only:
        audio_only.sort(key=lambda f: f.get("abr") or 0, reverse=True)
        return audio_only[0]["url"]
    return entry.get("url") or None
