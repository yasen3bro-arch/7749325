"""Music queue manager — thread-safe async queue for song playback."""

import asyncio
from dataclasses import dataclass
from typing import Optional


@dataclass
class Song:
    title: str
    url: str          # Direct audio/stream URL from yt-dlp
    webpage_url: str  # YouTube page URL
    duration: int     # seconds
    requested_by: str # Highrise username


class MusicQueue:
    def __init__(self) -> None:
        self._queue: list[Song] = []
        self._current: Optional[Song] = None
        self._lock = asyncio.Lock()
        # Signalled whenever a song is added so the player loop wakes up
        self._song_available = asyncio.Event()

    async def add(self, song: Song) -> int:
        """Add a song and return its 1-based position in the queue."""
        async with self._lock:
            self._queue.append(song)
            pos = len(self._queue)
        self._song_available.set()   # wake up a waiting player loop
        return pos

    async def next(self) -> Optional[Song]:
        """
        Wait until a song is available, then pop and return it.
        Returns None only if the queue is empty AND the skip event fired
        while the queue was already empty (i.e. nothing more to play).
        """
        while True:
            async with self._lock:
                if self._queue:
                    self._current = self._queue.pop(0)
                    # Reset the event only when the queue is now empty
                    if not self._queue:
                        self._song_available.clear()
                    return self._current
                else:
                    self._song_available.clear()

            # Queue was empty — wait until a song is added or a short timeout
            try:
                await asyncio.wait_for(self._song_available.wait(), timeout=0.5)
            except asyncio.TimeoutError:
                pass

            # After waking up, if still empty after another check → stop loop
            async with self._lock:
                if not self._queue:
                    return None

    async def skip(self) -> bool:
        """Clear current song state. Returns True if something was playing."""
        async with self._lock:
            had_current = self._current is not None
            self._current = None
        return had_current

    async def clear(self) -> None:
        async with self._lock:
            self._queue.clear()
            self._current = None
        self._song_available.clear()

    @property
    def current(self) -> Optional[Song]:
        return self._current

    @property
    def pending(self) -> list[Song]:
        return list(self._queue)

    def __len__(self) -> int:
        return len(self._queue)
