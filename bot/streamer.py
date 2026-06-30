"""
Audio streamer — pipes audio from a URL into an Icecast/Shoutcast radio station
using ffmpeg.  The bot will call stream_song() in a background task.
"""

import asyncio
import logging
from typing import Optional

logger = logging.getLogger(__name__)

_current_process: Optional[asyncio.subprocess.Process] = None
_skip_event = asyncio.Event()


async def stream_song(audio_url: str, source_url: str) -> None:
    """
    Stream audio from `audio_url` to `source_url` (Icecast source URL).
    Blocks until the song ends or skip() is called.

    source_url format examples:
      icecast://source:password@host:port/mount
      shout://source:password@host:port/mount
    """
    global _current_process

    _skip_event.clear()

    cmd = [
        "ffmpeg",
        "-reconnect", "1",
        "-reconnect_streamed", "1",
        "-reconnect_delay_max", "5",
        "-i", audio_url,
        "-vn",                     # no video
        "-acodec", "libmp3lame",   # MP3 codec
        "-ab", "128k",             # 128 kbps
        "-ar", "44100",            # sample rate
        "-f", "mp3",               # output format
        source_url,
        "-y",
    ]

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _current_process = proc

        # Wait for either the process to finish or a skip signal
        done, pending = await asyncio.wait(
            [
                asyncio.ensure_future(proc.wait()),
                asyncio.ensure_future(_skip_event.wait()),
            ],
            return_when=asyncio.FIRST_COMPLETED,
        )

        for task in pending:
            task.cancel()

        if proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=3)
            except asyncio.TimeoutError:
                proc.kill()

    except FileNotFoundError:
        logger.error("ffmpeg not found — install it with: nix-env -iA nixpkgs.ffmpeg")
    except Exception as exc:
        logger.error("Streamer error: %s", exc)
    finally:
        _current_process = None


async def skip() -> None:
    """Signal the current stream to stop."""
    _skip_event.set()
    if _current_process and _current_process.returncode is None:
        _current_process.terminate()


def is_streaming() -> bool:
    return _current_process is not None and _current_process.returncode is None
