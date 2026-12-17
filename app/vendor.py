"""face-api.js va yuz modellarini bot serverining o'zidan berish.

Telefon kutubxona va modellarni chet eldagi CDN'dan emas, botning o'z manzilidan yuklaydi
va uzoq muddat keshlaydi — Mini App tezroq ochiladi. Fayllar bot ishga tushganda CDN'dan
bir marta yuklab olinadi (webapp/vendor/ papkasiga). Fayl hali tayyor bo'lmasa, so'rov
CDN'ga yo'naltiriladi — ya'ni hech qachon ishlamay qolmaydi.
"""
import asyncio
import json
import logging
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, web

log = logging.getLogger("vendor")

VERSION = "1.7.15"
CDN = f"https://cdn.jsdelivr.net/npm/@vladmandic/face-api@{VERSION}"
DIR = Path(__file__).resolve().parent.parent / "webapp" / "vendor"

_MODELS = ["tiny_face_detector_model", "face_landmark_68_tiny_model",
           "face_landmark_68_model", "face_recognition_model"]
# brauzerdagi nom -> CDN'dagi yo'l
FILES = {"face-api.js": "dist/face-api.js"}
for _m in _MODELS:
    FILES[f"models/{_m}-weights_manifest.json"] = f"model/{_m}-weights_manifest.json"
    FILES[f"models/{_m}.bin"] = f"model/{_m}.bin"

CACHE = {"Cache-Control": "public, max-age=31536000, immutable"}


async def download_all() -> None:
    """Yo'q fayllarni CDN'dan yuklab oladi. Xato bo'lsa — bot baribir ishlayveradi."""
    try:
        async with ClientSession(timeout=ClientTimeout(total=180)) as s:
            for name, src in FILES.items():
                path = DIR / name
                if path.exists() and path.stat().st_size > 0:
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                async with s.get(f"{CDN}/{src}") as r:
                    if r.status != 200:
                        log.warning("Yuklab bo'lmadi %s: %s", name, r.status)
                        continue
                    data = await r.read()
                if name.endswith(".json"):
                    json.loads(data)  # buzilgan javobni saqlamaymiz
                tmp = path.with_suffix(path.suffix + ".tmp")
                tmp.write_bytes(data)
                tmp.replace(path)
        log.info("Yuz modellari tayyor (%s)", DIR)
    except Exception as e:  # internet bo'lmasa ham bot to'xtamasin
        log.warning("Yuz modellarini yuklashda xato: %s — CDN ishlatiladi", e)


async def serve(request: web.Request) -> web.StreamResponse:
    name = request.match_info["name"]
    if name not in FILES:
        raise web.HTTPNotFound()
    path = DIR / name
    if path.exists() and path.stat().st_size > 0:
        return web.FileResponse(path, headers=CACHE)
    raise web.HTTPFound(f"{CDN}/{FILES[name]}")


def start_download() -> asyncio.Task:
    return asyncio.create_task(download_all())
