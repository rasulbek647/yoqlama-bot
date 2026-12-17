"""Mini App uchun HTTP API (aiohttp)."""
import base64
import hmac
import html
import logging
from datetime import date
from pathlib import Path

from aiohttp import web

from . import config, db, keyboards, notify, report, roles, vendor
from .utils import (
    best_face_distance,
    face_distance,
    nearest_branch,
    now,
    valid_descriptor,
    validate_init_data,
)

log = logging.getLogger(__name__)
WEBAPP_DIR = Path(__file__).resolve().parent.parent / "webapp"
MAX_PHOTO_BYTES = 400_000


def _err(msg: str, status: int = 400) -> web.Response:
    return web.json_response({"ok": False, "error": msg}, status=status)


def _decode_photo(data_url: str | None) -> bytes | None:
    if not data_url or not isinstance(data_url, str) or "," not in data_url:
        return None
    try:
        raw = base64.b64decode(data_url.split(",", 1)[1], validate=True)
    except (ValueError, TypeError):
        return None
    if len(raw) > MAX_PHOTO_BYTES or not raw.startswith(b"\xff\xd8"):  # faqat JPEG
        return None
    return raw


async def _auth(request: web.Request):
    """Body'ni o'qiydi va Telegram imzosini tekshiradi."""
    try:
        body = await request.json()
    except Exception:
        return None, None
    user = validate_init_data(body.get("initData", ""), config.BOT_TOKEN)
    return user, body


def _staff_state(staff) -> str:
    if staff is None:
        return "unregistered"
    if staff["status"] == "blocked":
        return "blocked"
    if not db.get_faces(staff["id"]):
        return "need_face"
    if staff["status"] == "pending":
        return "pending"
    return "active"


# ---------- /api/me ----------
async def me(request: web.Request) -> web.Response:
    user, _ = await _auth(request)
    if not user:
        return _err("Telegram orqali oching", 401)
    staff = db.get_staff_by_tg(user["id"])
    state = _staff_state(staff)
    resp = {"ok": True, "state": state, "radius": config.RADIUS_M, "mavzu": db.get_setting("mavzu", "oddiy")}
    if staff:
        resp["name"] = staff["full_name"]
        rec = db.get_attendance(staff["id"], now().strftime("%Y-%m-%d"))
        resp["today"] = {
            "in": rec["in_time"][:5] if rec and rec["in_time"] else None,
            "out": rec["out_time"][:5] if rec and rec["out_time"] else None,
        }
        if roles.is_admin(user["id"]):  # «Oxirgi kunlar» faqat adminlarga
            resp["tarix"] = [
                {"sana": r["day"], "keldi": (r["in_time"] or "")[:5] or None, "ketdi": (r["out_time"] or "")[:5] or None}
                for r in db.last_days(staff["id"], 7)
            ]
    return web.json_response(resp)


# ---------- /api/enroll ----------
async def enroll(request: web.Request) -> web.Response:
    user, body = await _auth(request)
    if not user:
        return _err("Telegram orqali oching", 401)
    staff = db.get_staff_by_tg(user["id"])
    state = _staff_state(staff)
    if state == "unregistered":
        return _err("Avval botda /start bosib ro'yxatdan o'ting")
    if state != "need_face":
        return _err("Yuz allaqachon olingan. Qayta olish uchun adminga murojaat qiling")

    descs = body.get("descriptors")
    if not isinstance(descs, list) or not (3 <= len(descs) <= 6) or not all(valid_descriptor(d) for d in descs):
        return _err("Yuz ma'lumoti noto'g'ri, qaytadan urinib ko'ring")
    # Hamma rasmlar bitta odamniki ekanini tekshiramiz
    for i in range(len(descs)):
        for j in range(i + 1, len(descs)):
            if face_distance(descs[i], descs[j]) > 0.45:
                return _err("Rasmlar bir-biriga mos kelmadi. Yorug' joyda, kameraga to'g'ri qarab qaytadan urining")

    db.replace_faces(staff["id"], descs)
    db.set_status(staff["id"], "pending")
    photo = _decode_photo(body.get("photo"))
    text = (
        f"🆕 <b>Yangi xodim yuzini ro'yxatdan o'tkazdi</b>\n"
        f"👤 {html.escape(staff['full_name'])}\n"
        f"📱 {html.escape(staff['phone'] or '-')}\n"
        f"🆔 <code>{staff['tg_id']}</code>\n\nRasm shu odamnikimi? Tasdiqlang."
    )
    await notify.to_admins(text, photo=photo, reply_markup=keyboards.approve_kb(staff["id"]))
    return web.json_response({"ok": True, "message": "Yuzingiz saqlandi. Admin tasdiqlashini kuting."})


# ---------- /api/mark ----------
async def mark(request: web.Request) -> web.Response:
    user, body = await _auth(request)
    if not user:
        return _err("Telegram orqali oching", 401)
    staff = db.get_staff_by_tg(user["id"])
    state = _staff_state(staff)
    if state != "active":
        return _err({
            "unregistered": "Avval botda /start bosib ro'yxatdan o'ting",
            "blocked": "Siz bloklangansiz. Adminga murojaat qiling",
            "need_face": "Avval yuzingizni ro'yxatdan o'tkazing",
            "pending": "Admin hali tasdiqlamadi",
        }[state])

    kind = body.get("type")
    if kind not in ("in", "out"):
        return _err("Noto'g'ri so'rov")

    # 1) Yuz — bir nechta kadr keladi, eng yaxshi moslik olinadi
    probes = body.get("descriptors")
    if not isinstance(probes, list):
        probes = [body.get("descriptor")]
    probes = [d for d in probes[:6] if valid_descriptor(d)]
    if not probes:
        return _err("Yuz aniqlanmadi, qaytadan urinib ko'ring")
    known = db.get_faces(staff["id"])
    scored = sorted((best_face_distance(d, known), i) for i, d in enumerate(probes))
    dist_face, best_i = scored[0]
    if dist_face > config.FACE_THRESHOLD:
        log.info("Yuz mos emas: staff=%s dist=%.3f", staff["id"], dist_face)
        return _err("❌ Yuz mos kelmadi. Yorug' joyda, kameraga to'g'ri qarab qaytadan urining")

    # 2) Joylashuv
    try:
        lat, lon = float(body.get("lat")), float(body.get("lon"))
    except (TypeError, ValueError):
        return _err("Joylashuv olinmadi. Telefonda GPS'ni yoqing")
    acc = body.get("acc")
    if isinstance(acc, (int, float)) and acc > 1000:
        return _err("GPS aniqligi juda past. Ochiq joyga chiqib, GPS'ni yoqib qayta urining")
    branches = db.list_branches()
    if not branches:
        return _err("Hali filiallar qo'shilmagan. Adminga ayting")
    branch, dist_m = nearest_branch(lat, lon, branches)
    if dist_m > config.RADIUS_M:
        return _err(
            f"📍 Siz eng yaqin filialdan ({branch['name']}) {int(dist_m)} m uzoqdasiz. "
            f"Yo'qlama faqat {config.RADIUS_M} m ichida qilinadi"
        )

    # Yaxshi moslik bo'lsa, shu izni namunalarga qo'shamiz (keyingi safar tanish osonlashadi)
    if dist_face <= config.FACE_THRESHOLD * 0.85:
        try:
            db.learn_face(staff["id"], probes[best_i])
        except Exception:
            log.exception("learn_face")

    # 3) Yozish
    t = now()
    day, time_s = t.strftime("%Y-%m-%d"), t.strftime("%H:%M:%S")
    rec = db.get_attendance(staff["id"], day)
    photo = _decode_photo(body.get("photo"))
    name = html.escape(staff["full_name"])
    bname = html.escape(branch["name"])

    if kind == "in":
        if rec and rec["in_time"]:
            return _err(f"Siz bugun {rec['in_time'][:5]} da kelganingizni belgilagansiz")
        db.mark_in(staff["id"], day, time_s, branch["id"], int(dist_m))
        if config.PHOTO_ALL:
            await notify.to_admins(f"✅ <b>{name}</b> keldi — {time_s[:5]}\n🏢 {bname}", photo=photo)
        msg = f"✅ Keldingiz: {time_s[:5]}. Ishingizga omad!"
        return web.json_response({"ok": True, "message": msg, "time": time_s[:5]})

    # kind == "out"
    if not rec or not rec["in_time"]:
        return _err("Bugun kelganingiz belgilanmagan. Avval «Keldim» ni bosing")
    db.mark_out(staff["id"], day, time_s, branch["id"], int(dist_m))
    if config.PHOTO_ALL:
        await notify.to_admins(f"🏁 <b>{name}</b> ketdi — {time_s[:5]}\n🏢 {bname}", photo=photo)
    return web.json_response({"ok": True, "message": f"🏁 Ketdingiz: {time_s[:5]}. Xayr!", "time": time_s[:5]})


# ---------- /api/hisobot: adminlar uchun jonli hisobot (Mini App) ----------
def _oy(body) -> tuple[int, int]:
    t = now()
    try:
        y, m = map(int, str(body.get("oy") or "").split("-"))
        date(y, m, 1)
        return y, m
    except (ValueError, TypeError):
        return t.year, t.month


async def hisobot(request: web.Request) -> web.Response:
    user, body = await _auth(request)
    if not user:
        return _err("Sahifa eskirdi — yopib, qayta oching", 401)
    if not roles.is_admin(user["id"]):
        return _err("Faqat adminlar uchun", 403)
    y, m = _oy(body)
    t = now()
    xodimlar = report.month_stats(y, m, t.date())
    return web.json_response({
        "ok": True, "oy": f"{y:04d}-{m:02d}", "oy_nomi": f"{report.MONTHS[m]} {y}",
        "joriy": (y, m) == (t.year, t.month), "vaqt": t.strftime("%H:%M:%S"), "bugun": t.date().isoformat(),
        "mavzu": db.get_setting("mavzu", "oddiy"), "xodimlar": xodimlar,
    })


async def hisobot_excel(request: web.Request) -> web.Response:
    user, body = await _auth(request)
    if not user:
        return _err("Sahifa eskirdi — yopib, qayta oching", 401)
    if not roles.is_admin(user["id"]):
        return _err("Faqat adminlar uchun", 403)
    y, m = _oy(body)
    data, fname = report.build_month(y, m, today=now().date())
    sent = await notify.document_to_user(
        user["id"], data, fname, caption=f"📄 {report.MONTHS[m]} {y} — yo'qlama hisoboti ({now().strftime('%H:%M')} holati)")
    if not sent:
        return _err("Fayl yuborilmadi. Botga /start yozib, qayta urining")
    return web.json_response({"ok": True})


# ---------- /api/export: ish haqi sayti uchun ----------
async def export(request: web.Request) -> web.Response:
    """GET /api/export?dan=2026-12-01&gacha=2026-12-31   sarlavha: X-Kalit: <EXPORT_KALIT>"""
    kalit = config.EXPORT_KALIT
    if not kalit or not hmac.compare_digest(request.headers.get("X-Kalit", ""), kalit):
        return _err("Kalit noto'g'ri", 403)
    try:
        dan = date.fromisoformat(request.query.get("dan", ""))
        gacha = date.fromisoformat(request.query.get("gacha", ""))
    except ValueError:
        return _err("dan/gacha sanalari YYYY-MM-DD ko'rinishida bo'lsin")
    if gacha < dan or (gacha - dan).days > 92:
        return _err("Oraliq 92 kundan oshmasin")
    rows = db.export_records(dan.isoformat(), gacha.isoformat())
    return web.json_response({
        "ok": True,
        "yozuvlar": [
            {
                "sana": r["day"],
                "keldi": r["in_time"][:5],
                "ketdi": r["out_time"][:5] if r["out_time"] else None,
                "telegram_id": r["tg_id"],
                "telefon": r["phone"],
                "ism": r["full_name"],
                "filial": r["branch_name"],
            }
            for r in rows
        ],
    })


# ---------- Statik fayllar ----------
async def index(_request: web.Request) -> web.FileResponse:
    return web.FileResponse(WEBAPP_DIR / "index.html", headers={"Cache-Control": "no-cache"})


async def health(_request: web.Request) -> web.Response:
    return web.Response(text="ok")


def build_app() -> web.Application:
    app = web.Application(client_max_size=2 * 1024 * 1024)
    app.router.add_get("/", index)
    app.router.add_get("/health", health)
    app.router.add_post("/api/me", me)
    app.router.add_post("/api/enroll", enroll)
    app.router.add_post("/api/mark", mark)
    app.router.add_get("/api/export", export)
    app.router.add_post("/api/hisobot", hisobot)
    app.router.add_post("/api/hisobot/excel", hisobot_excel)
    app.router.add_get("/vendor/{name:.+}", vendor.serve)
    app.router.add_static("/static/", WEBAPP_DIR, show_index=False)
    return app
