"""
Highrise Music Bot
==================
Commands — متاح للمشرفين وأصحاب الغرفة فقط:
  /اسم الأغنية   →  ابحث وأضف الأغنية إلى قائمة الانتظار
  تخطى           →  تخطَّ الأغنية الحالية
  قائمة          →  اعرض قائمة الانتظار
  /radio <url>   →  اضبط رابط الراديو (designer فقط)
"""

import asyncio
import logging
import os
from typing import Optional
from urllib.parse import urlparse

from highrise import BaseBot, User  # type: ignore
from highrise.models import RoomPermissions  # type: ignore

import config
from queue_manager import MusicQueue, Song
import youtube
import streamer

logger = logging.getLogger(__name__)

_ALLOWED_SCHEMES = {"icecast", "shout", "http", "https"}


class MusicBot(BaseBot):
    def __init__(self) -> None:
        super().__init__()
        self.queue = MusicQueue()
        self._player_task: Optional[asyncio.Task] = None  # type: ignore
        self._radio_source_url: str = config.RADIO_SOURCE_URL
        self._radio_stream_url: str = config.RADIO_STREAM_URL

    # ------------------------------------------------------------------
    # Highrise lifecycle
    # ------------------------------------------------------------------

    async def on_start(self, session_metadata) -> None:  # type: ignore
        logger.info("Bot connected to room %s", config.ROOM_ID)
        domain = os.environ.get("REPLIT_DEV_DOMAIN", "")
        stream_url = f"https://{domain}/api/radio" if domain else "—"
        await self.highrise.chat(
            f"🎵 بوت الموسيقى جاهز! (للمشرفين فقط)\n"
            f"📡 رابط الراديو: {stream_url}\n"
            f"• /اسم الأغنية — أضف أغنية\n"
            f"• تخطى — تخطَّ الحالية\n"
            f"• قائمة — عرض القائمة"
        )

    async def on_chat(self, user: User, message: str) -> None:
        msg = message.strip()

        # Only these keywords need handling
        if msg not in ("تخطى", "قائمة") and not msg.startswith("/"):
            return

        # Check permission for every command
        if not await self._has_permission(user):
            return  # silently ignore unauthorised users

        if msg == "تخطى":
            await self._handle_skip()
        elif msg == "قائمة":
            await self._handle_queue_list()
        elif msg.startswith("/radio "):
            await self._handle_set_radio(user, msg)
        elif msg.startswith("/"):
            query = msg[1:].strip()
            if query:
                await self._handle_play(user, query)

    # ------------------------------------------------------------------
    # Permission check
    # ------------------------------------------------------------------

    async def _has_permission(self, user: User) -> bool:
        """Return True if user is a moderator or designer (room owner counts as designer)."""
        try:
            perms = await self.highrise.get_room_privilege(user.id)
            if isinstance(perms, RoomPermissions):
                return bool(perms.moderator or perms.designer)
            return False
        except Exception as exc:
            logger.warning("Permission check failed for %s: %s", user.username, exc)
            return False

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
        self._ensure_player_running()

    async def _handle_skip(self) -> None:
        if self.queue.current is None and len(self.queue) == 0:
            await self.highrise.chat(config.MSG_QUEUE_EMPTY)
            return
        await self.queue.skip()
        await streamer.skip()
        await self.highrise.chat(config.MSG_SKIPPED)

    async def _handle_queue_list(self) -> None:
        current = self.queue.current
        pending = self.queue.pending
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
        """Set the radio source URL — designers only."""
        # Require designer (higher than moderator)
        try:
            perms = await self.highrise.get_room_privilege(user.id)
            if not (isinstance(perms, RoomPermissions) and perms.designer):
                await self.highrise.chat("⛔ هذا الأمر للـ Designer فقط.")
                return
        except Exception:
            await self.highrise.chat("⛔ تعذّر التحقق من الصلاحيات.")
            return

        parts = msg.split(" ", 1)
        if len(parts) < 2 or not parts[1].strip():
            await self.highrise.chat("⚠️ الاستخدام: /radio <رابط>")
            return

        url = parts[1].strip()
        if not self._is_safe_url(url):
            await self.highrise.chat(
                "❌ رابط غير مقبول. يُسمح بـ icecast:// أو http(s):// فقط."
            )
            return

        self._radio_source_url = url
        logger.info("Radio source URL set by %s: %s", user.username, url)
        await self.highrise.chat(config.MSG_RADIO_SET.format(url=url))

    # ------------------------------------------------------------------
    # Player loop
    # ------------------------------------------------------------------

    def _ensure_player_running(self) -> None:
        if self._player_task is None or self._player_task.done():
            self._player_task = asyncio.create_task(self._player_loop())

    async def _player_loop(self) -> None:
        logger.info("Player loop started")
        while True:
            song = await self.queue.next()
            if song is None:
                break

            await self.highrise.chat(config.MSG_NOW_PLAYING.format(title=song.title))
            logger.info("Now playing: %s", song.title)

            try:
                # Pass the YouTube page URL — streamer handles extraction + piping
                await streamer.stream_song(song.webpage_url, self._radio_source_url)
            except Exception as exc:
                logger.error("Error streaming %s: %s", song.title, exc)
                await self.highrise.chat(config.MSG_ERROR.format(error=str(exc)))

            if self.queue.current is song:
                await self.queue.skip()

            await asyncio.sleep(0.5)

        logger.info("Player loop finished — queue empty")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _is_safe_url(url: str) -> bool:
        try:
            parsed = urlparse(url)
            return parsed.scheme in _ALLOWED_SCHEMES and bool(parsed.netloc)
        except Exception:
            return False
