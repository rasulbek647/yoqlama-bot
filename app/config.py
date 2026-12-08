"""Sozlamalar — hammasi .env (yoki Railway Variables) dan o'qiladi."""
import os
from zoneinfo import ZoneInfo


def _env(name: str, default: str | None = None) -> str:
    val = os.getenv(name, default)
    if val is None:
        raise RuntimeError(f"{name} o'zgaruvchisi berilmagan (.env yoki Railway Variables)")
    return val.strip()


def _load_dotenv(path: str = ".env") -> None:
    """python-dotenv'siz oddiy .env o'qish (lokal ishlatish uchun)."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_dotenv()

BOT_TOKEN = _env("BOT_TOKEN", "")
# Adminlar Telegram ID lari, vergul bilan: 12345,67890
ADMIN_LIST = [int(x) for x in _env("ADMIN_IDS", "").replace(" ", "").split(",") if x]
ADMIN_IDS = set(ADMIN_LIST)
# Bosh admin: yo'qlamani tahrirlash va adminlarni boshqarish faqat unda.
# OWNER_ID berilmasa — ADMIN_IDS dagi birinchi ID.
OWNER_ID = int(_env("OWNER_ID", "0") or 0) or (ADMIN_LIST[0] if ADMIN_LIST else 0)
# Xabarlar boradigan guruh (ixtiyoriy). Bo'lmasa har bir adminga alohida boradi.
ADMIN_CHAT_ID = int(_env("ADMIN_CHAT_ID", "0") or 0)

# Mini App manzili (https bo'lishi shart), masalan: https://yoqlama.up.railway.app
WEBAPP_URL = _env("WEBAPP_URL", "").rstrip("/")
PORT = int(_env("PORT", "8080"))

DB_PATH = _env("DB_PATH", "yoqlama.db")
TZ = ZoneInfo(_env("TZ_NAME", "Asia/Tashkent"))

RADIUS_M = int(_env("RADIUS_M", "500"))            # filialdan necha metr ichida
FACE_THRESHOLD = float(_env("FACE_THRESHOLD", "0.5"))  # kichikroq = qattiqroq
# Har bir keldi/ketdi haqida rasm bilan adminga xabar yuborish (1) yoki yubormaslik (0)
PHOTO_ALL = _env("PHOTO_ALL", "0") == "1"
# Ish haqi sayti botdan yo'qlamani olib ketishi uchun maxfiy kalit (bo'sh bo'lsa eksport o'chiq)
EXPORT_KALIT = _env("EXPORT_KALIT", "")
