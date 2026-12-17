import asyncio
import logging
import os
import re

from aiogram import Bot, Dispatcher, F
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, FSInputFile, Message
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

from config import Config, load_config
from database import Database
from keyboards import (
    ACADEMY_LAT,
    ACADEMY_LON,
    COURSES,
    admin_menu_kb,
    application_action_kb,
    cancel_kb,
    courses_inline_kb,
    main_menu,
    phone_kb,
)



logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "data", "bot.db")

COURSE_MAP = dict(COURSES)

ABOUT_AND_COURSES_TEXT = (
    "🎓 <b>POWER ACADEMY — KURSLAR VA NARXLAR</b>\n"
    "<i>Bugungi bilim — ertangi yutuq!</i>\n\n"
    "<b>Bizda mavjud dars kurslari:</b>\n"
    "🇬🇧 <b>Ingliz tili:</b> General English, IELTS, CEFR darajalari\n"
    "➕ <b>Matematika:</b> Maktab o‘quvchilari uchun sifatli matematika kursi\n"
    "🇰🇷 <b>Koreys tili:</b> Boshlang‘ichdan yuqori darajagacha\n"
    "🇷🇺 <b>Rus tili:</b> Boshlang‘ichdan yuqori darajagacha\n\n"
    "📚 <b>Darsliklar va materiallar:</b> Zamonaviy darsliklar, mashq daftarlari "
    "va qo‘shimcha materiallar bilan ta’minlanadi.\n\n"
    "💰 <b>Kurs narxlari:</b>\n"
    "• <b>1 ta kurs:</b> 350 000 so‘m / oy\n"
    "• <b>2 ta kurs:</b> 600 000 so‘m / oy (chegirma bilan!)\n\n"
    "📞 <b>Aloqa uchun:</b>\n"
    "+998 90 980 1813\n"
    "+998 91 015 7711\n\n"
    "📍 <b>Manzil:</b> Toshkent viloyati, O‘rta Chirchiq tumani, Boyqo‘rg‘on mahalla.\n"
    "📲 <b>Instagram:</b> @poweracademyuz"
)


class RegistrationStates(StatesGroup):
    waiting_name = State()
    waiting_phone = State()
    waiting_age_grade = State()
    waiting_time = State()
    waiting_courses = State()


class ConsultationStates(StatesGroup):
    waiting_name = State()
    waiting_phone = State()


class BroadcastStates(StatesGroup):
    waiting_text = State()


def is_admin(user_id: int | None, admin_ids: list[int]) -> bool:
    return bool(user_id and user_id in admin_ids)


def format_price(price_uzs: int, count: int) -> str:
    formatted = f"{price_uzs:,}".replace(",", " ")
    if count == 2:
        return f"{formatted} so‘m (2 ta kurs chegirmasi)"
    return f"{formatted} so‘m"


def normalize_phone(raw: str) -> str | None:
    cleaned = raw.strip()
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) < 9:
        return None
    return f"+{digits}" if not cleaned.startswith("+") else cleaned


def resolve_db_path(raw_db_path: str | None) -> str:
    candidate = (raw_db_path or "").strip()
    if not candidate or candidate == "/app" or candidate.startswith("/app/"):
        target_path = DEFAULT_DB_PATH
    elif not os.path.isabs(candidate):
        target_path = os.path.join(BASE_DIR, candidate)
    else:
        target_path = candidate

    db_dir = os.path.dirname(target_path)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    return target_path


async def send_rich_info(message: Message, banner_path: str) -> None:
    if banner_path and os.path.isfile(banner_path):
        await message.answer_photo(
            photo=FSInputFile(banner_path),
            caption=ABOUT_AND_COURSES_TEXT,
            parse_mode="HTML",
        )
    else:
        await message.answer(ABOUT_AND_COURSES_TEXT, parse_mode="HTML")


async def _finalize_consultation(
    message: Message,
    state: FSMContext,
    bot: Bot,
    phone: str,
    admin_ids: list[int],
    db: Database,
) -> None:
    data = await state.get_data()
    name = data.get("consultation_name", "Ko‘rsatilmagan")
    await state.clear()

    user = message.from_user
    user_id = user.id if user else 0
    username = user.username if user else None

    saved = db.create_consultation(
        user_id=user_id,
        username=username,
        full_name=name,
        phone=phone,
    )

    admin_flag = is_admin(user.id if user else None, admin_ids)
    username_line = f"@{username}" if username else "yo‘q"

    admin_text = (
        f"🎯 <b>Yangi so‘rov: Bepul maslahat / Sinov darsi (#{saved['id']})</b>\n\n"
        f"👤 <b>Ism:</b> {name}\n"
        f"📞 <b>Telefon:</b> {phone}\n"
        f"🔗 <b>Telegram:</b> {username_line} (<code>{user_id}</code>)"
    )

    for adm_id in admin_ids:
        try:
            await bot.send_message(chat_id=adm_id, text=admin_text, parse_mode="HTML")
        except Exception as exc:
            logger.warning("Maslahat so'rovi adminga yuborilmadi (%s): %s", adm_id, exc)

    await message.answer(
        f"✅ So‘rovingiz qabul qilindi (#{saved['id']})! Tez orada mutaxassisimiz siz bilan bog‘lanadi.",
        reply_markup=main_menu(is_admin=admin_flag),
    )


async def build_dispatcher(db: Database, admin_ids: list[int], banner_image: str) -> Dispatcher:
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def cmd_start(message: Message, state: FSMContext) -> None:
        await state.clear()
        if message.from_user:
            db.upsert_user(
                user_id=message.from_user.id,
                username=message.from_user.username,
                full_name=message.from_user.full_name,
            )
        admin_flag = is_admin(message.from_user.id if message.from_user else None, admin_ids)
        await message.answer(
            "Assalomu alaykum! <b>POWER ACADEMY</b> rasmiy botiga xush kelibsiz.\n"
            "Bugungi bilim — ertangi yutuq!\n\n"
            "Kerakli bo‘limni pastdagi menyudan tanlang:",
            parse_mode="HTML",
            reply_markup=main_menu(is_admin=admin_flag),
        )

    @dp.message(F.text == "❌ Bekor qilish")
    async def cancel_action(message: Message, state: FSMContext) -> None:
        await state.clear()
        admin_flag = is_admin(message.from_user.id if message.from_user else None, admin_ids)
        await message.answer(
            "Jarayon bekor qilindi. Asosiy menyudasiz.",
            reply_markup=main_menu(is_admin=admin_flag),
        )

    @dp.message(F.text == "📚 Kurslar va narxlar")
    async def show_courses_and_prices(message: Message) -> None:
        await send_rich_info(message, banner_image)

    @dp.message(F.text == "🎯 Bepul maslahat / Sinov darsi")
    async def start_consultation(message: Message, state: FSMContext) -> None:
        await state.set_state(ConsultationStates.waiting_name)
        await message.answer(
            "🎯 <b>Bepul maslahat / Sinov darsi</b>\n"
            "Kurs tanlashda yordam beramiz!\n\n"
            "Ismingizni kiriting:",
            parse_mode="HTML",
            reply_markup=cancel_kb(),
        )

    @dp.message(ConsultationStates.waiting_name, F.text)
    async def consultation_process_name(message: Message, state: FSMContext) -> None:
        name = (message.text or "").strip()
        if len(name) < 2:
            await message.answer("Iltimos, ismingizni kiriting.")
            return
        await state.update_data(consultation_name=name)
        await state.set_state(ConsultationStates.waiting_phone)
        await message.answer(
            "📱 <b>Telefon raqam</b>\n"
            "Bog‘lanish uchun telefon raqamingizni kiriting (masalan: <code>+998901234567</code>) "
            "yoki pastdagi tugma orqali yuboring:",
            parse_mode="HTML",
            reply_markup=phone_kb(),
        )

    @dp.message(ConsultationStates.waiting_phone, F.contact)
    async def consultation_process_phone_contact(
        message: Message, state: FSMContext, bot: Bot
    ) -> None:
        phone = message.contact.phone_number if message.contact else ""
        normalized = normalize_phone(phone) or phone
        await _finalize_consultation(
            message=message,
            state=state,
            bot=bot,
            phone=normalized,
            admin_ids=admin_ids,
            db=db,
        )

    @dp.message(ConsultationStates.waiting_phone, F.text)
    async def consultation_process_phone_text(
        message: Message, state: FSMContext, bot: Bot
    ) -> None:
        normalized = normalize_phone(message.text or "")
        if not normalized:
            await message.answer(
                "Telefon raqam noto‘g‘ri ko‘rinmoqda. Masalan: <code>+998901234567</code>",
                parse_mode="HTML",
            )
            return
        await _finalize_consultation(
            message=message,
            state=state,
            bot=bot,
            phone=normalized,
            admin_ids=admin_ids,
            db=db,
        )

    @dp.message(F.text == "📍 Lokatsiya va aloqa")
    async def show_location_and_contact(message: Message) -> None:
        await message.answer(
            "📍 <b>POWER ACADEMY manzili:</b>\n"
            "Toshkent viloyati, O‘rta Chirchiq tumani, Boyqo‘rg‘on mahalla.\n\n"
            "📞 <b>Telefonlar:</b>\n"
            "+998 90 980 1813\n"
            "+998 91 015 7711\n"
            "📲 <b>Instagram:</b> @poweracademyuz",
            parse_mode="HTML",
        )
        await message.answer_location(latitude=ACADEMY_LAT, longitude=ACADEMY_LON)

    @dp.message(F.text == "📝 Ro'yxatdan o'tish")
    async def start_registration(message: Message, state: FSMContext) -> None:
        await state.set_state(RegistrationStates.waiting_name)
        await message.answer(
            "📝 <b>Ro‘yxatdan o‘tish (1/5)</b>\n"
            "O‘quvchining <b>Ism va Familiyasini</b> kiriting:",
            parse_mode="HTML",
            reply_markup=cancel_kb(),
        )

    @dp.message(RegistrationStates.waiting_name, F.text)
    async def process_name(message: Message, state: FSMContext) -> None:
        name = (message.text or "").strip()
        if len(name) < 3:
            await message.answer("Iltimos, ism va familiyani to‘liqroq kiriting.")
            return
        await state.update_data(student_name=name)
        await state.set_state(RegistrationStates.waiting_phone)
        await message.answer(
            "📱 <b>Telefon raqam (2/5)</b>\n"
            "Bog‘lanish uchun telefon raqamingizni kiriting (masalan: <code>+998901234567</code>) "
            "yoki pastdagi tugma orqali yuboring:",
            parse_mode="HTML",
            reply_markup=phone_kb(),
        )

    @dp.message(RegistrationStates.waiting_phone, F.contact)
    async def process_phone_contact(message: Message, state: FSMContext) -> None:
        phone = message.contact.phone_number if message.contact else ""
        normalized = normalize_phone(phone) or phone
        await state.update_data(phone=normalized)
        await state.set_state(RegistrationStates.waiting_age_grade)
        await message.answer(
            "🎓 <b>Yosh yoki sinf (3/5)</b>\n"
            "O‘quvchining yoshi yoki nechanchi sinfda o‘qishini yozing (masalan: <i>8-sinf / 14 yosh</i>):",
            parse_mode="HTML",
            reply_markup=cancel_kb(),
        )

    @dp.message(RegistrationStates.waiting_phone, F.text)
    async def process_phone_text(message: Message, state: FSMContext) -> None:
        normalized = normalize_phone(message.text or "")
        if not normalized:
            await message.answer(
                "Telefon raqam noto‘g‘ri ko‘rinmoqda. Masalan: <code>+998901234567</code>",
                parse_mode="HTML",
            )
            return
        await state.update_data(phone=normalized)
        await state.set_state(RegistrationStates.waiting_age_grade)
        await message.answer(
            "🎓 <b>Yosh yoki sinf (3/5)</b>\n"
            "O‘quvchining yoshi yoki nechanchi sinfda o‘qishini yozing (masalan: <i>8-sinf / 14 yosh</i>):",
            parse_mode="HTML",
            reply_markup=cancel_kb(),
        )

    @dp.message(RegistrationStates.waiting_age_grade, F.text)
    async def process_age_grade(message: Message, state: FSMContext) -> None:
        age_grade = (message.text or "").strip()
        await state.update_data(age_or_grade=age_grade)
        await state.set_state(RegistrationStates.waiting_time)
        await message.answer(
            "⏰ <b>Qulay dars vaqti (4/5)</b>\n"
            "Sizga qaysi vaqt qulay (masalan: <i>Tushdan keyin 14:00 da</i> yoki <i>Seshanba-Payshanba-Shanba</i>)?",
            parse_mode="HTML",
            reply_markup=cancel_kb(),
        )

    @dp.message(RegistrationStates.waiting_time, F.text)
    async def process_time(message: Message, state: FSMContext) -> None:
        pref_time = (message.text or "").strip()
        await state.update_data(preferred_time=pref_time, selected_courses=[])
        await state.set_state(RegistrationStates.waiting_courses)
        await message.answer(
            "📚 <b>Kurslarni tanlang (5/5)</b>\n"
            "Bir yoki bir nechta kursni bosing (1 ta kurs = 350 000 so‘m, 2 ta kurs = 600 000 so‘m):\n"
            "Keyin <b>✔️ Tasdiqlash</b> tugmasini bosing.",
            parse_mode="HTML",
            reply_markup=courses_inline_kb(set()),
        )

    @dp.callback_query(RegistrationStates.waiting_courses, F.data.startswith("course_toggle:"))
    async def toggle_course(callback: CallbackQuery, state: FSMContext) -> None:
        key = callback.data.split(":", 1)[1]  # type: ignore[union-attr]
        data = await state.get_data()
        selected = set(data.get("selected_courses", []))
        if key in selected:
            selected.remove(key)
        else:
            selected.add(key)
        await state.update_data(selected_courses=list(selected))
        if callback.message:
            await callback.message.edit_reply_markup(reply_markup=courses_inline_kb(selected))
        await callback.answer()

    @dp.callback_query(RegistrationStates.waiting_courses, F.data == "course_clear")
    async def clear_courses(callback: CallbackQuery, state: FSMContext) -> None:
        await state.update_data(selected_courses=[])
        if callback.message:
            await callback.message.edit_reply_markup(reply_markup=courses_inline_kb(set()))
        await callback.answer("Tanlov tozalandi")

    @dp.callback_query(RegistrationStates.waiting_courses, F.data == "course_done")
    async def finish_registration(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
        data = await state.get_data()
        selected_keys = list(data.get("selected_courses", []))
        if not selected_keys:
            await callback.answer("Kamida 1 ta kurs tanlang!", show_alert=True)
            return

        selected_names = [COURSE_MAP[k] for k in selected_keys if k in COURSE_MAP]
        user = callback.from_user
        app = db.create_application(
            user_id=user.id,
            username=user.username,
            student_name=data["student_name"],
            phone=data["phone"],
            age_or_grade=data["age_or_grade"],
            preferred_time=data["preferred_time"],
            courses=selected_names,
        )
        await state.clear()

        price_text = format_price(app["price_uzs"], app["course_count"])
        admin_flag = is_admin(user.id, admin_ids)

        if callback.message:
            await callback.message.edit_text(
                f"✅ <b>Arizangiz qabul qilindi! (#{app['id']})</b>\n\n"
                f"👤 <b>O‘quvchi:</b> {app['student_name']}\n"
                f"📱 <b>Telefon:</b> {app['phone']}\n"
                f"🎓 <b>Yosh / Sinf:</b> {app['age_or_grade']}\n"
                f"⏰ <b>Qulay vaqt:</b> {app['preferred_time']}\n"
                f"📚 <b>Kurslar:</b> {app['courses']}\n"
                f"💰 <b>Hisoblangan narx:</b> {price_text}\n\n"
                "Tez orada administrator yoki ustoz siz bilan bog‘lanadi.",
                parse_mode="HTML",
            )
            await callback.message.answer(
                "Asosiy menyu:",
                reply_markup=main_menu(is_admin=admin_flag),
            )

        username_line = f"@{user.username}" if user.username else "yo‘q"
        admin_msg = (
            f"🆕 <b>Yangi o‘quvchi arizasi (#{app['id']})</b>\n\n"
            f"👤 <b>Ism-familiya:</b> {app['student_name']}\n"
            f"📱 <b>Telefon:</b> {app['phone']}\n"
            f"🎓 <b>Yosh / Sinf:</b> {app['age_or_grade']}\n"
            f"⏰ <b>Qulay vaqt:</b> {app['preferred_time']}\n"
            f"📚 <b>Kurslar:</b> {app['courses']}\n"
            f"💰 <b>Narx:</b> {price_text}\n"
            f"🔗 <b>Telegram:</b> {username_line} (<code>{user.id}</code>)"
        )
        for adm_id in admin_ids:
            try:
                await bot.send_message(
                    chat_id=adm_id,
                    text=admin_msg,
                    parse_mode="HTML",
                    reply_markup=application_action_kb(app["id"]),
                )
            except Exception as exc:
                logger.warning("Adminga xabar yuborilmadi (%s): %s", adm_id, exc)

        await callback.answer()

    @dp.message(F.text == "🛠 Admin panel")
    async def open_admin_panel(message: Message) -> None:
        if not is_admin(message.from_user.id if message.from_user else None, admin_ids):
            await message.answer("Bu bo‘lim faqat administrator va ustoz uchun.")
            return
        await message.answer(
            "🛠 <b>POWER ACADEMY — Admin panel</b>\nKerakli amalni tanlang:",
            parse_mode="HTML",
            reply_markup=admin_menu_kb(),
        )

    @dp.callback_query(F.data == "adm:stats")
    async def adm_stats(callback: CallbackQuery) -> None:
        if not is_admin(callback.from_user.id, admin_ids):
            await callback.answer("Ruxsat yo‘q", show_alert=True)
            return
        stats = db.get_stats()
        if callback.message:
            await callback.message.answer(
                "📊 <b>Statistika</b>\n"
                f"• Jami foydalanuvchilar: <b>{stats['users']}</b>\n"
                f"• Jami arizalar: <b>{stats['apps']}</b>\n"
                f"• Yangi arizalar: <b>{stats['new_apps']}</b>\n"
                f"• Tasdiqlangan arizalar: <b>{stats['approved_apps']}</b>",
                parse_mode="HTML",
            )
        await callback.answer()

    @dp.callback_query(F.data == "adm:apps")
    async def adm_recent_apps(callback: CallbackQuery) -> None:
        if not is_admin(callback.from_user.id, admin_ids):
            await callback.answer("Ruxsat yo‘q", show_alert=True)
            return
        apps = db.get_recent_applications(limit=5)
        if not apps:
            await callback.answer("Hozircha arizalar yo‘q", show_alert=True)
            return
        if callback.message:
            for item in apps:
                status_label = {
                    "new": "🆕 Yangi",
                    "approved": "✅ Tasdiqlangan",
                    "rejected": "❌ Rad etilgan",
                }.get(item["status"], item["status"])
                text = (
                    f"<b>Ariza #{item['id']}</b> — {status_label}\n"
                    f"👤 {item['student_name']} | 📱 {item['phone']}\n"
                    f"🎓 {item['age_or_grade']} | ⏰ {item['preferred_time']}\n"
                    f"📚 {item['courses']} ({format_price(item['price_uzs'], item['course_count'])})"
                )
                await callback.message.answer(
                    text,
                    parse_mode="HTML",
                    reply_markup=application_action_kb(item["id"]),
                )
        await callback.answer()

    @dp.callback_query(F.data.startswith("app:"))
    async def adm_app_action(callback: CallbackQuery, bot: Bot) -> None:
        if not is_admin(callback.from_user.id, admin_ids):
            await callback.answer("Ruxsat yo‘q", show_alert=True)
            return
        _, action, raw_id = callback.data.split(":", 2)  # type: ignore[union-attr]
        app_id = int(raw_id)
        new_status = "approved" if action == "approve" else "rejected"
        updated = db.update_status(app_id, new_status)
        if not updated:
            await callback.answer("Ariza topilmadi", show_alert=True)
            return

        status_uz = "TASDIQLANDI ✅" if new_status == "approved" else "RAD ETILDI ❌"
        if callback.message and callback.message.text:
            await callback.message.edit_text(
                f"{callback.message.html_text}\n\n<b>Holat:</b> {status_uz}",
                parse_mode="HTML",
            )

        user_notice = (
            f"🎓 <b>POWER ACADEMY</b>\n"
            f"Sizning <b>#{app_id}</b>-raqamli arizangiz (<b>{updated['courses']}</b>) "
            f"{'tasdiqlandi! Tez orada siz bilan bog‘lanamiz.' if new_status == 'approved' else 'hozircha qabul qilinmadi. Batafsil ma’lumot uchun biz bilan bog‘laning.'}"
        )
        try:
            await bot.send_message(chat_id=updated["user_id"], text=user_notice, parse_mode="HTML")
        except Exception as exc:
            logger.warning("O'quvchiga xabar bormadi: %s", exc)

        await callback.answer("Holat yangilandi")

    @dp.callback_query(F.data == "adm:broadcast")
    async def adm_broadcast_start(callback: CallbackQuery, state: FSMContext) -> None:
        if not is_admin(callback.from_user.id, admin_ids):
            await callback.answer("Ruxsat yo‘q", show_alert=True)
            return
        await state.set_state(BroadcastStates.waiting_text)
        if callback.message:
            await callback.message.answer(
                "📢 Barcha foydalanuvchilarga yuboriladigan xabar matnini yozing "
                "(yoki bekor qilish uchun <code>❌ Bekor qilish</code> bosing):",
                parse_mode="HTML",
                reply_markup=cancel_kb(),
            )
        await callback.answer()

    @dp.message(BroadcastStates.waiting_text, F.text)
    async def adm_broadcast_send(message: Message, state: FSMContext, bot: Bot) -> None:
        if not is_admin(message.from_user.id if message.from_user else None, admin_ids):
            return
        text_to_send = (message.text or "").strip()
        await state.clear()

        user_ids = db.get_all_user_ids()
        sent_count = 0
        for uid in user_ids:
            try:
                await bot.send_message(
                    chat_id=uid,
                    text=f"📢 <b>POWER ACADEMY xabari:</b>\n\n{text_to_send}",
                    parse_mode="HTML",
                )
                sent_count += 1
            except Exception:
                continue

        await message.answer(
            f"✅ Xabar <b>{sent_count}</b> ta foydalanuvchiga yuborildi.",
            parse_mode="HTML",
            reply_markup=main_menu(is_admin=True),
        )

    return dp


async def run_polling_mode(bot: Bot, dp: Dispatcher) -> None:
    logger.info("Polling rejimida ishga tushmoqda...")
    await dp.start_polling(bot, polling_timeout=25)


async def run_webhook_mode(bot: Bot, dp: Dispatcher, config: Config) -> None:
    if not config.webhook_url:
        raise ValueError("RUN_MODE=webhook bo'lganda WEBHOOK_URL ko'rsatilishi shart!")

    full_webhook_url = f"{config.webhook_url.rstrip('/')}{config.webhook_path}"
    logger.info("Webhook o'rnatilmoqda: %s", full_webhook_url)
    await bot.set_webhook(url=full_webhook_url, drop_pending_updates=True)

    app = web.Application()

    async def healthcheck(_: web.Request) -> web.Response:
        return web.Response(text="OK")

    app.router.add_get("/health", healthcheck)

    webhook_requests_handler = SimpleRequestHandler(dispatcher=dp, bot=bot)
    webhook_requests_handler.register(app, path=config.webhook_path)
    setup_application(app, dp, bot=bot)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host=config.web_host, port=config.web_port)
    await site.start()
    logger.info("Texnik server %s:%s portda ishlamoqda...", config.web_host, config.web_port)

    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await bot.delete_webhook(drop_pending_updates=False)
        await runner.cleanup()


async def main() -> None:
    config = load_config()
    db_path = resolve_db_path(getattr(config, "db_path", None))
    logger.info("Baza fayli ishlatilmoqda: %s", db_path)
    db = Database(db_path)
    session = AiohttpSession(timeout=35.0)
    bot = Bot(token=config.bot_token, session=session)
    dp = await build_dispatcher(db=db, admin_ids=config.admin_ids, banner_image=config.banner_image)

    try:
        if config.run_mode == "webhook":
            await run_webhook_mode(bot=bot, dp=dp, config=config)
        else:
            await run_polling_mode(bot=bot, dp=dp)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot to'xtatildi.")