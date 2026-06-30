"""
Silence keeper — streams silent audio to Icecast so the mount is always
alive and listeners never get a 404.  Music playback calls pause() before
streaming a song, then resume() when done.
"""

import asyncio
import logging
from typing import Optional

logger = logging.getLogger(__name__)

_proc: Optional[asyncio.subprocess.Process] = None
_paused = False


async def start(source_url: str) -> None:
    """Start streaming silence in the background (call once at bot start)."""
    global _paused
    _paused = False
    asyncio.create_task(_keeper_loop(source_url))


async def _keeper_loop(source_url: str) -> None:
    global _proc
    while True:
        if _paused:
            await asyncio.sleep(1)
            continue

        logger.debug("Silence keeper: starting")
        cmd = [
            "ffmpeg",
            "-re",
            "-f", "lavfi",
            "-i", "anullsrc=r=44100:cl=stereo",
            "-acodec", "libmp3lame",
            "-ab", "32k",
            "-ar", "44100",
            "-f", "mp3",
            source_url,
            "-y",
        ]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            _proc = proc
            await proc.wait()
        except Exception as exc:
            logger.debug("Silence keeper error: %s", exc)
        finally:
            _proc = None

        # Brief pause before restarting to avoid tight loop on repeated failure
        await asyncio.sleep(2)


def pause() -> None:
    """Stop silence so music can take over the mount."""
    global _paused
    _paused = True
    if _proc and _proc.returncode is None:
        try:
            _proc.terminate()
        except Exception:
            pass


async def resume(source_url: str) -> None:
    """Resume silence after music finishes."""
    global _paused
    _paused = False
    # The keeper_loop will restart automatically
