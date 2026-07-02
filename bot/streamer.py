"""
Audio streamer — streams directly from SoundCloud CDN URL to Icecast /stream mount.

No temp-file download: ffmpeg reads from the remote URL at real-time speed (-re),
so even hour-long tracks play without timeout issues.

/silence runs permanently as fallback (silence_keeper.py).
/stream carries music. Icecast handles seamless listener switching between the two
mounts — no reconnect needed on the listener side.
"""

import asyncio
import logging
from urllib.parse import urlparse, urlunparse
from typing import Optional

logger = logging.getLogger(__name__)

_ffmpeg_process: Optional[asyncio.subprocess.Process] = None
_skip_event = asyncio.Event()


def music_url_from(source_url: str) -> str:
    """Always return the /stream mount URL regardless of path in source_url."""
    try:
        parsed = urlparse(source_url)
        return urlunparse(parsed._replace(path="/stream"))
    except Exception:
        if "://" in source_url:
            base = source_url.rsplit("/", 1)[0]
            return base + "/stream"
        return source_url


async def stream_song(audio_url: str, source_url: str) -> None:
    """
    Stream *audio_url* directly to the /stream Icecast mount at real-time speed.

    ffmpeg reads from the remote URL with -re (native/real-time rate) so the
    stream is paced correctly for any song length without downloading first.
    Blocks until the song ends or skip() is called.
    """
    global _ffmpeg_process

    _skip_event.clear()

    music_url = music_url_from(source_url)
    logger.debug("Streaming %s → %s", audio_url[:60], music_url)

    ffmpeg_cmd = [
        "ffmpeg",
        "-re",                       # read input at native/real-time speed
        "-reconnect", "1",           # reconnect on HTTP drop
        "-reconnect_streamed", "1",
        "-reconnect_delay_max", "5",
        "-i", audio_url,
        "-vn",
        "-acodec", "libmp3lame",
        "-ab", "128k",
        "-ar", "44100",
        "-f", "mp3",
        music_url,
        "-y",
    ]

    try:
        proc = await asyncio.create_subprocess_exec(
            *ffmpeg_cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _ffmpeg_process = proc

        done, pending = await asyncio.wait(
            [
                asyncio.ensure_future(proc.wait()),
                asyncio.ensure_future(_skip_event.wait()),
            ],
            return_when=asyncio.FIRST_COMPLETED,
        )

        for task in pending:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        if proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=3)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()

        if proc.stderr:
            try:
                err = await asyncio.wait_for(proc.stderr.read(), timeout=1)
                if err:
                    lines = err.decode(errors="replace").strip().splitlines()
                    for line in lines[-4:]:
                        logger.debug("ffmpeg: %s", line)
            except Exception:
                pass

    except Exception as exc:
        logger.error("Streamer error: %s", exc)
    finally:
        _ffmpeg_process = None
        # Icecast handles fallback to /silence automatically


async def skip() -> None:
    """Stop the current stream immediately."""
    _skip_event.set()
    if _ffmpeg_process is not None and _ffmpeg_process.returncode is None:
        try:
            _ffmpeg_process.terminate()
        except Exception:
            pass


def is_streaming() -> bool:
    return _ffmpeg_process is not None and _ffmpeg_process.returncode is None
