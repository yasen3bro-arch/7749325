"""
Highrise Music Bot
==================
الأوامر:
  /اسم الأغنية   →  ابحث وأضف إلى قائمة الانتظار    (DJs + المالك)
  تخطى           →  تخطَّ الأغنية الحالية             (DJs + المالك)
  قائمة          →  اعرض قائمة الانتظار              (DJs + المالك)
  اضف @مستخدم   →  أضف مستخدم كـ DJ                  (المالك فقط)
  ازل @مستخدم   →  احذف مستخدم من قائمة DJs          (المالك فقط)
  djs            →  اعرض قائمة DJs الحالية            (المالك فقط)
"""

import asyncio
import logging
import os
from typing import Optional

from highrise import BaseBot, User  # type: ignore

import config
import permissions
import silence_keeper
from queue_manager import MusicQueue
import youtube
import streamer

logger = logging.getLogger(__name__)


class MusicBot(BaseBot):
    def __init__(self) -> None:
        super().__init__()
        self.queue = MusicQueue()
        self._player_task: Optional[asyncio.Task] = None  # type: ignore
        self._radio_source_url: str = config.RADIO_SOURCE_URL

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def on_start(self, session_metadata) -> None:  # type: ignore
        logger.info("Bot connected to room %s", config.ROOM_ID)
        # Start permanent silence on /silence mount (Icecast fallback)
        if self._radio_source_url:
            await silence_keeper.start(self._radio_source_url)
        domain = os.environ.get("REPLIT_DEV_DOMAIN", "")
        stream_url = f"https://{domain}/api/radio" if domain else "—"
        await self.highrise.chat(
            f"🎵 بوت الموسيقى جاهز!\n"
            f"📡 رابط الراديو: {stream_url}\n"
            f"• /اسم الأغنية — أضف أغنية\n"
            f"• تخطى — تخطَّ الحالية\n"
            f"• قائمة — عرض القائمة"
        )

    async def on_chat(self, user: User, message: str) -> None:
        msg = message.strip()
        if not msg:
            return

        # Split into tokens for exact command matching
        parts = msg.split()
        cmd = parts[0]   # first word, e.g. "اضف" / "ازل" / "djs" / "تخطى" / "قائمة"

        # ── أوامر المالك فقط ───────────────────────────────────────────
        if cmd in ("اضف", "ازل", "djs"):
            if not permissions.is_owner(user.username):
                return  # تجاهل صامت
            if cmd == "اضف":
                await self._handle_add_dj(parts)
            elif cmd == "ازل":
                await self._handle_remove_dj(parts)
            else:
                await self._handle_list_djs()
            return

        # ── أوامر DJs والمالك ──────────────────────────────────────────
        if not permissions.is_allowed(user.username):
            return  # تجاهل صامت

        if cmd == "تخطى":
            await self._handle_skip()
        elif cmd == "قائمة":
            await self._handle_queue_list()
        elif msg.startswith("/"):
            query = msg[1:].strip()
            if query:
                await self._handle_play(user, query)

    # ------------------------------------------------------------------
    # أوامر المالك
    # ------------------------------------------------------------------

    async def _handle_add_dj(self, parts: list[str]) -> None:
        """اضف @مستخدم  أو  اضف مستخدم"""
        if len(parts) < 2 or not parts[1].strip():
            await self.highrise.chat("⚠️ الاستخدام: اضف @مستخدم")
            return
        username = parts[1].lstrip("@").strip()
        if not username:
            await self.highrise.chat("⚠️ الاستخدام: اضف @مستخدم")
            return
        if permissions.add_dj(username):
            await self.highrise.chat(f"✅ تمت إضافة @{username} كـ DJ 🎧")
            logger.info("DJ added: %s", username)
        else:
            await self.highrise.chat(
                f"⚠️ @{username} موجود مسبقاً في القائمة أو لا يمكن إضافته."
            )

    async def _handle_remove_dj(self, parts: list[str]) -> None:
        """ازل @مستخدم  أو  ازل مستخدم"""
        if len(parts) < 2 or not parts[1].strip():
            await self.highrise.chat("⚠️ الاستخدام: ازل @مستخدم")
            return
        username = parts[1].lstrip("@").strip()
        if not username:
            await self.highrise.chat("⚠️ الاستخدام: ازل @مستخدم")
            return
        if permissions.remove_dj(username):
            await self.highrise.chat(f"🗑️ تمت إزالة @{username} من قائمة DJs.")
            logger.info("DJ removed: %s", username)
        else:
            await self.highrise.chat(f"⚠️ @{username} غير موجود في قائمة DJs.")

    async def _handle_list_djs(self) -> None:
        djs = permissions.list_djs()
        owner = permissions.OWNER_USERNAME
        if djs:
            names = "\n".join(f"• {d}" for d in djs)
            await self.highrise.chat(f"🎧 DJs المضافون:\n{names}\n\n👑 المالك: {owner}")
        else:
            await self.highrise.chat(f"📭 لا يوجد DJs مضافون.\n👑 المالك: {owner}")

    # ------------------------------------------------------------------
    # أوامر الموسيقى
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
                # webpage_url is the YouTube page URL — streamer handles extraction
                await streamer.stream_song(song.webpage_url, self._radio_source_url)
            except Exception as exc:
                logger.error("Error streaming %s: %s", song.title, exc)
                await self.highrise.chat(config.MSG_ERROR.format(error=str(exc)))

            if self.queue.current is song:
                await self.queue.skip()

            await asyncio.sleep(0.5)

        logger.info("Player loop finished — queue empty")
