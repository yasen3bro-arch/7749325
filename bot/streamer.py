"""
Audio streamer — downloads via yt-dlp then streams to Icecast /stream mount
at real-time speed (-re).

/silence runs permanently as fallback (silence_keeper.py).
/stream carries music. Icecast handles seamless listener switching between
the two mounts — no reconnect needed on the listener side.
"""

import asyncio
import logging
import os
import tempfile
from urllib.parse import urlparse, urlunparse
from typing import Optional

logger = logging.getLogger(__name__)

_ffmpeg_process: Optional[asyncio.subprocess.Process] = None
_ydl_process: Optional[asyncio.subprocess.Process] = None   # tracked for skip during download
_skip_event = asyncio.Event()

_DOWNLOAD_TIMEOUT = 120   # seconds — abort if yt-dlp takes longer than this


def music_url_from(source_url: str) -> str:
    """
    Always return the /stream mount URL regardless of what path source_url has.
    Works for any icecast:// or shout:// URL.
    """
    try:
        parsed = urlparse(source_url)
        return urlunparse(parsed._replace(path="/stream"))
    except Exception:
        if "://" in source_url:
            base = source_url.rsplit("/", 1)[0]
            return base + "/stream"
        return source_url


async def stream_song(webpage_url: str, source_url: str) -> None:
    """
    1. Download audio from *webpage_url* via yt-dlp into a temp file.
    2. Stream that file to the /stream Icecast mount at real-time speed.
    Blocks until the song ends or skip() is called.
    Icecast automatically moves listeners between /stream and /silence —
    they never need to reconnect.
    """
    global _ffmpeg_process

    _skip_event.clear()

    music_url = music_url_from(source_url)
    logger.debug("Music URL → %s", music_url)

    global _ydl_process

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
        _ydl_process = ydl_proc

        # Wait for download with a timeout; also abort immediately on skip
        done, pending = await asyncio.wait(
            [
                asyncio.ensure_future(ydl_proc.communicate()),
                asyncio.ensure_future(_skip_event.wait()),
            ],
            timeout=_DOWNLOAD_TIMEOUT,
            return_when=asyncio.FIRST_COMPLETED,
        )
        for t in pending:
            t.cancel()
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass

        # If skip fired or timed out, kill yt-dlp and bail
        if _skip_event.is_set() or not done or ydl_proc.returncode is None:
            if ydl_proc.returncode is None:
                try:
                    ydl_proc.kill()
                    await ydl_proc.wait()
                except Exception:
                    pass
            _ydl_process = None
            return

        _ydl_process = None
        ydl_result = list(done)[0].result()
        _, ydl_err = ydl_result if isinstance(ydl_result, tuple) else (None, None)

        if ydl_proc.returncode != 0:
            err_msg = ydl_err.decode(errors="replace").strip() if ydl_err else "unknown"
            logger.error("yt-dlp failed (code %s): %s", ydl_proc.returncode, err_msg[-300:])
            return

        size = os.path.getsize(tmp_path) if os.path.exists(tmp_path) else 0
        if size == 0:
            logger.error("yt-dlp produced empty file for: %s", webpage_url)
            return

        logger.debug("Download complete (%d bytes) — streaming to %s", size, music_url)

        ffmpeg_cmd = [
            "ffmpeg",
            "-re",                  # real-time rate — essential for live streaming
            "-i", tmp_path,
            "-vn",
            "-acodec", "libmp3lame",
            "-ab", "128k",
            "-ar", "44100",
            "-f", "mp3",
            music_url,
            "-y",
        ]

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
                    for line in err.decode(errors="replace").strip().splitlines()[-4:]:
                        logger.debug("ffmpeg: %s", line)
            except Exception:
                pass

    except Exception as exc:
        logger.error("Streamer error: %s", exc)

    finally:
        _ffmpeg_process = None
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        # Icecast handles fallback to /silence automatically — nothing to do here


async def skip() -> None:
    """Signal the current stream to stop immediately (works during download AND playback)."""
    _skip_event.set()
    # Kill yt-dlp if currently downloading
    if _ydl_process is not None and _ydl_process.returncode is None:
        try:
            _ydl_process.kill()
        except Exception:
            pass
    # Kill ffmpeg if currently streaming
    if _ffmpeg_process is not None and _ffmpeg_process.returncode is None:
        try:
            _ffmpeg_process.terminate()
        except Exception:
            pass


def is_streaming() -> bool:
    return _ffmpeg_process is not None and _ffmpeg_process.returncode is None
