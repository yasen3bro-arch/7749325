"""
Audio streamer — yt-dlp downloads to a temp file, then ffmpeg streams
it to Icecast at real-time speed (-re flag).

Two-step approach avoids the pipe-speed problem where ffmpeg would blast
the entire file to Icecast in seconds instead of at playback speed.
"""

import asyncio
import logging
import os
import tempfile
from typing import Optional

import silence_keeper

logger = logging.getLogger(__name__)

_ffmpeg_process: Optional[asyncio.subprocess.Process] = None
_skip_event = asyncio.Event()


async def stream_song(webpage_url: str, source_url: str) -> None:
    """
    1. Download audio from *webpage_url* via yt-dlp into a temp file.
    2. Stream that file to *source_url* (Icecast) at real-time speed.
    Blocks until the song ends or skip() is called.
    """
    global _ffmpeg_process

    _skip_event.clear()

    # ── Step 1: download audio to temp file ───────────────────────────
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".audio")
    os.close(tmp_fd)

    ydl_cmd = [
        "yt-dlp",
        "--no-playlist",
        "--quiet",
        "-f", "bestaudio",
        "-o", tmp_path,
        "--force-overwrites",
        webpage_url,
    ]

    try:
        logger.debug("Downloading: %s", webpage_url)
        ydl_proc = await asyncio.create_subprocess_exec(
            *ydl_cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _, ydl_err = await ydl_proc.communicate()

        if ydl_proc.returncode != 0:
            err_msg = ydl_err.decode(errors="replace").strip() if ydl_err else "unknown"
            logger.error("yt-dlp failed (code %s): %s", ydl_proc.returncode, err_msg[-300:])
            return

        if not os.path.exists(tmp_path) or os.path.getsize(tmp_path) == 0:
            logger.error("yt-dlp produced an empty file for: %s", webpage_url)
            return

        logger.debug("Download done (%d bytes), streaming…", os.path.getsize(tmp_path))

        # ── Step 2: stream at real-time speed to Icecast ──────────────
        # Stop silence keeper so our ffmpeg can claim the mount
        silence_keeper.pause()
        await asyncio.sleep(1.2)   # wait for silence ffmpeg to release the mount

        ffmpeg_cmd = [
            "ffmpeg",
            "-re",              # read at native (real-time) frame rate ← key fix
            "-i", tmp_path,
            "-vn",
            "-acodec", "libmp3lame",
            "-ab", "128k",
            "-ar", "44100",
            "-f", "mp3",
            source_url,
            "-y",
        ]

        proc = await asyncio.create_subprocess_exec(
            *ffmpeg_cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _ffmpeg_process = proc

        # Wait for song to finish OR skip signal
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

        # Terminate ffmpeg if still running (skip case)
        if proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=3)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()

        # Log ffmpeg stderr for debugging
        if proc.stderr:
            try:
                err = await asyncio.wait_for(proc.stderr.read(), timeout=1)
                if err:
                    for line in err.decode(errors="replace").strip().splitlines()[-4:]:
                        logger.debug("ffmpeg: %s", line)
            except Exception:
                pass

    except Exception as exc:
        logger.error("Streamer error: %s", exc)

    finally:
        _ffmpeg_process = None

        # Clean up temp file
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

        # Restore silence so the mount stays alive
        await silence_keeper.resume(source_url)


async def skip() -> None:
    """Signal the current stream to stop immediately."""
    _skip_event.set()
    if _ffmpeg_process is not None and _ffmpeg_process.returncode is None:
        try:
            _ffmpeg_process.terminate()
        except Exception:
            pass


def is_streaming() -> bool:
    return _ffmpeg_process is not None and _ffmpeg_process.returncode is None
