"""Telegram bot: ro'yxatdan o'tish, admin boshqaruvi, hisobotlar."""
import html
import logging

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

from . import config, db, keyboards as kb, notify, report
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


def is_admin(user_id: int) -> bool:
    return user_id in config.ADMIN_IDS


def menu_for(user_id: int):
    return kb.admin_menu() if is_admin(user_id) else kb.staff_menu()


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
            reply_markup=kb.admin_menu(),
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
    await _send_report(message, t.year, t.month)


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
    await cb.message.edit_text(_staff_card(s), reply_markup=kb.staff_card_kb(s["id"], s["status"]))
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
    await message.answer("✅ Saqlandi.\n\n" + _staff_card(s), reply_markup=kb.staff_card_kb(s["id"], s["status"]))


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
                               reply_markup=kb.staff_card_kb(s["id"], s["status"]))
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
    await cb.message.edit_text(_staff_card(s), reply_markup=kb.staff_card_kb(s["id"], s["status"]))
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
    await message.answer(f"✅ «{html.escape(data['name'])}» filiali qo'shildi.", reply_markup=kb.admin_menu())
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
