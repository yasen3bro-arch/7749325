"""
Silence keeper — streams silent audio to Icecast /silence mount permanently.

/silence is the Icecast fallback for /stream:
  - No music  → Icecast moves listeners to /silence  (no reconnect needed)
  - Music starts → Icecast pulls them back to /stream (no reconnect needed)

The silence keeper runs independently of music playback — never paused.
It derives its URL from RADIO_SOURCE_URL (replacing the path with /silence).
"""

import asyncio
import logging
from urllib.parse import urlparse, urlunparse

logger = logging.getLogger(__name__)

_running = False   # singleton guard — prevents duplicate tasks on reconnect


def silence_url_from(source_url: str) -> str:
    """
    Derive the /silence mount URL from the configured source URL.
    Examples:
      icecast://source:pass@localhost:8765/stream  → icecast://source:pass@localhost:8765/silence
      icecast://source:pass@localhost:8765/music   → icecast://source:pass@localhost:8765/silence
    """
    try:
        parsed = urlparse(source_url)
        return urlunparse(parsed._replace(path="/silence"))
    except Exception:
        # Fallback: crude string replacement if urlparse can't handle icecast://
        if "://" in source_url:
            base = source_url.rsplit("/", 1)[0]
            return base + "/silence"
        return source_url


async def start(source_url: str) -> None:
    """
    Start the permanent silence stream in the background.
    Idempotent — safe to call on every bot reconnect.
    """
    global _running
    if _running:
        logger.debug("Silence keeper already running — skipping duplicate start")
        return

    _running = True
    target = silence_url_from(source_url)
    logger.info("Silence keeper started → %s", target)
    asyncio.create_task(_keeper_loop(target))


async def _keeper_loop(target_url: str) -> None:
    global _running
    try:
        while True:
            logger.debug("Silence keeper: connecting")
            cmd = [
                "ffmpeg",
                "-re",
                "-f", "lavfi",
                "-i", "anullsrc=r=44100:cl=stereo",
                "-acodec", "libmp3lame",
                "-ab", "32k",
                "-ar", "44100",
                "-f", "mp3",
                target_url,
                "-y",
            ]
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                await proc.wait()
            except Exception as exc:
                logger.debug("Silence keeper error: %s", exc)

            await asyncio.sleep(2)
    finally:
        _running = False
