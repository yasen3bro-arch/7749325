"""
Audio streamer — pipes yt-dlp output directly into ffmpeg → Icecast.
No temporary URL extraction: avoids YouTube URL expiry problems.
"""

import asyncio
import logging
from typing import Optional

logger = logging.getLogger(__name__)

_ydl_process: Optional[asyncio.subprocess.Process] = None
_ffmpeg_process: Optional[asyncio.subprocess.Process] = None
_skip_event = asyncio.Event()


async def stream_song(webpage_url: str, source_url: str) -> None:
    """
    Download audio from `webpage_url` (YouTube page URL) via yt-dlp and
    pipe it directly into ffmpeg which streams to `source_url` (Icecast).
    Blocks until the song ends or skip() is called.
    """
    global _ydl_process, _ffmpeg_process

    _skip_event.clear()

    ydl_cmd = [
        "yt-dlp",
        "--no-playlist",
        "--quiet",
        "-f", "bestaudio",
        "-o", "-",          # write audio bytes to stdout
        webpage_url,
    ]

    ffmpeg_cmd = [
        "ffmpeg",
        "-i", "pipe:0",     # read from stdin (yt-dlp pipe)
        "-vn",
        "-acodec", "libmp3lame",
        "-ab", "128k",
        "-ar", "44100",
        "-f", "mp3",
        source_url,
        "-y",
    ]

    try:
        ydl_proc = await asyncio.create_subprocess_exec(
            *ydl_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        _ydl_process = ydl_proc

        ffmpeg_proc = await asyncio.create_subprocess_exec(
            *ffmpeg_cmd,
            stdin=ydl_proc.stdout,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _ffmpeg_process = ffmpeg_proc

        # Close ydl stdout in this process so ffmpeg gets EOF when ydl exits
        if ydl_proc.stdout:
            ydl_proc.stdout._transport.close()  # type: ignore

        # Wait for ffmpeg to finish OR skip signal
        done, pending = await asyncio.wait(
            [
                asyncio.ensure_future(ffmpeg_proc.wait()),
                asyncio.ensure_future(_skip_event.wait()),
            ],
            return_when=asyncio.FIRST_COMPLETED,
        )

        for task in pending:
            task.cancel()

        # Terminate both processes on skip or error
        for proc in (ffmpeg_proc, ydl_proc):
            if proc.returncode is None:
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=3)
                except asyncio.TimeoutError:
                    proc.kill()

        # Log any ffmpeg errors for debugging
        if ffmpeg_proc.stderr:
            err = await ffmpeg_proc.stderr.read()
            if err:
                last = err.decode(errors="replace").strip().splitlines()
                for line in last[-5:]:
                    logger.debug("ffmpeg: %s", line)

    except FileNotFoundError as exc:
        logger.error("Required tool not found: %s", exc)
    except Exception as exc:
        logger.error("Streamer error: %s", exc)
    finally:
        _ydl_process = None
        _ffmpeg_process = None


async def skip() -> None:
    """Signal the current stream to stop immediately."""
    _skip_event.set()
    for proc in (_ffmpeg_process, _ydl_process):
        if proc and proc.returncode is None:
            proc.terminate()


def is_streaming() -> bool:
    return _ffmpeg_process is not None and _ffmpeg_process.returncode is None
