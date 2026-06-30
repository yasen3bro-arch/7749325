# 🎵 Highrise Music Bot

بوت موسيقى لـ Highrise يبحث عن الأغاني في YouTube ويشغّلها عبر محطة راديو.

## الأوامر داخل الغرفة

| الأمر | الوظيفة |
|-------|---------|
| `/اسم الأغنية` | ابحث عن الأغنية وأضفها إلى قائمة الانتظار |
| `تخطى` | تخطَّ الأغنية الحالية |
| `قائمة` | اعرض قائمة الانتظار |
| `/radio <رابط>` | اضبط رابط الراديو (مالك البوت فقط) |

## متطلبات التشغيل

- Python 3.10+
- ffmpeg مثبّت على النظام
- محطة راديو (Icecast أو Shoutcast)

## إعداد محطة الراديو

بعد الحصول على رابط محطة الراديو، يمكنك ضبطه بطريقتين:

### 1. متغيرات البيئة (دائم)
```
RADIO_STREAM_URL = http://your-radio-host:8000/stream    # رابط الاستماع
RADIO_SOURCE_URL = icecast://source:password@your-radio-host:8000/stream  # رابط البث
```

### 2. أمر داخل الغرفة (مؤقت)
```
/radio icecast://source:password@host:8000/mount
```

## تشغيل البوت

```bash
cd bot
pip install -r requirements.txt
python main.py
```
