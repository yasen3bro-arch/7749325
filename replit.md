# Highrise Music Bot

بوت موسيقى لـ Highrise يبحث عن الأغاني في YouTube ويشغّلها في الغرفة عبر محطة راديو مع نظام قائمة انتظار كامل.

## Run & Operate

- `cd bot && python3 main.py` — تشغيل البوت (أو من workflow "Highrise Music Bot")
- `pnpm --filter @workspace/api-server run dev` — تشغيل API server

## أوامر البوت داخل الغرفة

| الأمر | الوظيفة |
|-------|---------|
| `/اسم الأغنية` | ابحث وأضف الأغنية لقائمة الانتظار |
| `تخطى` | تخطَّ الأغنية الحالية |
| `قائمة` | اعرض قائمة الانتظار |
| `/radio <رابط>` | اضبط رابط الراديو (مالك البوت) |

## Stack

- Python 3.11 + highrise-bot-sdk 25.1.0
- yt-dlp — بحث وتحميل صوت YouTube
- ffmpeg — بث الصوت إلى محطة الراديو
- asyncio — قائمة انتظار غير متزامنة

## Where things live

```
bot/
├── main.py          ← نقطة البداية
├── bot.py           ← منطق البوت والأوامر
├── config.py        ← إعدادات من متغيرات البيئة
├── queue_manager.py ← قائمة الانتظار
├── youtube.py       ← البحث في YouTube عبر yt-dlp
├── streamer.py      ← البث إلى الراديو عبر ffmpeg
└── requirements.txt
```

## Environment Variables

| المتغير | الوظيفة |
|---------|---------|
| `HIGHRISE_BOT_TOKEN` | رمز البوت من Highrise |
| `HIGHRISE_ROOM_ID` | معرّف الغرفة |
| `RADIO_SOURCE_URL` | رابط البث للراديو (icecast://source:pass@host:port/mount) |
| `RADIO_STREAM_URL` | رابط الاستماع للراديو (http://host:port/stream) |

## إعداد الراديو

بعد الحصول على رابط المحطة، اضبطها بإحدى طريقتين:

1. **متغير البيئة (دائم):** أضف `RADIO_SOURCE_URL` في Secrets
2. **أمر داخل الغرفة (مؤقت):** `/radio icecast://source:pass@host:port/mount`

## Architecture decisions

- البوت يعمل بـ asyncio ويستخدم task منفصل لتشغيل الأغاني تسلسلياً
- yt-dlp يعمل في thread pool حتى لا يوقف event loop
- ffmpeg يبث الصوت مباشرة من URL بدون تحميل كامل للملف

## User preferences

_Populate as you build._

## Gotchas

- يجب ضبط RADIO_SOURCE_URL قبل تشغيل الأغاني
- pendulum يحتاج Python 3.11 (لا يعمل مع 3.13)
- ffmpeg مثبّت مسبقاً في بيئة Replit
