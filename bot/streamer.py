"""
Audio streamer — yt-dlp piped directly into ffmpeg → Icecast.

Uses OS-level pipes (os.pipe()) so yt-dlp stdout flows straight into
ffmpeg stdin without going through Python buffers.  This avoids the
asyncio.StreamReader-as-stdin bug and keeps memory usage minimal.
"""

import asyncio
import logging
import os
from typing import Optional

import silence_keeper

logger = logging.getLogger(__name__)

_ydl_process: Optional[asyncio.subprocess.Process] = None
_ffmpeg_process: Optional[asyncio.subprocess.Process] = None
_skip_event = asyncio.Event()


async def stream_song(webpage_url: str, source_url: str) -> None:
    """
    Download audio from *webpage_url* via yt-dlp and pipe it into ffmpeg
    which streams to *source_url* (Icecast).  Blocks until the song ends
    or skip() is called.
    """
    global _ydl_process, _ffmpeg_process

    _skip_event.clear()

    # Create an OS-level pipe: yt-dlp writes to w_fd, ffmpeg reads from r_fd
    r_fd, w_fd = os.pipe()

    ydl_cmd = [
        "yt-dlp",
        "--no-playlist",
        "--quiet",
        "-f", "bestaudio",
        "-o", "-",
        webpage_url,
    ]

    ffmpeg_cmd = [
        "ffmpeg",
        "-i", "pipe:0",
        "-vn",
        "-acodec", "libmp3lame",
        "-ab", "128k",
        "-ar", "44100",
        "-f", "mp3",
        source_url,
        "-y",
    ]

    ydl_proc = None
    ffmpeg_proc = None

    try:
        # Stop silence keeper so our ffmpeg can claim the Icecast mount
        silence_keeper.pause()
        await asyncio.sleep(0.8)   # give its ffmpeg time to exit cleanly

        # Start yt-dlp — write side of the pipe
        ydl_proc = await asyncio.create_subprocess_exec(
            *ydl_cmd,
            stdout=w_fd,
            stderr=asyncio.subprocess.DEVNULL,
        )
        os.close(w_fd)   # parent no longer needs the write end
        w_fd = -1

        _ydl_process = ydl_proc

        # Start ffmpeg — read side of the pipe
        ffmpeg_proc = await asyncio.create_subprocess_exec(
            *ffmpeg_cmd,
            stdin=r_fd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        os.close(r_fd)   # parent no longer needs the read end
        r_fd = -1

        _ffmpeg_process = ffmpeg_proc

        # Wait for ffmpeg to finish OR a skip signal
        done, pending = await asyncio.wait(
            [
                asyncio.ensure_future(ffmpeg_proc.wait()),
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

    except Exception as exc:
        logger.error("Streamer error: %s", exc)

    finally:
        # Always close any still-open pipe ends
        for fd in (r_fd, w_fd):
            if fd != -1:
                try:
                    os.close(fd)
                except OSError:
                    pass

        # Terminate both child processes
        for proc in (ffmpeg_proc, ydl_proc):
            if proc is not None and proc.returncode is None:
                try:
                    proc.terminate()
                    await asyncio.wait_for(proc.wait(), timeout=3)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
                except Exception:
                    pass

        # Drain ffmpeg stderr for debug info
        if ffmpeg_proc is not None and ffmpeg_proc.stderr:
            try:
                err_bytes = await asyncio.wait_for(
                    ffmpeg_proc.stderr.read(), timeout=1
                )
                if err_bytes:
                    for line in err_bytes.decode(errors="replace").strip().splitlines()[-5:]:
                        logger.debug("ffmpeg: %s", line)
            except Exception:
                pass

        _ydl_process = None
        _ffmpeg_process = None

        # Restart silence so the mount stays alive for listeners
        await silence_keeper.resume(source_url)


async def skip() -> None:
    """Signal the current stream to stop immediately."""
    _skip_event.set()
    for proc in (_ffmpeg_process, _ydl_process):
        if proc is not None and proc.returncode is None:
            try:
                proc.terminate()
            except Exception:
                pass


def is_streaming() -> bool:
    return _ffmpeg_process is not None and _ffmpeg_process.returncode is None
