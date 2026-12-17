"""Ishga tushirish: Mini App serveri + Telegram bot bitta jarayonda."""
import asyncio
import logging

from aiogram.types import BotCommand, MenuButtonWebApp, WebAppInfo
from aiohttp import web

from app import config, db, vendor
from app.api import build_app
from app.bot import router
from app.loader import bot, dp

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")


async def main() -> None:
    if not config.BOT_TOKEN or not config.WEBAPP_URL.startswith("https://") or not config.ADMIN_IDS:
        raise SystemExit("BOT_TOKEN, WEBAPP_URL (https://...) va ADMIN_IDS ni to'ldiring")

    db.init()

    # 1) Mini App serveri
    runner = web.AppRunner(build_app())
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", config.PORT).start()
    log.info("Mini App serveri %s portda ishga tushdi", config.PORT)
    vendor.start_download()  # yuz modellarini serverga bir marta yuklab olish

    # 2) Bot sozlamalari: chap pastdagi menyu tugmasi Mini App'ni ochadi
    await bot.set_my_commands([BotCommand(command="start", description="Boshlash")])
    await bot.set_chat_menu_button(
        menu_button=MenuButtonWebApp(text="Yo'qlama", web_app=WebAppInfo(url=config.WEBAPP_URL + "/"))
    )

    # 3) Bot
    dp.include_router(router)
    await bot.delete_webhook(drop_pending_updates=True)
    try:
        await dp.start_polling(bot)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
