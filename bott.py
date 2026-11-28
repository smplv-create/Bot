import asyncio
import sqlite3
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

BOT_TOKEN = "9030539900:AAFP3c2ijp2rGFHMkQzkUr19gEGTwP4Zsb8"
TEACHER_IDS = {884373631}  # Замените на ваш Telegram user_id
ROWS_COUNT = 3
DESKS_PER_ROW = 5
DB_PATH = "desks.db"

WEEK_SCHEDULE: list[tuple[str, list[str]]] = [
    (
        "Понедельник",
        ["ОБЖ", "Биология", "Татарский язык", "География", "Физкультура", "Литература"],
    ),
    (
        "Вторник",
        ["Алгебра", "Геометрия", "Физика", "Русский язык", "История", "Татарский язык"],
    ),
    (
        "Среда",
        ["Русский язык", "Татарский язык", "Английский язык", "Физика", "Алгебра", "Информатика"],
    ),
    (
        "Четверг",
        ["Физкультура", "История", "Литература", "Русский язык", "География", "Практикум"],
    ),
    (
        "Пятница",
        ["Алгебра", "Химия", "Обществознание", "Биология", "Физика", "Английский язык"],
    ),
    (
        "Суббота",
        ["Химия", "Литература", "Технология", "Английский язык", "Вероятность и статистика", "Геометрия"],
    ),
]

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

user_selected_lesson: dict[int, int] = {}
teacher_remove_mode: dict[int, bool] = {}


def is_teacher(user_id: int | None) -> bool:
    return user_id is not None and user_id in TEACHER_IDS


def create_lesson_in_cursor(cur: sqlite3.Cursor, title: str) -> int:
    cur.execute("INSERT INTO lessons (title) VALUES (?)", (title,))
    lesson_id = cur.lastrowid
    for r in range(1, ROWS_COUNT + 1):
        for d in range(1, DESKS_PER_ROW + 1):
            code = f"{r}-{d}"
            cur.execute(
                """
                INSERT INTO desks (lesson_id, seat_code, row_num, desk_num, user_id, user_name)
                VALUES (?, ?, ?, ?, NULL, NULL)
                """,
                (lesson_id, code, r, d),
            )
    return lesson_id


def seed_schedule_in_cursor(cur: sqlite3.Cursor) -> None:
    for day_name, subjects in WEEK_SCHEDULE:
        for idx, subject in enumerate(subjects, start=1):
            title = f"{day_name}, {idx} ур. — {subject}"
            create_lesson_in_cursor(cur, title)


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS desks (
            lesson_id INTEGER NOT NULL,
            seat_code TEXT NOT NULL,
            row_num INTEGER NOT NULL,
            desk_num INTEGER NOT NULL,
            user_id INTEGER,
            user_name TEXT,
            PRIMARY KEY (lesson_id, seat_code),
            FOREIGN KEY (lesson_id) REFERENCES lessons(id) ON DELETE CASCADE
        )
        """
    )

    cur.execute("SELECT COUNT(*) FROM lessons")
    if cur.fetchone()[0] == 0:
        seed_schedule_in_cursor(cur)

    conn.commit()
    conn.close()


def add_lesson(title: str) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    lesson_id = create_lesson_in_cursor(cur, title)
    conn.commit()
    conn.close()
    return lesson_id


def get_lessons() -> list[tuple[int, str]]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT id, title FROM lessons ORDER BY id")
    rows = cur.fetchall()
    conn.close()
    return rows


def resolve_lesson_id(user_id: int) -> tuple[int, str, list[tuple[int, str]]]:
    lessons = get_lessons()
    selected = user_selected_lesson.get(user_id)
    valid_ids = {lid for lid, _ in lessons}
    if selected not in valid_ids:
        selected = lessons[0][0]
        user_selected_lesson[user_id] = selected
    title = next(t for lid, t in lessons if lid == selected)
    return selected, title, lessons


def get_lesson_desks(lesson_id: int) -> list[tuple[str, int, int, int | None, str | None]]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT seat_code, row_num, desk_num, user_id, user_name
        FROM desks
        WHERE lesson_id = ?
        ORDER BY row_num, desk_num
        """,
        (lesson_id,),
    )
    rows = cur.fetchall()
    conn.close()
    return rows


def book_desk(lesson_id: int, seat_code: str, user_id: int, user_name: str) -> tuple[bool, str]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute(
        "SELECT seat_code FROM desks WHERE lesson_id = ? AND user_id = ?",
        (lesson_id, user_id),
    )
    existing = cur.fetchone()
    if existing and existing[0] != seat_code:
        conn.close()
        return False, f"На этом уроке вы уже заняли парту {existing[0]}."

    if existing and existing[0] == seat_code:
        conn.close()
        return False, f"Парта {seat_code} уже забронирована за вами."

    cur.execute(
        "SELECT user_id, user_name FROM desks WHERE lesson_id = ? AND seat_code = ?",
        (lesson_id, seat_code),
    )
    row = cur.fetchone()
    if not row:
        conn.close()
        return False, "Такой парты нет."

    if row[0] is not None:
        conn.close()
        return False, f"Парту {seat_code} уже занял(а): {row[1]}."

    cur.execute(
        "UPDATE desks SET user_id = ?, user_name = ? WHERE lesson_id = ? AND seat_code = ?",
        (user_id, user_name, lesson_id, seat_code),
    )
    conn.commit()
    conn.close()
    return True, f"Вы забронировали парту {seat_code}!"


def release_user_desk(lesson_id: int, user_id: int) -> tuple[bool, str]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT seat_code FROM desks WHERE lesson_id = ? AND user_id = ?",
        (lesson_id, user_id),
    )
    row = cur.fetchone()
    if not row:
        conn.close()
        return False, "На этом уроке у вас нет забронированной парты."

    seat_code = row[0]
    cur.execute(
        "UPDATE desks SET user_id = NULL, user_name = NULL WHERE lesson_id = ? AND seat_code = ?",
        (lesson_id, seat_code),
    )
    conn.commit()
    conn.close()
    return True, f"Парта {seat_code} снова свободна."


def release_seat_by_teacher(lesson_id: int, seat_code: str) -> tuple[bool, str]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT user_id, user_name FROM desks WHERE lesson_id = ? AND seat_code = ?",
        (lesson_id, seat_code),
    )
    row = cur.fetchone()
    if not row:
        conn.close()
        return False, "Такой парты нет."

    if row[0] is None:
        conn.close()
        return False, f"Парта {seat_code} уже свободна."

    old_user = row[1] or "ученика"
    cur.execute(
        "UPDATE desks SET user_id = NULL, user_name = NULL WHERE lesson_id = ? AND seat_code = ?",
        (lesson_id, seat_code),
    )
    conn.commit()
    conn.close()
    return True, f"Снята бронь с парты {seat_code} ({old_user})."


def reset_lesson_desks(lesson_id: int) -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "UPDATE desks SET user_id = NULL, user_name = NULL WHERE lesson_id = ?",
        (lesson_id,),
    )
    conn.commit()
    conn.close()


def reset_all_weeks_desks() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("UPDATE desks SET user_id = NULL, user_name = NULL")
    conn.commit()
    conn.close()


def format_user_label(event: Message | CallbackQuery) -> str:
    u = event.from_user
    if u.username:
        return f"@{u.username}"
    return u.full_name or f"ID {u.id}"


def build_board_text_and_keyboard(current_user_id: int) -> tuple[str, InlineKeyboardMarkup]:
    lesson_id, lesson_title, lessons = resolve_lesson_id(current_user_id)
    desks = get_lesson_desks(lesson_id)
    teacher = is_teacher(current_user_id)
    remove_mode = teacher and teacher_remove_mode.get(current_user_id, False)

    header = f"<b>{lesson_title}</b>\nРассадка (3 ряда по 5 парт)"
    if remove_mode:
        header += "\n⚠️ <b>Режим учителя: нажмите на занятую парту (❌), чтобы снять бронь.</b>"

    lines = [header, ""]
    buttons: list[list[InlineKeyboardButton]] = []
    my_seat: str | None = None

    for r in range(1, ROWS_COUNT + 1):
        lines.append(f"<b>Ряд {r}:</b>")
        row_btns: list[InlineKeyboardButton] = []

        for seat_code, row_num, desk_num, owner_id, owner_name in desks:
            if row_num != r:
                continue

            if owner_id is None:
                lines.append(f"  🟢 Парта {seat_code} — свободно")
                row_btns.append(
                    InlineKeyboardButton(
                        text=f"{seat_code} 🟢", callback_data=f"book:{lesson_id}:{seat_code}"
                    )
                )
            else:
                if owner_id == current_user_id:
                    my_seat = seat_code
                lines.append(f"  🔴 Парта {seat_code} — {owner_name}")
                if remove_mode:
                    row_btns.append(
                        InlineKeyboardButton(
                            text=f"{seat_code} ❌", callback_data=f"unbook:{lesson_id}:{seat_code}"
                        )
                    )
                else:
                    row_btns.append(
                        InlineKeyboardButton(
                            text=f"{seat_code} 🔴", callback_data=f"busy:{seat_code}"
                        )
                    )

        buttons.append(row_btns)
        lines.append("")

    idx = next(i for i, (lid, _) in enumerate(lessons) if lid == lesson_id)
    prev_id = lessons[(idx - 1) % len(lessons)][0]
    next_id = lessons[(idx + 1) % len(lessons)][0]
    buttons.append(
        [
            InlineKeyboardButton(text="◀️ Урок", callback_data=f"lesson:{prev_id}"),
            InlineKeyboardButton(text="🔄 Обновить", callback_data="refresh"),
            InlineKeyboardButton(text="Урок ▶️", callback_data=f"lesson:{next_id}"),
        ]
    )

    if my_seat is not None:
        buttons.append(
            [
                InlineKeyboardButton(
                    text=f"❌ Освободить {my_seat}", callback_data=f"release:{lesson_id}"
                )
            ]
        )

    if teacher:
        mode_btn_text = "✅ Готово" if remove_mode else "🛠 Снять бронь"
        buttons.append(
            [
                InlineKeyboardButton(text=mode_btn_text, callback_data="toggle_remove"),
                InlineKeyboardButton(text="➕ Урок", callback_data="ask_new_lesson"),
                InlineKeyboardButton(text="🧹 Сброс", callback_data=f"ask_reset:{lesson_id}"),
            ]
        )
        buttons.append(
            [
                InlineKeyboardButton(text="💣 Сбросить ВСЮ НЕДЕЛЮ", callback_data="ask_reset_week")
            ]
        )

    return "\n".join(lines).strip(), InlineKeyboardMarkup(inline_keyboard=buttons)


@dp.message(CommandStart())
async def cmd_start(message: Message) -> None:
    text, kb = build_board_text_and_keyboard(message.from_user.id)
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.message(Command("addlesson"))
async def cmd_add_lesson(message: Message, command: CommandObject) -> None:
    if not is_teacher(message.from_user.id):
        await message.answer("Эта команда доступна только учителю.")
        return

    title = (command.args or "").strip()
    if not title:
        await message.answer(
            "Укажите название урока: <code>/addlesson Понедельник, 7 ур. — Факультатив</code>",
            parse_mode="HTML",
        )
        return

    new_id = add_lesson(title)
    user_selected_lesson[message.from_user.id] = new_id
    text, kb = build_board_text_and_keyboard(message.from_user.id)
    await message.answer(f"Создан урок: <b>{title}</b>", parse_mode="HTML")
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.message(Command("reset"))
async def cmd_reset(message: Message) -> None:
    if not is_teacher(message.from_user.id):
        await message.answer("Эта команда доступна только учителю.")
        return

    lesson_id, lesson_title, _ = resolve_lesson_id(message.from_user.id)
    reset_lesson_desks(lesson_id)
    text, kb = build_board_text_and_keyboard(message.from_user.id)
    await message.answer(f"Рассадка очищена для урока: <b>{lesson_title}</b>", parse_mode="HTML")
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.message(Command("resetweek"))
async def cmd_reset_week(message: Message) -> None:
    if not is_teacher(message.from_user.id):
        await message.answer("Эта команда доступна только учителю.")
        return

    reset_all_weeks_desks()
    text, kb = build_board_text_and_keyboard(message.from_user.id)
    await message.answer("Полная очистка: все парты на всю неделю освобождены.", parse_mode="HTML")
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data.startswith("lesson:"))
async def on_switch_lesson(callback: CallbackQuery) -> None:
    lesson_id = int(callback.data.split(":", 1)[1])
    user_selected_lesson[callback.from_user.id] = lesson_id
    text, kb = build_board_text_and_keyboard(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@dp.callback_query(F.data == "ask_new_lesson")
async def on_ask_new_lesson(callback: CallbackQuery) -> None:
    if not is_teacher(callback.from_user.id):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    await callback.message.answer(
        "Чтобы добавить дополнительный урок, отправьте команду:\n"
        "<code>/addlesson Понедельник, 7 ур. — Факультатив</code>",
        parse_mode="HTML",
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("book:"))
async def on_book(callback: CallbackQuery) -> None:
    _, lesson_str, seat_code = callback.data.split(":", 2)
    lesson_id = int(lesson_str)
    user_label = format_user_label(callback)
    ok, msg = book_desk(lesson_id, seat_code, callback.from_user.id, user_label)
    await callback.answer(msg, show_alert=not ok)

    user_selected_lesson[callback.from_user.id] = lesson_id
    text, kb = build_board_text_and_keyboard(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data.startswith("busy:"))
async def on_busy(callback: CallbackQuery) -> None:
    seat_code = callback.data.split(":", 1)[1]
    await callback.answer(f"Парта {seat_code} уже занята.", show_alert=False)


@dp.callback_query(F.data.startswith("unbook:"))
async def on_unbook(callback: CallbackQuery) -> None:
    if not is_teacher(callback.from_user.id):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    _, lesson_str, seat_code = callback.data.split(":", 2)
    lesson_id = int(lesson_str)
    ok, msg = release_seat_by_teacher(lesson_id, seat_code)
    await callback.answer(msg, show_alert=not ok)

    user_selected_lesson[callback.from_user.id] = lesson_id
    text, kb = build_board_text_and_keyboard(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data == "toggle_remove")
async def on_toggle_remove(callback: CallbackQuery) -> None:
    if not is_teacher(callback.from_user.id):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    uid = callback.from_user.id
    teacher_remove_mode[uid] = not teacher_remove_mode.get(uid, False)
    text, kb = build_board_text_and_keyboard(uid)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@dp.callback_query(F.data.startswith("ask_reset:"))
async def on_ask_reset(callback: CallbackQuery) -> None:
    if not is_teacher(callback.from_user.id):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    lesson_id = int(callback.data.split(":", 1)[1])
    confirm_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🗑 Да, очистить урок", callback_data=f"do_reset:{lesson_id}"
                ),
                InlineKeyboardButton(text="Отмена", callback_data="refresh"),
            ]
        ]
    )
    await callback.message.edit_text(
        "<b>Подтвердите сброс</b>\nОчистить бронь со всех 15 парт на этом уроке?",
        reply_markup=confirm_kb,
        parse_mode="HTML",
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("do_reset:"))
async def on_do_reset(callback: CallbackQuery) -> None:
    if not is_teacher(callback.from_user.id):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    lesson_id = int(callback.data.split(":", 1)[1])
    reset_lesson_desks(lesson_id)
    user_selected_lesson[callback.from_user.id] = lesson_id
    text, kb = build_board_text_and_keyboard(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer("Урок очищен.")


@dp.callback_query(F.data == "ask_reset_week")
async def on_ask_reset_week(callback: CallbackQuery) -> None:
    if not is_teacher(callback.from_user.id):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    confirm_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💣 Да, сбросить ВСЮ НЕДЕЛЮ", callback_data="do_reset_week"),
                InlineKeyboardButton(text="Отмена", callback_data="refresh"),
            ]
        ]
    )
    await callback.message.edit_text(
        "<b>⚠️ Подтверждение глобального сброса</b>\n"
        "Вы уверены, что хотите снять бронь со ВСЕХ уроков на всю неделю?",
        reply_markup=confirm_kb,
        parse_mode="HTML",
    )
    await callback.answer()


@dp.callback_query(F.data == "do_reset_week")
async def on_do_reset_week(callback: CallbackQuery) -> None:
    if not is_teacher(callback.from_user.id):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    reset_all_weeks_desks()
    text, kb = build_board_text_and_keyboard(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer("Вся неделя сброшена.")


@dp.callback_query(F.data.startswith("release:"))
async def on_release(callback: CallbackQuery) -> None:
    lesson_id = int(callback.data.split(":", 1)[1])
    _, msg = release_user_desk(lesson_id, callback.from_user.id)
    await callback.answer(msg, show_alert=False)

    user_selected_lesson[callback.from_user.id] = lesson_id
    text, kb = build_board_text_and_keyboard(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data == "refresh")
async def on_refresh(callback: CallbackQuery) -> None:
    text, kb = build_board_text_and_keyboard(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer("Обновлено")


async def main() -> None:
    init_db()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())