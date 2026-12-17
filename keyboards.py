from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

COURSES: list[tuple[str, str]] = [
    ("english", "🇬🇧 Ingliz tili"),
    ("math", "➕ Matematika"),
    ("korean", "🇰🇷 Koreys tili"),
    ("russian", "🇷🇺 Rus tili"),
]

ACADEMY_LAT = 41.154345
ACADEMY_LON = 69.355135


def main_menu(is_admin: bool = False) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="📚 Kurslar va narxlar"), KeyboardButton(text="🎯 Bepul maslahat / Sinov darsi")],
        [KeyboardButton(text="📝 Ro'yxatdan o'tish"), KeyboardButton(text="📍 Lokatsiya va aloqa")],
    ]
    if is_admin:
        rows.append([KeyboardButton(text="🛠 Admin panel")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def cancel_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Bekor qilish")]],
        resize_keyboard=True,
    )


def phone_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)],
            [KeyboardButton(text="❌ Bekor qilish")],
        ],
        resize_keyboard=True,
    )


def courses_inline_kb(selected_keys: set[str]) -> InlineKeyboardMarkup:
    buttons: list[list[InlineKeyboardButton]] = []
    for key, label in COURSES:
        mark = "✅ " if key in selected_keys else ""
        buttons.append(
            [InlineKeyboardButton(text=f"{mark}{label}", callback_data=f"course_toggle:{key}")]
        )
    buttons.append(
        [
            InlineKeyboardButton(text="✔️ Tasdiqlash", callback_data="course_done"),
            InlineKeyboardButton(text="🗑 Tozalash", callback_data="course_clear"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def admin_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📥 So'nggi arizalar", callback_data="adm:apps")],
            [InlineKeyboardButton(text="📊 Statistika", callback_data="adm:stats")],
            [InlineKeyboardButton(text="📢 Xabar yuborish (Broadcast)", callback_data="adm:broadcast")],
        ]
    )


def application_action_kb(app_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"app:approve:{app_id}"),
                InlineKeyboardButton(text="❌ Rad etish", callback_data=f"app:reject:{app_id}"),
            ]
        ]
    )