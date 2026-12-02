from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from . import config

BTN_TODAY = "📊 Bugungi holat"
BTN_REPORT = "📄 Oylik hisobot"
BTN_STAFF = "👥 Xodimlar"
BTN_BRANCHES = "🏢 Filiallar"
BTN_ATTEND = "📍 Yo'qlama"


def admin_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_TODAY), KeyboardButton(text=BTN_REPORT)],
            [KeyboardButton(text=BTN_STAFF), KeyboardButton(text=BTN_BRANCHES)],
            [KeyboardButton(text=BTN_ATTEND)],
        ],
        resize_keyboard=True,
    )


def staff_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=BTN_ATTEND)]], resize_keyboard=True)


def contact_request() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Telefon raqamni yuborish", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def open_app(text: str = "📸 Yo'qlamani ochish") -> InlineKeyboardMarkup:
    # Inline tugma orqali ochilganda Telegram initData beradi (reply tugmada bermaydi)
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=text, web_app=WebAppInfo(url=config.WEBAPP_URL + "/"))]]
    )


def approve_kb(staff_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"appr:{staff_id}"),
            InlineKeyboardButton(text="❌ Rad etish", callback_data=f"rej:{staff_id}"),
        ]]
    )


def staff_list_kb(staff_rows) -> InlineKeyboardMarkup:
    icons = {"active": "🟢", "pending": "🟡", "blocked": "🔴"}
    rows = [
        [InlineKeyboardButton(text=f"{icons.get(s['status'], '⚪')} {s['full_name']}", callback_data=f"st:{s['id']}")]
        for s in staff_rows
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows or [[InlineKeyboardButton(text="—", callback_data="noop")]])


def staff_card_kb(staff_id: int, status: str) -> InlineKeyboardMarkup:
    block = (
        InlineKeyboardButton(text="🔓 Faollashtirish", callback_data=f"unblk:{staff_id}")
        if status == "blocked"
        else InlineKeyboardButton(text="🚫 Bloklash", callback_data=f"blk:{staff_id}")
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🕘 Yo'qlamani tahrirlash", callback_data=f"ed:{staff_id}")],
            [InlineKeyboardButton(text="✏️ Ismni o'zgartirish", callback_data=f"name:{staff_id}")],
            [InlineKeyboardButton(text="🔄 Yuzni qayta olish", callback_data=f"reface:{staff_id}")],
            [block, InlineKeyboardButton(text="🗑 O'chirish", callback_data=f"del:{staff_id}")],
            [InlineKeyboardButton(text="⬅️ Ro'yxatga qaytish", callback_data="stlist")],
        ]
    )


def confirm_delete_kb(staff_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="Ha, o'chirilsin", callback_data=f"delok:{staff_id}"),
            InlineKeyboardButton(text="Yo'q", callback_data=f"st:{staff_id}"),
        ]]
    )


def branches_kb(branches) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"🗑 {b['name']}", callback_data=f"brdel:{b['id']}")] for b in branches
    ]
    rows.append([InlineKeyboardButton(text="➕ Filial qo'shish", callback_data="bradd")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def location_request() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📍 Hozirgi joylashuvimni yuborish", request_location=True)],
            [KeyboardButton(text="❌ Bekor qilish")],
        ],
        resize_keyboard=True,
    )


def edit_days_kb(staff_id: int, days: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    """days: [(YYYY-MM-DD, tugma matni), ...]"""
    rows = [[InlineKeyboardButton(text=label, callback_data=f"edd:{staff_id}:{day}")] for day, label in days]
    rows.append([InlineKeyboardButton(text="📅 Boshqa sana", callback_data=f"eddate:{staff_id}")])
    rows.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"st:{staff_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def edit_day_kb(staff_id: int, day: str, has_record: bool) -> InlineKeyboardMarkup:
    if has_record:
        rows = [
            [InlineKeyboardButton(text="🟢 Keldi vaqtini o'zgartirish", callback_data=f"edin:{staff_id}:{day}")],
            [InlineKeyboardButton(text="🔴 Ketdi vaqtini o'zgartirish", callback_data=f"edout:{staff_id}:{day}")],
            [InlineKeyboardButton(text="🗑 Kunni o'chirish", callback_data=f"eddel:{staff_id}:{day}")],
        ]
    else:
        rows = [[InlineKeyboardButton(text="➕ Kun qo'shish", callback_data=f"edadd:{staff_id}:{day}")]]
    rows.append([InlineKeyboardButton(text="⬅️ Kunlar ro'yxati", callback_data=f"ed:{staff_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def edit_del_confirm_kb(staff_id: int, day: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Ha, o'chirilsin", callback_data=f"eddelok:{staff_id}:{day}"),
        InlineKeyboardButton(text="Yo'q", callback_data=f"edd:{staff_id}:{day}"),
    ]])
