"""Adminlarga xabar yuborish."""
import logging

from aiogram.types import BufferedInputFile

from . import config, roles
from .loader import bot

log = logging.getLogger(__name__)


def admin_targets() -> list[int]:
    return [config.ADMIN_CHAT_ID] if config.ADMIN_CHAT_ID else roles.admin_ids()


async def to_admins(text: str, photo: bytes | None = None, reply_markup=None) -> None:
    for chat_id in admin_targets():
        try:
            if photo:
                await bot.send_photo(
                    chat_id,
                    BufferedInputFile(photo, filename="foto.jpg"),
                    caption=text,
                    reply_markup=reply_markup,
                )
            else:
                await bot.send_message(chat_id, text, reply_markup=reply_markup)
        except Exception as e:  # admin botni bloklagan bo'lishi mumkin
            log.warning("Adminga yuborilmadi %s: %s", chat_id, e)


async def to_user(tg_id: int, text: str, reply_markup=None) -> None:
    try:
        await bot.send_message(tg_id, text, reply_markup=reply_markup)
    except Exception as e:
        log.warning("Xodimga yuborilmadi %s: %s", tg_id, e)


async def document_to_user(tg_id: int, data: bytes, filename: str, caption: str = "") -> bool:
    try:
        await bot.send_document(tg_id, BufferedInputFile(data, filename=filename), caption=caption)
        return True
    except Exception as e:
        log.warning("Hujjat yuborilmadi %s: %s", tg_id, e)
        return False
