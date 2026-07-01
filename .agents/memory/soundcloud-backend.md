---
name: SoundCloud backend for music bot
description: Why the bot uses SoundCloud instead of YouTube for audio search/streaming
---

## Rule
Always use SoundCloud (`scsearch1:`) via yt-dlp — never YouTube — for the Highrise music bot.

**Why:** YouTube blocks yt-dlp requests from Replit server IPs with "Sign in to confirm you're not a bot". All player_client bypass attempts (android, ios, tv_embedded) fail. Invidious and Piped public instances also fail (403/DNS/SSL). SoundCloud has no such restriction and works reliably.

**How to apply:** In `bot/youtube.py`, the search prefix must be `scsearch1:{query}`. Do not switch back to `ytsearch1` or any YouTube URL without first verifying the IP block is resolved (e.g. via rotating proxy or cookie auth).
