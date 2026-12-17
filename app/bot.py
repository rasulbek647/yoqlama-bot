"""Telegram bot: ro'yxatdan o'tish, admin boshqaruvi, hisobotlar."""
import html
import logging
from datetime import date, timedelta

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
)

from . import config, db, keyboards as kb, notify, report, roles
from .utils import now

log = logging.getLogger(__name__)
router = Router()


class Reg(StatesGroup):
    name = State()


class BranchAdd(StatesGroup):
    name = State()
    location = State()


class StaffEdit(StatesGroup):
    name = State()


is_admin = roles.is_admin
is_owner = roles.is_owner
can_edit = roles.can_edit


def menu_for(user_id: int):
    return kb.admin_menu(owner=is_owner(user_id)) if is_admin(user_id) else kb.staff_menu()


STATUS_TEXT = {
    "pending": "🟡 Admin tasdiqlashini kutmoqda",
    "active": "🟢 Faol",
    "blocked": "🔴 Bloklangan",
}


# =====================================================================
#  Ro'yxatdan o'tish (xodim)
# =====================================================================
@router.message(CommandStart())
async def start(message: Message, state: FSMContext) -> None:
    await state.clear()
    uid = message.from_user.id
    staff = db.get_staff_by_tg(uid)

    if is_admin(uid) and not staff:
        await message.answer(
            "Assalomu alaykum! Siz <b>admin</b>siz.\n\n"
            "Pastdagi tugmalar orqali xodimlar, filiallar va hisobotlarni boshqarasiz.\n"
            "O'zingiz ham yo'qlama qilmoqchi bo'lsangiz: /royxat",
            reply_markup=menu_for(uid),
        )
        return

    if staff:
        await message.answer(
            f"Assalomu alaykum, <b>{html.escape(staff['full_name'])}</b>!\n"
            f"Holatingiz: {STATUS_TEXT.get(staff['status'], staff['status'])}\n\n"
            "Kelganda va ketganda «📍 Yo'qlama» tugmasini bosing.",
            reply_markup=menu_for(uid),
        )
        await message.answer("👇", reply_markup=kb.open_app())
        return

    await message.answer(
        "Assalomu alaykum! Bu — xodimlar yo'qlamasi boti.\n\n"
        "Ro'yxatdan o'tish uchun telefon raqamingizni yuboring 👇",
        reply_markup=kb.contact_request(),
    )


@router.message(Command("royxat"))
async def register_cmd(message: Message, state: FSMContext) -> None:
    if db.get_staff_by_tg(message.from_user.id):
        await message.answer("Siz allaqachon ro'yxatdasiz.", reply_markup=kb.open_app())
        return
    await message.answer("Telefon raqamingizni yuboring 👇", reply_markup=kb.contact_request())


@router.message(F.contact)
async def got_contact(message: Message, state: FSMContext) -> None:
    if message.contact.user_id != message.from_user.id:
        await message.answer("Iltimos, <b>o'zingizning</b> raqamingizni tugma orqali yuboring.",
                             reply_markup=kb.contact_request())
        return
    await state.update_data(phone=message.contact.phone_number)
    await state.set_state(Reg.name)
    await message.answer("Ism-familiyangizni to'liq yozing (masalan: <i>Xasanov Temurbek</i>):",
                         reply_markup=ReplyKeyboardRemove())


@router.message(Reg.name, F.text)
async def got_name(message: Message, state: FSMContext) -> None:
    name = " ".join(message.text.split())
    if not (3 <= len(name) <= 60):
        await message.answer("Ism-familiya 3–60 harf oralig'ida bo'lsin. Qaytadan yozing:")
        return
    data = await state.get_data()
    await state.clear()
    db.create_staff(message.from_user.id, name, data.get("phone"))
    await message.answer(
        "Rahmat! Endi oxirgi qadam — <b>yuzingizni ro'yxatdan o'tkazing</b>.\n\n"
        "Yorug' joyda turing, telefonni yuz ro'parasida ushlang va ko'rsatmaga amal qiling.",
        reply_markup=menu_for(message.from_user.id),
    )
    await message.answer("👇", reply_markup=kb.open_app("📸 Yuzni ro'yxatdan o'tkazish"))


@router.message(F.text == kb.BTN_ATTEND)
async def attend_btn(message: Message) -> None:
    if not db.get_staff_by_tg(message.from_user.id):
        await message.answer("Avval ro'yxatdan o'ting: " + ("/royxat" if is_admin(message.from_user.id) else "/start"))
        return
    await message.answer("Kamerani ochish uchun bosing 👇", reply_markup=kb.open_app())


# =====================================================================
#  Admin: bugungi holat
# =====================================================================
@router.message(F.text == kb.BTN_TODAY)
async def today_status(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    day = now().strftime("%Y-%m-%d")
    recs = {r["staff_id"]: r for r in db.day_records(day)}
    staff = db.list_staff("active")
    came, absent = [], []
    for s in staff:
        r = recs.get(s["id"])
        name = html.escape(s["full_name"])
        if not r:
            absent.append(f"• {name}")
            continue
        line = f"• {name} — {r['in_time'][:5]}"
        if r["out_time"]:
            line += f" → {r['out_time'][:5]}"
        if r["branch_name"]:
            line += f" <i>({html.escape(r['branch_name'])})</i>"
        came.append(line)
    text = (
        f"📊 <b>Bugun, {now().strftime('%d.%m.%Y %H:%M')}</b>\n"
        f"Jami faol xodim: {len(staff)}\n\n"
        f"✅ <b>Kelganlar ({len(came)}):</b>\n" + ("\n".join(came) or "—") +
        f"\n\n⚪ <b>Bugun belgilamaganlar ({len(absent)}):</b>\n" + ("\n".join(absent) or "—")
    )
    await message.answer(text)


# =====================================================================
#  Admin: oylik hisobot
# =====================================================================
async def _send_report(chat_message: Message, year: int, month: int) -> None:
    data, fname = report.build_month(year, month, today=now().date())
    prev_y, prev_m = (year, month - 1) if month > 1 else (year - 1, 12)
    nav = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"⬅️ {report.MONTHS[prev_m]} {prev_y}", callback_data=f"rep:{prev_y}-{prev_m:02d}")
    ]])
    await chat_message.answer_document(
        BufferedInputFile(data, filename=fname),
        caption=f"📄 {report.MONTHS[month]} {year} — yo'qlama hisoboti",
        reply_markup=nav,
    )


@router.message(F.text == kb.BTN_REPORT)
async def report_btn(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    t = now()
    await message.answer(
        f"📊 <b>{report.MONTHS[t.month]} {t.year}</b> — yo'qlama hisoboti\n\n"
        "• <b>Hisobotni ochish</b> — doim eng so'nggi ma'lumot, o'zi yangilanib turadi\n"
        "• <b>Excel fayl</b> — hozirgi holatdagi fayl",
        reply_markup=kb.report_kb(t.year, t.month),
    )


@router.callback_query(F.data.startswith("rep:"))
async def report_cb(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id):
        await cb.answer("Faqat admin uchun", show_alert=True)
        return
    y, m = cb.data.split(":")[1].split("-")
    await cb.answer("Tayyorlanmoqda...")
    await _send_report(cb.message, int(y), int(m))


# =====================================================================
#  Admin: yangi xodimni tasdiqlash
# =====================================================================
async def _append_note(cb: CallbackQuery, note: str) -> None:
    """Admin xabariga natijani yozib, tugmalarni olib tashlaydi."""
    msg = cb.message
    new = (msg.html_text or "") + f"\n\n{note}"
    try:
        if msg.photo:
            await msg.edit_caption(caption=new[:1024], reply_markup=None)
        else:
            await msg.edit_text(new[:4096], reply_markup=None)
    except Exception as e:
        log.debug("edit failed: %s", e)


@router.callback_query(F.data.startswith("appr:"))
async def approve(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id):
        await cb.answer("Faqat admin uchun", show_alert=True)
        return
    staff = db.get_staff(int(cb.data.split(":")[1]))
    if not staff:
        await cb.answer("Xodim topilmadi", show_alert=True)
        return
    db.set_status(staff["id"], "active")
    await _append_note(cb, f"✅ Tasdiqlandi ({html.escape(cb.from_user.full_name)})")
    await cb.answer("Tasdiqlandi")
    await notify.to_user(
        staff["tg_id"],
        "🎉 Siz tasdiqlandingiz! Endi har kuni kelganda va ketganda «📍 Yo'qlama» tugmasini bosing.",
        reply_markup=kb.open_app(),
    )


@router.callback_query(F.data.startswith("rej:"))
async def reject(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id):
        await cb.answer("Faqat admin uchun", show_alert=True)
        return
    staff = db.get_staff(int(cb.data.split(":")[1]))
    if not staff:
        await cb.answer("Xodim topilmadi", show_alert=True)
        return
    db.delete_faces(staff["id"])
    db.set_status(staff["id"], "pending")
    await _append_note(cb, f"❌ Rad etildi ({html.escape(cb.from_user.full_name)})")
    await cb.answer("Rad etildi")
    await notify.to_user(
        staff["tg_id"],
        "❌ Yuz rasmingiz qabul qilinmadi. Yorug' joyda, kameraga to'g'ri qarab qaytadan o'tkazing.",
        reply_markup=kb.open_app("📸 Yuzni qayta o'tkazish"),
    )


# =====================================================================
#  Admin: xodimlar
# =====================================================================
def _staff_card(s) -> str:
    faces = len(db.get_faces(s["id"]))
    return (
        f"👤 <b>{html.escape(s['full_name'])}</b>\n"
        f"📱 {html.escape(s['phone'] or '-')}\n"
        f"🆔 <code>{s['tg_id']}</code>\n"
        f"🙂 Yuz: {'olingan' if faces else 'olinmagan'}\n"
        f"Holat: {STATUS_TEXT.get(s['status'], s['status'])}"
    )


@router.message(F.text == kb.BTN_STAFF)
async def staff_list(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    rows = db.list_staff()
    await message.answer(f"👥 Xodimlar: {len(rows)} ta\n🟢 faol · 🟡 kutmoqda · 🔴 bloklangan",
                         reply_markup=kb.staff_list_kb(rows))


@router.callback_query(F.data == "stlist")
async def staff_list_cb(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id):
        return
    rows = db.list_staff()
    await cb.message.edit_text(f"👥 Xodimlar: {len(rows)} ta\n🟢 faol · 🟡 kutmoqda · 🔴 bloklangan",
                               reply_markup=kb.staff_list_kb(rows))
    await cb.answer()


@router.callback_query(F.data.startswith("st:"))
async def staff_card(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id):
        return
    s = db.get_staff(int(cb.data.split(":")[1]))
    if not s:
        await cb.answer("Topilmadi", show_alert=True)
        return
    await cb.message.edit_text(_staff_card(s), reply_markup=kb.staff_card_kb(s["id"], s["status"], can_edit(cb.from_user.id)))
    await cb.answer()


@router.callback_query(F.data.startswith("name:"))
async def ask_name(cb: CallbackQuery, state: FSMContext) -> None:
    if not is_admin(cb.from_user.id):
        return
    await state.set_state(StaffEdit.name)
    await state.update_data(staff_id=int(cb.data.split(":")[1]))
    await cb.message.answer("Yangi ism-familiyani yozing:")
    await cb.answer()


@router.message(StaffEdit.name, F.text)
async def set_name(message: Message, state: FSMContext) -> None:
    name = " ".join(message.text.split())
    if not (3 <= len(name) <= 60):
        await message.answer("3–60 harf oralig'ida yozing:")
        return
    data = await state.get_data()
    await state.clear()
    db.set_name(data["staff_id"], name)
    s = db.get_staff(data["staff_id"])
    await message.answer("✅ Saqlandi.\n\n" + _staff_card(s), reply_markup=kb.staff_card_kb(s["id"], s["status"], can_edit(message.from_user.id)))


@router.callback_query(F.data.startswith("reface:"))
async def reface(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id):
        return
    s = db.get_staff(int(cb.data.split(":")[1]))
    if not s:
        return
    db.delete_faces(s["id"])
    db.set_status(s["id"], "pending")
    await notify.to_user(s["tg_id"], "🔄 Admin yuzingizni qayta olishni so'radi. Tugmani bosing 👇",
                         reply_markup=kb.open_app("📸 Yuzni qayta o'tkazish"))
    s = db.get_staff(s["id"])
    await cb.message.edit_text(_staff_card(s) + "\n\n🔄 Xodimga xabar yuborildi.",
                               reply_markup=kb.staff_card_kb(s["id"], s["status"], can_edit(cb.from_user.id)))
    await cb.answer()


@router.callback_query(F.data.startswith(("blk:", "unblk:")))
async def block_toggle(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id):
        return
    action, sid = cb.data.split(":")
    s = db.get_staff(int(sid))
    if not s:
        return
    if action == "blk":
        db.set_status(s["id"], "blocked")
    else:
        db.set_status(s["id"], "active" if db.get_faces(s["id"]) else "pending")
    s = db.get_staff(s["id"])
    await cb.message.edit_text(_staff_card(s), reply_markup=kb.staff_card_kb(s["id"], s["status"], can_edit(cb.from_user.id)))
    await cb.answer("Saqlandi")


@router.callback_query(F.data.startswith("del:"))
async def delete_ask(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id):
        return
    sid = int(cb.data.split(":")[1])
    await cb.message.edit_text("⚠️ Xodim va uning barcha yo'qlama tarixi o'chiriladi. Ishonchingiz komilmi?",
                               reply_markup=kb.confirm_delete_kb(sid))
    await cb.answer()


@router.callback_query(F.data.startswith("delok:"))
async def delete_ok(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id):
        return
    db.delete_staff(int(cb.data.split(":")[1]))
    rows = db.list_staff()
    await cb.message.edit_text(f"🗑 O'chirildi.\n\n👥 Xodimlar: {len(rows)} ta", reply_markup=kb.staff_list_kb(rows))
    await cb.answer()


# =====================================================================
#  Admin: yo'qlamani tahrirlash (bosh admin va u ruxsat bergan adminlar)
# =====================================================================
class EditAtt(StatesGroup):
    date = State()
    time = State()
    add = State()


WD = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]
FIELD_UZ = {"in_time": "keldi", "out_time": "ketdi"}


def _fmt_day(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.strftime('%d.%m.%Y')} ({WD[d.weekday()]})"


def _parse_date(text: str) -> date | None:
    t = text.strip().replace("/", ".").replace("-", ".")
    parts = [p for p in t.split(".") if p]
    try:
        if len(parts) == 3 and len(parts[0]) == 4:      # 2026.12.05
            y, m, d = map(int, parts)
        elif len(parts) == 3:                            # 05.12.2026
            d, m, y = map(int, parts)
        elif len(parts) == 2:                            # 05.12
            d, m = map(int, parts)
            y = now().year
        else:
            return None
        return date(y, m, d)
    except ValueError:
        return None


def _parse_time(text: str) -> str | None:
    t = text.strip().replace(".", ":").replace(" ", "")
    if ":" not in t and t.isdigit() and len(t) in (3, 4):   # 845 yoki 0845
        t = t[:-2] + ":" + t[-2:]
    try:
        h, m = map(int, t.split(":"))
    except ValueError:
        return None
    if 0 <= h < 24 and 0 <= m < 60:
        return f"{h:02d}:{m:02d}:00"
    return None


def _kelajakda(day: str, hhmmss: str) -> bool:
    """Bugungi kun uchun hali kelmagan vaqtmi?"""
    t = now()
    return day == t.strftime("%Y-%m-%d") and hhmmss[:5] > t.strftime("%H:%M")


def _day_card(staff, day: str) -> tuple[str, bool]:
    rec = db.get_attendance(staff["id"], day)
    head = f"👤 <b>{html.escape(staff['full_name'])}</b>\n📅 {_fmt_day(day)}\n\n"
    if not rec:
        return head + "Bu kunda yo'qlama yo'q.", False
    t_in = rec["in_time"][:5] if rec["in_time"] else "—"
    t_out = rec["out_time"][:5] if rec["out_time"] else "—"
    text = head + f"🟢 Keldi: <b>{t_in}</b>\n🔴 Ketdi: <b>{t_out}</b>"
    if rec["in_branch"]:
        b = db.get_branch(rec["in_branch"])
        if b:
            text += f"\n🏢 {html.escape(b['name'])}"
    return text, True


async def _show_day(target: Message, staff, day: str, edit: bool) -> None:
    text, has = _day_card(staff, day)
    rec = db.get_attendance(staff["id"], day) if has else None
    markup = kb.edit_day_kb(staff["id"], day, has, has_out=bool(rec and rec["out_time"]))
    if edit:
        await target.edit_text(text, reply_markup=markup)
    else:
        await target.answer(text, reply_markup=markup)


@router.callback_query(F.data.startswith("ed:"))
async def edit_days(cb: CallbackQuery, state: FSMContext) -> None:
    if not can_edit(cb.from_user.id):
        return
    await state.clear()
    s = db.get_staff(int(cb.data.split(":")[1]))
    if not s:
        await cb.answer("Topilmadi", show_alert=True)
        return
    today = now().date()
    days = [(today - timedelta(days=i)).isoformat() for i in range(7)]
    recs = db.recent_records(s["id"], days)
    buttons = []
    for d in days:
        r = recs.get(d)
        label = _fmt_day(d)
        if r:
            label += f" — {(r['in_time'] or '—')[:5]} → {(r['out_time'] or '—')[:5]}"
        else:
            label += " — belgilanmagan"
        buttons.append((d, label))
    await cb.message.edit_text(
        f"🕘 <b>{html.escape(s['full_name'])}</b> — yo'qlamani tahrirlash\nKunni tanlang:",
        reply_markup=kb.edit_days_kb(s["id"], buttons),
    )
    await cb.answer()


@router.callback_query(F.data.startswith("eddate:"))
async def edit_ask_date(cb: CallbackQuery, state: FSMContext) -> None:
    if not can_edit(cb.from_user.id):
        return
    await state.set_state(EditAtt.date)
    await state.update_data(staff_id=int(cb.data.split(":")[1]))
    await cb.message.answer("Sanani yozing, masalan: <code>05.12</code> yoki <code>05.12.2026</code>")
    await cb.answer()


@router.message(EditAtt.date, F.text)
async def edit_got_date(message: Message, state: FSMContext) -> None:
    if not can_edit(message.from_user.id):
        await state.clear()
        return
    d = _parse_date(message.text)
    if not d:
        await message.answer("Sana noto'g'ri. Masalan: <code>05.12</code>")
        return
    if d > now().date():
        await message.answer("Kelajakdagi sanani tahrirlab bo'lmaydi. Boshqa sana yozing:")
        return
    data = await state.get_data()
    await state.clear()
    s = db.get_staff(data["staff_id"])
    await _show_day(message, s, d.isoformat(), edit=False)


@router.callback_query(F.data.startswith("edd:"))
async def edit_day(cb: CallbackQuery, state: FSMContext) -> None:
    if not can_edit(cb.from_user.id):
        return
    await state.clear()
    _, sid, day = cb.data.split(":")
    s = db.get_staff(int(sid))
    if not s:
        await cb.answer("Topilmadi", show_alert=True)
        return
    await _show_day(cb.message, s, day, edit=True)
    await cb.answer()


@router.callback_query(F.data.startswith(("edin:", "edout:")))
async def edit_ask_time(cb: CallbackQuery, state: FSMContext) -> None:
    if not can_edit(cb.from_user.id):
        return
    kind, sid, day = cb.data.split(":")
    field = "in_time" if kind == "edin" else "out_time"
    await state.set_state(EditAtt.time)
    await state.update_data(staff_id=int(sid), day=day, field=field)
    await cb.message.answer(f"Yangi <b>{FIELD_UZ[field]}</b> vaqtini yozing, masalan <code>08:45</code>:")
    await cb.answer()


@router.message(EditAtt.time, F.text)
async def edit_got_time(message: Message, state: FSMContext) -> None:
    if not can_edit(message.from_user.id):
        await state.clear()
        return
    t = _parse_time(message.text)
    if not t:
        await message.answer("Vaqt noto'g'ri. Masalan: <code>08:45</code>")
        return
    data = await state.get_data()
    s = db.get_staff(data["staff_id"])
    day, field = data["day"], data["field"]
    if _kelajakda(day, t):
        await message.answer(f"Bu vaqt hali kelmagan (hozir {now().strftime('%H:%M')}). "
                             "Ketdi vaqtini xodim ketgandan keyin kiriting yoki boshqa vaqt yozing:")
        return
    rec = db.get_attendance(s["id"], day)
    if field == "out_time":
        if not rec or not rec["in_time"]:
            await message.answer("Avval keldi vaqtini kiriting.")
            return
        if t <= rec["in_time"]:
            await message.answer(f"Ketdi vaqti keldi vaqtidan ({rec['in_time'][:5]}) keyin bo'lishi kerak. Qayta yozing:")
            return
    elif rec and rec["out_time"] and t >= rec["out_time"]:
        await message.answer(f"Keldi vaqti ketdi vaqtidan ({rec['out_time'][:5]}) oldin bo'lishi kerak. Qayta yozing:")
        return
    await state.clear()
    db.admin_set_time(s["id"], day, field, t)
    await message.answer("✅ Saqlandi.")
    await _show_day(message, s, day, edit=False)


@router.callback_query(F.data.startswith("edadd:"))
async def edit_ask_add(cb: CallbackQuery, state: FSMContext) -> None:
    if not can_edit(cb.from_user.id):
        return
    _, sid, day = cb.data.split(":")
    await state.set_state(EditAtt.add)
    await state.update_data(staff_id=int(sid), day=day)
    await cb.message.answer(
        "Keldi va ketdi vaqtini bo'sh joy bilan yozing, masalan <code>08:30 18:00</code>.\n"
        "Ketgan vaqti noma'lum bo'lsa, faqat keldi vaqtini yozing: <code>08:30</code>"
    )
    await cb.answer()


@router.message(EditAtt.add, F.text)
async def edit_got_add(message: Message, state: FSMContext) -> None:
    if not can_edit(message.from_user.id):
        await state.clear()
        return
    parts = message.text.replace("-", " ").replace("–", " ").split()
    times = [_parse_time(p) for p in parts]
    if not (1 <= len(times) <= 2) or not all(times):
        await message.answer("Format noto'g'ri. Masalan: <code>08:30 18:00</code>")
        return
    t_in, t_out = times[0], (times[1] if len(times) == 2 else None)
    data0 = await state.get_data()
    if any(_kelajakda(data0["day"], x) for x in (t_in, t_out) if x):
        await message.answer(f"Bu vaqt hali kelmagan (hozir {now().strftime('%H:%M')}). Qayta yozing:")
        return
    if t_out and t_out <= t_in:
        await message.answer("Ketdi vaqti keldi vaqtidan keyin bo'lishi kerak. Qayta yozing:")
        return
    data = await state.get_data()
    s = db.get_staff(data["staff_id"])
    day = data["day"]
    if db.get_attendance(s["id"], day):
        await state.clear()
        await message.answer("Bu kunda yozuv allaqachon bor.")
        await _show_day(message, s, day, edit=False)
        return
    await state.clear()
    db.admin_add_day(s["id"], day, t_in, t_out)
    await message.answer("✅ Qo'shildi.")
    await _show_day(message, s, day, edit=False)


@router.callback_query(F.data.startswith("edoutx:"))
async def edit_clear_out(cb: CallbackQuery) -> None:
    if not can_edit(cb.from_user.id):
        return
    _, sid, day = cb.data.split(":")
    s = db.get_staff(int(sid))
    if not s:
        await cb.answer("Topilmadi", show_alert=True)
        return
    db.admin_clear_out(s["id"], day)
    await cb.answer("Ketdi vaqti o'chirildi — xodim «ishda»")
    await _show_day(cb.message, s, day, edit=True)


@router.callback_query(F.data.startswith("eddel:"))
async def edit_del_ask(cb: CallbackQuery) -> None:
    if not can_edit(cb.from_user.id):
        return
    _, sid, day = cb.data.split(":")
    await cb.message.edit_text(f"⚠️ {_fmt_day(day)} kungi yo'qlama o'chirilsinmi?",
                               reply_markup=kb.edit_del_confirm_kb(int(sid), day))
    await cb.answer()


@router.callback_query(F.data.startswith("eddelok:"))
async def edit_del_ok(cb: CallbackQuery) -> None:
    if not can_edit(cb.from_user.id):
        return
    _, sid, day = cb.data.split(":")
    s = db.get_staff(int(sid))
    rec = db.get_attendance(int(sid), day)
    if s and rec:
        db.admin_delete_day(s["id"], day)
    await cb.answer("O'chirildi")
    if s:
        await _show_day(cb.message, s, day, edit=True)


# =====================================================================
#  Bosh admin: adminlarni boshqarish
# =====================================================================
class AdminAdd(StatesGroup):
    tg_id = State()


def _admins_view() -> tuple[str, object]:
    items = []
    for tg_id in roles.admin_ids():
        if tg_id == config.OWNER_ID:
            continue
        row = db.get_admin(tg_id)
        staff = db.get_staff_by_tg(tg_id)
        name = (staff["full_name"] if staff else None) or (row["name"] if row else None) or f"ID {tg_id}"
        items.append({
            "tg_id": tg_id,
            "name": name,
            "can_edit": bool(row and row["can_edit"]),
            "removable": tg_id not in config.ADMIN_IDS,  # Railway'dagi ADMIN_IDS ni bot o'chira olmaydi
        })
    text = (
        "👑 <b>Adminlar</b>\n\n"
        "Siz — bosh admin. Pastda boshqa adminlar:\n"
        "🕘 <b>Vaqt</b> — yo'qlama vaqtini tahrirlash huquqi (bosib yoqing/o'chiring)\n"
        "🗑 — adminlikdan olish\n"
    )
    if not items:
        text += "\nHozircha boshqa admin yo'q."
    if any(not i["removable"] for i in items):
        text += "\n<i>🗑 belgisi yo'q adminlar Railway'dagi ADMIN_IDS orqali qo'shilgan.</i>"
    return text, kb.admins_kb(items)


@router.message(F.text == kb.BTN_ADMINS)
async def admins_menu(message: Message, state: FSMContext) -> None:
    if not is_owner(message.from_user.id):
        return
    await state.clear()
    text, markup = _admins_view()
    await message.answer(text, reply_markup=markup)


@router.callback_query(F.data == "admlist")
async def admins_list_cb(cb: CallbackQuery) -> None:
    if not is_owner(cb.from_user.id):
        return
    text, markup = _admins_view()
    await cb.message.edit_text(text, reply_markup=markup)
    await cb.answer()


@router.callback_query(F.data.startswith("admperm:"))
async def admin_toggle_perm(cb: CallbackQuery) -> None:
    if not is_owner(cb.from_user.id):
        return
    tg_id = int(cb.data.split(":")[1])
    if not is_admin(tg_id) or tg_id == config.OWNER_ID:
        await cb.answer("Admin topilmadi", show_alert=True)
        return
    new = not db.admin_can_edit(tg_id)
    staff = db.get_staff_by_tg(tg_id)
    row = db.get_admin(tg_id)
    name = (staff["full_name"] if staff else None) or (row["name"] if row else None) or f"ID {tg_id}"
    db.set_admin_can_edit(tg_id, name, new, is_admin_row=db.is_db_admin(tg_id))
    text, markup = _admins_view()
    await cb.message.edit_text(text, reply_markup=markup)
    await cb.answer("Vaqtni tahrirlash ruxsati berildi" if new else "Ruxsat olib tashlandi")


@router.callback_query(F.data == "admadd")
async def admin_pick_staff(cb: CallbackQuery) -> None:
    if not is_owner(cb.from_user.id):
        return
    candidates = [s for s in db.list_staff("active") if not is_admin(s["tg_id"])]
    if not candidates:
        await cb.answer("Admin qilsa bo'ladigan faol xodim yo'q", show_alert=True)
        return
    await cb.message.edit_text("Kimni admin qilamiz?", reply_markup=kb.pick_staff_kb(candidates))
    await cb.answer()


async def _grant_admin(tg_id: int, name: str) -> None:
    db.add_admin(tg_id, name)
    await notify.to_user(tg_id, "👑 Sizga admin huquqi berildi. Pastdagi menyudan foydalaning.",
                         reply_markup=menu_for(tg_id))


@router.callback_query(F.data.startswith("adm+:"))
async def admin_add_staff(cb: CallbackQuery) -> None:
    if not is_owner(cb.from_user.id):
        return
    tg_id = int(cb.data.split(":")[1])
    staff = db.get_staff_by_tg(tg_id)
    await _grant_admin(tg_id, staff["full_name"] if staff else f"ID {tg_id}")
    text, markup = _admins_view()
    await cb.message.edit_text(text, reply_markup=markup)
    await cb.answer("Admin qo'shildi")


@router.callback_query(F.data == "admid")
async def admin_ask_id(cb: CallbackQuery, state: FSMContext) -> None:
    if not is_owner(cb.from_user.id):
        return
    await state.set_state(AdminAdd.tg_id)
    await cb.message.answer(
        "Yangi adminning Telegram ID raqamini yozing (u @userinfobot dan bilib oladi).\n"
        "U avval botga /start bosgan bo'lishi kerak."
    )
    await cb.answer()


@router.message(AdminAdd.tg_id, F.text)
async def admin_got_id(message: Message, state: FSMContext) -> None:
    if not is_owner(message.from_user.id):
        await state.clear()
        return
    txt = message.text.strip()
    if not txt.isdigit():
        await message.answer("Faqat raqam yozing, masalan <code>123456789</code>")
        return
    await state.clear()
    tg_id = int(txt)
    if is_admin(tg_id):
        await message.answer("Bu odam allaqachon admin.")
    else:
        staff = db.get_staff_by_tg(tg_id)
        await _grant_admin(tg_id, staff["full_name"] if staff else f"ID {tg_id}")
        await message.answer("✅ Admin qo'shildi.")
    text, markup = _admins_view()
    await message.answer(text, reply_markup=markup)


@router.callback_query(F.data.startswith("adm-:"))
async def admin_remove(cb: CallbackQuery) -> None:
    if not is_owner(cb.from_user.id):
        return
    tg_id = int(cb.data.split(":")[1])
    if tg_id in config.ADMIN_IDS or tg_id == config.OWNER_ID:
        await cb.answer("Bu admin Railway'dagi ADMIN_IDS orqali qo'shilgan", show_alert=True)
        return
    db.remove_admin(tg_id)
    await notify.to_user(tg_id, "Admin huquqingiz olib tashlandi.", reply_markup=menu_for(tg_id))
    text, markup = _admins_view()
    await cb.message.edit_text(text, reply_markup=markup)
    await cb.answer("Adminlikdan olindi")


# =====================================================================
#  Bosh admin: Mini App mavzusi (Qish / Yoz / Oddiy)
# =====================================================================
@router.message(F.text == kb.BTN_THEME)
async def theme_menu(message: Message) -> None:
    if not is_owner(message.from_user.id):
        return
    cur = db.get_setting("mavzu", "oddiy")
    await message.answer(
        f"🎨 <b>Mini App mavzusi</b>\nHozir: {kb.MAVZULAR.get(cur, cur)}\n\n"
        "Tanlang — xodimlar Mini App'ni keyingi ochishida yangi ko'rinishni ko'radi.",
        reply_markup=kb.theme_kb(cur),
    )


@router.callback_query(F.data.startswith("mavzu:"))
async def theme_set(cb: CallbackQuery) -> None:
    if not is_owner(cb.from_user.id):
        await cb.answer("Faqat bosh admin uchun", show_alert=True)
        return
    key = cb.data.split(":", 1)[1]
    if key not in kb.MAVZULAR:
        await cb.answer()
        return
    db.set_setting("mavzu", key)
    await cb.message.edit_text(
        f"🎨 <b>Mini App mavzusi</b>\nHozir: {kb.MAVZULAR[key]}\n\n"
        "Tanlang — xodimlar Mini App'ni keyingi ochishida yangi ko'rinishni ko'radi.",
        reply_markup=kb.theme_kb(key),
    )
    await cb.answer("Saqlandi: " + kb.MAVZULAR[key])


# =====================================================================
#  Admin: filiallar
# =====================================================================
def _branches_text() -> str:
    rows = db.list_branches()
    if not rows:
        return ("🏢 Hali filial qo'shilmagan.\n\n"
                "Yo'qlama ishlashi uchun kamida bitta filial va uning joylashuvi kerak.")
    lines = [f"• <b>{html.escape(b['name'])}</b> — "
             f"<a href='https://maps.google.com/?q={b['lat']},{b['lon']}'>xaritada</a>" for b in rows]
    return f"🏢 Filiallar (radius {config.RADIUS_M} m):\n\n" + "\n".join(lines) + "\n\n🗑 — o'chirish"


@router.message(F.text == kb.BTN_BRANCHES)
async def branches(message: Message) -> None:
    if not is_admin(message.from_user.id):
        return
    await message.answer(_branches_text(), reply_markup=kb.branches_kb(db.list_branches()),
                         disable_web_page_preview=True)


@router.callback_query(F.data == "bradd")
async def branch_add(cb: CallbackQuery, state: FSMContext) -> None:
    if not is_admin(cb.from_user.id):
        return
    await state.set_state(BranchAdd.name)
    await cb.message.answer("Filial nomini yozing (masalan: <i>Shixlar filiali</i>):")
    await cb.answer()


@router.message(F.text == "❌ Bekor qilish")
async def cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Bekor qilindi.", reply_markup=menu_for(message.from_user.id))


@router.message(BranchAdd.name, F.text)
async def branch_name(message: Message, state: FSMContext) -> None:
    await state.update_data(name=message.text.strip()[:60])
    await state.set_state(BranchAdd.location)
    await message.answer(
        "Endi filial joylashuvini yuboring:\n"
        "• filial ichida bo'lsangiz — pastdagi tugmani bosing;\n"
        "• boshqa joyda bo'lsangiz — 📎 → <b>Joylashuv</b> → xaritadan filialni belgilab yuboring.",
        reply_markup=kb.location_request(),
    )


@router.message(BranchAdd.location, F.location | F.venue)
async def branch_location(message: Message, state: FSMContext) -> None:
    loc = message.venue.location if message.venue else message.location
    data = await state.get_data()
    await state.clear()
    db.add_branch(data["name"], loc.latitude, loc.longitude)
    await message.answer(f"✅ «{html.escape(data['name'])}» filiali qo'shildi.", reply_markup=menu_for(message.from_user.id))
    await message.answer(_branches_text(), reply_markup=kb.branches_kb(db.list_branches()),
                         disable_web_page_preview=True)


@router.message(BranchAdd.location)
async def branch_location_wrong(message: Message) -> None:
    await message.answer("Iltimos, joylashuvni yuboring (tugma yoki 📎 → Joylashuv).")


@router.callback_query(F.data.startswith("brdel:"))
async def branch_delete(cb: CallbackQuery) -> None:
    if not is_admin(cb.from_user.id):
        return
    db.delete_branch(int(cb.data.split(":")[1]))
    await cb.message.edit_text(_branches_text(), reply_markup=kb.branches_kb(db.list_branches()),
                               disable_web_page_preview=True)
    await cb.answer("O'chirildi")


@router.callback_query(F.data == "noop")
async def noop(cb: CallbackQuery) -> None:
    await cb.answer()
