"""
Highrise Music Bot
==================
Commands (in-room chat):
  /اسم الأغنية   →  ابحث وأضف الأغنية إلى قائمة الانتظار
  تخطى           →  تخطَّ الأغنية الحالية
  قائمة          →  اعرض قائمة الانتظار
  /radio <url>   →  (المالك فقط) اضبط رابط الراديو
"""

import asyncio
import logging
import os
from typing import Optional
from urllib.parse import urlparse

from highrise import BaseBot, User  # type: ignore

import config
from queue_manager import MusicQueue, Song
import youtube
import streamer

logger = logging.getLogger(__name__)

# Set of Highrise usernames allowed to use admin commands like /radio
# Loaded from env RADIO_ADMIN_USERS (comma-separated), falls back to empty
_ADMIN_USERS: set[str] = {
    u.strip()
    for u in os.environ.get("RADIO_ADMIN_USERS", "").split(",")
    if u.strip()
}

# Only these URL schemes are allowed for radio source URLs (prevent SSRF)
_ALLOWED_SCHEMES = {"icecast", "shout", "http", "https"}


class MusicBot(BaseBot):
    def __init__(self) -> None:
        super().__init__()
        self.queue = MusicQueue()
        self._player_task: Optional[asyncio.Task] = None  # type: ignore
        self._radio_source_url: str = config.RADIO_SOURCE_URL
        self._radio_stream_url: str = config.RADIO_STREAM_URL
        self._skip_event = asyncio.Event()

    # ------------------------------------------------------------------
    # Highrise lifecycle
    # ------------------------------------------------------------------

    async def on_start(self, session_metadata) -> None:  # type: ignore
        logger.info("Bot connected to room %s", config.ROOM_ID)
        # Build the public listener URL dynamically from REPLIT_DEV_DOMAIN
        domain = os.environ.get("REPLIT_DEV_DOMAIN", "")
        stream_url = f"https://{domain}/api/radio" if domain else "(رابط الراديو غير متاح)"
        await self.highrise.chat(
            f"🎵 بوت الموسيقى جاهز!\n"
            f"📡 رابط الراديو: {stream_url}\n"
            f"• /اسم الأغنية — أضف أغنية\n"
            f"• تخطى — تخطَّ الحالية\n"
            f"• قائمة — عرض القائمة"
        )

    async def on_chat(self, user: User, message: str) -> None:
        msg = message.strip()

        if msg == "تخطى":
            await self._handle_skip(user)
        elif msg == "قائمة":
            await self._handle_queue_list()
        elif msg.startswith("/radio "):
            await self._handle_set_radio(user, msg)
        elif msg.startswith("/"):
            query = msg[1:].strip()
            if query:
                await self._handle_play(user, query)

    # ------------------------------------------------------------------
    # Command handlers
    # ------------------------------------------------------------------

    async def _handle_play(self, user: User, query: str) -> None:
        if not self._radio_source_url:
            await self.highrise.chat(config.MSG_NO_RADIO)
            return

        await self.highrise.chat(config.MSG_SEARCHING.format(query=query))

        song = await youtube.search_and_get(query, user.username)
        if song is None:
            await self.highrise.chat(config.MSG_NOT_FOUND.format(query=query))
            return

        pos = await self.queue.add(song)
        await self.highrise.chat(
            config.MSG_ADDED_QUEUE.format(title=song.title, pos=pos)
        )

        # Ensure the player loop is running — safe to call even if already active
        self._ensure_player_running()

    async def _handle_skip(self, user: User) -> None:
        if self.queue.current is None and len(self.queue) == 0:
            await self.highrise.chat(config.MSG_QUEUE_EMPTY)
            return

        # 1. Clear current in the queue state
        await self.queue.skip()
        # 2. Stop the ffmpeg process
        await streamer.skip()

        await self.highrise.chat(config.MSG_SKIPPED)

    async def _handle_queue_list(self) -> None:
        pending = self.queue.pending
        current = self.queue.current

        lines: list[str] = []
        if current:
            lines.append(f"▶ {current.title} (يُشغَّل الآن)")
        for i, s in enumerate(pending, 1):
            lines.append(f"{i}. {s.title}")

        if not lines:
            await self.highrise.chat(config.MSG_QUEUE_EMPTY)
        else:
            await self.highrise.chat(
                config.MSG_QUEUE_LIST.format(items="\n".join(lines))
            )

    async def _handle_set_radio(self, user: User, msg: str) -> None:
        """Set the radio source URL — restricted to admin users."""
        if not self._is_admin(user):
            await self.highrise.chat("⛔ هذا الأمر متاح للمسؤولين فقط.")
            return

        parts = msg.split(" ", 1)
        if len(parts) < 2 or not parts[1].strip():
            await self.highrise.chat("⚠️ الاستخدام: /radio <رابط>")
            return

        url = parts[1].strip()
        if not self._is_safe_url(url):
            await self.highrise.chat(
                "❌ رابط غير مقبول. يُسمح بـ icecast:// أو shout:// أو http(s):// فقط."
            )
            return

        self._radio_source_url = url
        logger.info("Radio source URL set to: %s by %s", url, user.username)
        await self.highrise.chat(config.MSG_RADIO_SET.format(url=url))

    # ------------------------------------------------------------------
    # Player loop — pops songs from queue and streams them sequentially
    # ------------------------------------------------------------------

    def _ensure_player_running(self) -> None:
        """Start the player loop task if it is not already running."""
        if self._player_task is None or self._player_task.done():
            self._player_task = asyncio.create_task(self._player_loop())

    async def _player_loop(self) -> None:
        """
        Continuously pops songs from the queue and streams them one by one.
        Uses event-based waiting so newly enqueued songs are never stranded.
        """
        logger.info("Player loop started")
        while True:
            song = await self.queue.next()
            if song is None:
                # Queue is confirmed empty — exit loop (will be restarted on next enqueue)
                break

            await self.highrise.chat(config.MSG_NOW_PLAYING.format(title=song.title))
            logger.info("Now playing: %s", song.title)

            try:
                await streamer.stream_song(song.url, self._radio_source_url)
            except Exception as exc:
                logger.error("Error streaming %s: %s", song.title, exc)
                await self.highrise.chat(config.MSG_ERROR.format(error=str(exc)))

            # Clear current after song ends (skip already clears it earlier)
            if self.queue.current is song:
                await self.queue.skip()

            await asyncio.sleep(0.5)

        logger.info("Player loop finished — queue empty")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _is_admin(self, user: User) -> bool:
        """Return True if user is in the admin list or if no admins configured."""
        if not _ADMIN_USERS:
            # No admin list configured → allow anyone (setup mode)
            return True
        return user.username in _ADMIN_USERS

    @staticmethod
    def _is_safe_url(url: str) -> bool:
        try:
            parsed = urlparse(url)
            return parsed.scheme in _ALLOWED_SCHEMES and bool(parsed.netloc)
        except Exception:
            return False
