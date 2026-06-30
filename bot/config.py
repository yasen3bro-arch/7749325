import os
from dotenv import load_dotenv

load_dotenv()

# Highrise credentials
BOT_TOKEN: str = os.environ.get("HIGHRISE_BOT_TOKEN", "")
ROOM_ID: str = os.environ.get("HIGHRISE_ROOM_ID", "")

# Radio station settings
# RADIO_STREAM_URL  = URL that listeners tune into  (e.g. http://host:port/stream)
# RADIO_SOURCE_URL  = URL the bot pushes audio TO   (e.g. icecast://source:pass@host:port/mount)
RADIO_STREAM_URL: str = os.environ.get("RADIO_STREAM_URL", "")
RADIO_SOURCE_URL: str = os.environ.get("RADIO_SOURCE_URL", "")

# Admin users — comma-separated Highrise usernames that can use /radio
# Leave empty to allow anyone (useful during initial setup)
RADIO_ADMIN_USERS: str = os.environ.get("RADIO_ADMIN_USERS", "")

# Bot messages (Arabic)
MSG_SEARCHING      = "🔍 جاري البحث عن: {query}"
MSG_ADDED_QUEUE    = "✅ تمت إضافة [{title}] إلى قائمة الانتظار (الموضع: {pos})"
MSG_NOW_PLAYING    = "🎵 يُشغَّل الآن: {title}"
MSG_SKIPPED        = "⏭️ تم تخطي الأغنية الحالية"
MSG_QUEUE_EMPTY    = "📭 قائمة الانتظار فارغة"
MSG_NOT_FOUND      = "❌ لم يتم العثور على الأغنية: {query}"
MSG_NO_RADIO       = "⚠️ لم يتم ضبط رابط محطة الراديو بعد — تواصل مع المسؤول"
MSG_ERROR          = "❌ حدث خطأ: {error}"
MSG_QUEUE_LIST     = "📋 قائمة الانتظار:\n{items}"
MSG_RADIO_SET      = "📡 تم ضبط رابط الراديو بنجاح"
