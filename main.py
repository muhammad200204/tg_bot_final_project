import os
import logging
from datetime import datetime

import telebot
from telebot import types
from dotenv import load_dotenv

from logging_config import setup_logging
from db import (
    init_db, add_book, get_books_by_status, update_book_status,
    update_book_rating, update_book_notes, delete_book, search_books,
    add_quote, get_quotes, delete_quote,
    set_challenge, get_challenge, get_challenge_progress,
    get_user_stats, get_all_user_books, get_book_by_id
)
from openrouter_client import chat_once

setup_logging()
logger = logging.getLogger(__name__)

load_dotenv()
TOKEN = os.getenv("TOKEN")

if not TOKEN:
    raise RuntimeError("В .env файле нет TOKEN")

bot = telebot.TeleBot(TOKEN)
init_db()

user_states = {}

def make_main_kb() -> types.ReplyKeyboardMarkup:
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.row("Читаю", "Прочитано")
    kb.row("Хочу прочитать", "Цитаты")
    kb.row("Статистика", "Челлендж")
    kb.row("Рекомендации книг", "/help")
    return kb

def make_shelf_kb(status: str) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton("Читаю", callback_data="shelf:reading"),
        types.InlineKeyboardButton("Хочу", callback_data="shelf:wishlist")
    )
    return kb

def make_book_actions_kb(book_id: int, status: str) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()

    if status == "reading":
        kb.row(
            types.InlineKeyboardButton("Дочитал", callback_data=f"done:{book_id}"),
            types.InlineKeyboardButton("Заметка", callback_data=f"note:{book_id}")
        )
    elif status == "wishlist":
        kb.row(
            types.InlineKeyboardButton("Начать читать", callback_data=f"start_reading:{book_id}")
        )
    elif status == "finished":
        kb.row(
            types.InlineKeyboardButton("Оценить", callback_data=f"rate:{book_id}"),
            types.InlineKeyboardButton("Заметка", callback_data=f"note:{book_id}")
        )

    kb.row(
        types.InlineKeyboardButton("Цитата", callback_data=f"add_quote:{book_id}"),
        types.InlineKeyboardButton("Удалить", callback_data=f"delete:{book_id}")
    )
    return kb

def make_rating_kb(book_id: int) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(*[
        types.InlineKeyboardButton(f"{'⭐' * i}", callback_data=f"setrating:{book_id}:{i}")
        for i in range(1, 6)
    ])
    return kb

def make_books_list_kb(books: list, action_prefix: str) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    for book in books[:10]:
        book_id, title, author, *_ = book
        display = f"{title[:30]}" + (f" — {author[:15]}" if author else "")
        kb.row(types.InlineKeyboardButton(display, callback_data=f"{action_prefix}:{book_id}"))
    return kb

def make_confirm_kb(action: str, item_id: int) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton("Да", callback_data=f"confirm:{action}:{item_id}:yes"),
        types.InlineKeyboardButton("Нет", callback_data=f"confirm:{action}:{item_id}:no")
    )
    return kb

def progress_bar(current: int, total: int, length: int = 10) -> str:
    if total == 0:
        return "░" * length
    filled = int(length * current / total)
    return "█" * filled + "░" * (length - filled)

def format_book(book: tuple, show_rating: bool = True) -> str:
    book_id, title, author, rating, added_at = book[:5]
    text = f"*{title}*"
    if author:
        text += f"\n{author}"
    if show_rating and rating:
        text += f"\n{'⭐' * rating}"
    return text

@bot.message_handler(commands=["start"])
def cmd_start(message):
    bot.reply_to(
        message,
        "*Book Diary Bot*\n\n"
        "Веди свой книжный дневник:\n"
        "• Добавляй книги на полки\n"
        "• Сохраняй любимые цитаты\n"
        "• Ставь челленджи на год\n"
        "• Получай рекомендации\n\n"
        "Начни с /add или используй меню 👇",
        reply_markup=make_main_kb(),
        parse_mode="Markdown"
    )
    logger.info(f"Пользователь {message.from_user.id} запустил бота")

@bot.message_handler(commands=["help"])
def cmd_help(message):
    help_text = """
*Команды бота:*

*Книги:*
/add — Добавить книгу
/reading — Что читаю сейчас
/finished — Прочитанные
/wishlist — Хочу прочитать
/search — Поиск по книгам

*Цитаты:*
/quote — Добавить цитату
/quotes — Мои цитаты

*Прогресс:*
/stats — Статистика
/challenge — Годовой челлендж

*AI:*
/recommend — Рекомендации книг

*Прочее:*
/hide — Скрыть меню
"""
    bot.reply_to(message, help_text, parse_mode="Markdown")

@bot.message_handler(commands=["hide"])
def cmd_hide(message):
    bot.reply_to(
        message,
        "Меню скрыто. /start чтобы вернуть.",
        reply_markup=types.ReplyKeyboardRemove()
    )

@bot.message_handler(commands=["add"])
def cmd_add(message):
    parts = message.text.split(maxsplit=1)

    if len(parts) > 1:
        process_add_book(message, parts[1])
    else:
        msg = bot.reply_to(
            message,
            "Напиши название книги и автора:\n\n"
            "Например: _Мастер и Маргарита - Булгаков_",
            parse_mode="Markdown"
        )
        bot.register_next_step_handler(msg, step_add_book)

def step_add_book(message):
    if message.text and not message.text.startswith("/"):
        process_add_book(message, message.text)
    else:
        bot.reply_to(message, "Отменено")

def process_add_book(message, text: str):
    if " - " in text:
        title, author = text.split(" - ", 1)
    elif " — " in text:
        title, author = text.split(" — ", 1)
    else:
        title, author = text.strip(), None

    title = title.strip()
    author = author.strip() if author else None

    user_states[message.from_user.id] = {
        "action": "add_book",
        "title": title,
        "author": author
    }

    display = f"*{title}*"
    if author:
        display += f"\n{author}"

    bot.reply_to(
        message,
        f"{display}\n\nНа какую полку?",
        reply_markup=make_shelf_kb("add"),
        parse_mode="Markdown"
    )

@bot.callback_query_handler(func=lambda c: c.data.startswith("shelf:"))
def callback_shelf(c):
    status = c.data.split(":")[1]
    user_id = c.from_user.id

    if user_id not in user_states or user_states[user_id].get("action") != "add_book":
        bot.answer_callback_query(c.id, "Что-то пошло не так")
        return

    data = user_states.pop(user_id)
    book_id = add_book(user_id, data["title"], data["author"], status)

    status_text = {"reading": "Читаю", "wishlist": "Хочу прочитать"}

    bot.edit_message_text(
        f"Добавлено на полку *{status_text.get(status, status)}*:\n\n"
        f"*{data['title']}*" + (f"\n{data['author']}" if data['author'] else ""),
        chat_id=c.message.chat.id,
        message_id=c.message.message_id,
        parse_mode="Markdown"
    )
    bot.answer_callback_query(c.id, "Книга добавлена!")
    logger.info(f"Книга добавлена: {data['title']} (user {user_id})")

@bot.message_handler(commands=["reading"])
@bot.message_handler(func=lambda m: m.text == "Читаю")
def cmd_reading(message):
    show_shelf(message, "reading", "Сейчас читаю")

@bot.message_handler(commands=["finished"])
@bot.message_handler(func=lambda m: m.text == "Прочитано")
def cmd_finished(message):
    show_shelf(message, "finished", "Прочитанные книги")

@bot.message_handler(commands=["wishlist"])
@bot.message_handler(func=lambda m: m.text == "Хочу прочитать")
def cmd_wishlist(message):
    show_shelf(message, "wishlist", "Хочу прочитать")

def show_shelf(message, status: str, title: str):
    books = get_books_by_status(message.from_user.id, status)

    if not books:
        empty_messages = {
            "reading": "Ты сейчас ничего не читаешь.\nДобавь книгу: /add",
            "finished": "Пока нет прочитанных книг.\nВремя начать!",
            "wishlist": "Список желаний пуст.\nДобавь книги, которые хочешь прочитать!"
        }
        bot.reply_to(message, f"{empty_messages.get(status, 'Пусто')}")
        return

    text = f"*{title}:*\n\n"
    for i, book in enumerate(books, 1):
        book_id, book_title, author, rating, _ = book
        line = f"{i}. {book_title}"
        if author:
            line += f" — {author}"
        if rating:
            line += f" {'⭐' * rating}"
        text += line + "\n"

    text += "\n_Нажми на книгу для действий:_"

    bot.reply_to(
        message,
        text,
        reply_markup=make_books_list_kb(books, "book"),
        parse_mode="Markdown"
    )

@bot.callback_query_handler(func=lambda c: c.data.startswith("book:"))
def callback_book_details(c):
    book_id = int(c.data.split(":")[1])
    book = get_book_by_id(book_id)

    if not book:
        bot.answer_callback_query(c.id, "Книга не найдена")
        return

    _, _, title, author, status, rating, notes, added_at, finished_at = book

    text = f"*{title}*\n"
    if author:
        text += f"{author}\n"

    status_icons = {"reading": "Читаю", "finished": "Прочитано", "wishlist": "Хочу"}
    text += f"\nСтатус: {status_icons.get(status, status)}"

    if rating:
        text += f"\nОценка: {'⭐' * rating}"

    if notes:
        text += f"\n\nЗаметка:\n_{notes}_"

    if finished_at:
        text += f"\n\nДочитано: {finished_at[:10]}"

    bot.edit_message_text(
        text,
        chat_id=c.message.chat.id,
        message_id=c.message.message_id,
        reply_markup=make_book_actions_kb(book_id, status),
        parse_mode="Markdown"
    )

@bot.callback_query_handler(func=lambda c: c.data.startswith("start_reading:"))
def callback_start_reading(c):
    book_id = int(c.data.split(":")[1])
    update_book_status(book_id, "reading")

    book = get_book_by_id(book_id)
    bot.edit_message_text(
        f"Начинаем читать:\n*{book[2]}*\n\nУдачи!",
        chat_id=c.message.chat.id,
        message_id=c.message.message_id,
        parse_mode="Markdown"
    )
    bot.answer_callback_query(c.id, "Книга перемещена в 'Читаю'")

@bot.callback_query_handler(func=lambda c: c.data.startswith("done:"))
def callback_done(c):
    book_id = int(c.data.split(":")[1])
    update_book_status(book_id, "finished")

    book = get_book_by_id(book_id)

    year = datetime.now().year
    challenge = get_challenge(c.from_user.id, year)
    progress_text = ""

    if challenge:
        progress = get_challenge_progress(c.from_user.id, year)
        goal = challenge[0]
        bar = progress_bar(progress, goal)
        progress_text = f"\n\nПрогресс челленджа: {progress}/{goal}\n{bar}"

    bot.edit_message_text(
        f"Поздравляю! Ты дочитал:\n*{book[2]}*\n\nОцени книгу:{progress_text}",
        chat_id=c.message.chat.id,
        message_id=c.message.message_id,
        reply_markup=make_rating_kb(book_id),
        parse_mode="Markdown"
    )
    bot.answer_callback_query(c.id, "Книга прочитана!")
    logger.info(f"Книга прочитана: {book[2]} (user {c.from_user.id})")

@bot.callback_query_handler(func=lambda c: c.data.startswith("rate:"))
def callback_rate(c):
    book_id = int(c.data.split(":")[1])
    book = get_book_by_id(book_id)

    bot.edit_message_text(
        f"Оцени книгу *{book[2]}*:",
        chat_id=c.message.chat.id,
        message_id=c.message.message_id,
        reply_markup=make_rating_kb(book_id),
        parse_mode="Markdown"
    )

@bot.callback_query_handler(func=lambda c: c.data.startswith("setrating:"))
def callback_set_rating(c):
    parts = c.data.split(":")
    book_id = int(parts[1])
    rating = int(parts[2])

    update_book_rating(book_id, rating)
    book = get_book_by_id(book_id)

    bot.edit_message_text(
        f"Оценка сохранена!\n\n*{book[2]}*\n{'⭐' * rating}",
        chat_id=c.message.chat.id,
        message_id=c.message.message_id,
        parse_mode="Markdown"
    )
    bot.answer_callback_query(c.id, f"Оценка: {'⭐' * rating}")

@bot.callback_query_handler(func=lambda c: c.data.startswith("note:"))
def callback_note(c):
    book_id = int(c.data.split(":")[1])
    book = get_book_by_id(book_id)

    user_states[c.from_user.id] = {"action": "add_note", "book_id": book_id}

    bot.edit_message_text(
        f"Напиши заметку для книги *{book[2]}*:",
        chat_id=c.message.chat.id,
        message_id=c.message.message_id,
        parse_mode="Markdown"
    )
    bot.answer_callback_query(c.id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("delete:"))
def callback_delete(c):
    book_id = int(c.data.split(":")[1])
    book = get_book_by_id(book_id)

    bot.edit_message_text(
        f"Удалить книгу *{book[2]}*?",
        chat_id=c.message.chat.id,
        message_id=c.message.message_id,
        reply_markup=make_confirm_kb("delete_book", book_id),
        parse_mode="Markdown"
    )

@bot.callback_query_handler(func=lambda c: c.data.startswith("confirm:"))
def callback_confirm(c):
    parts = c.data.split(":")
    action = parts[1]
    item_id = int(parts[2])
    choice = parts[3]

    if action == "delete_book":
        if choice == "yes":
            delete_book(item_id)
            bot.edit_message_text(
                "Книга удалена",
                chat_id=c.message.chat.id,
                message_id=c.message.message_id
            )
            bot.answer_callback_query(c.id, "Удалено")
        else:
            bot.edit_message_text(
                "Отменено",
                chat_id=c.message.chat.id,
                message_id=c.message.message_id
            )
            bot.answer_callback_query(c.id, "Отменено")

    elif action == "delete_quote":
        if choice == "yes":
            delete_quote(item_id)
            bot.edit_message_text(
                "Цитата удалена",
                chat_id=c.message.chat.id,
                message_id=c.message.message_id
            )
            bot.answer_callback_query(c.id, "Удалено")
        else:
            bot.edit_message_text(
                "Отменено",
                chat_id=c.message.chat.id,
                message_id=c.message.message_id
            )
            bot.answer_callback_query(c.id, "Отменено")

@bot.message_handler(commands=["quote"])
def cmd_quote(message):
    books = get_books_by_status(message.from_user.id, "reading")
    finished = get_books_by_status(message.from_user.id, "finished")
    all_books = books + finished

    if not all_books:
        bot.reply_to(
            message,
            "У тебя пока нет книг.\n"
            "Сначала добавь книгу: /add"
        )
        return

    bot.reply_to(
        message,
        "Из какой книги цитата?",
        reply_markup=make_books_list_kb(all_books, "quote_book")
    )

@bot.callback_query_handler(func=lambda c: c.data.startswith("quote_book:"))
def callback_quote_book(c):
    book_id = int(c.data.split(":")[1])
    book = get_book_by_id(book_id)

    user_states[c.from_user.id] = {"action": "add_quote", "book_id": book_id}

    bot.edit_message_text(
        f"Напиши цитату из книги *{book[2]}*:",
        chat_id=c.message.chat.id,
        message_id=c.message.message_id,
        parse_mode="Markdown"
    )

@bot.callback_query_handler(func=lambda c: c.data.startswith("add_quote:"))
def callback_add_quote(c):
    book_id = int(c.data.split(":")[1])
    book = get_book_by_id(book_id)

    user_states[c.from_user.id] = {"action": "add_quote", "book_id": book_id}

    bot.send_message(
        c.message.chat.id,
        f"Напиши цитату из книги *{book[2]}*:",
        parse_mode="Markdown"
    )
    bot.answer_callback_query(c.id)

@bot.message_handler(commands=["quotes"])
@bot.message_handler(func=lambda m: m.text == "Цитаты")
def cmd_quotes(message):
    quotes = get_quotes(message.from_user.id)

    if not quotes:
        bot.reply_to(
            message,
            "У тебя пока нет сохранённых цитат.\n"
            "Добавь: /quote"
        )
        return

    text = "*Твои цитаты:*\n\n"
    for q in quotes[:10]:
        q_id, q_text, page, book_title = q
        text += f"_{q_text[:100]}{'...' if len(q_text) > 100 else ''}_\n"
        if book_title:
            text += f"   — {book_title}"
        if page:
            text += f", стр. {page}"
        text += "\n\n"

    bot.reply_to(message, text, parse_mode="Markdown")

@bot.message_handler(commands=["stats"])
@bot.message_handler(func=lambda m: m.text == "Статистика")
def cmd_stats(message):
    stats = get_user_stats(message.from_user.id)

    if stats["finished"] == 0 and stats["reading"] == 0 and stats["wishlist"] == 0:
        bot.reply_to(
            message,
            "Статистика пуста.\nДобавь свою первую книгу: /add"
        )
        return

    text = f"""*Твоя статистика:*

*Книги:*
├ Читаю: {stats['reading']}
├ Прочитано: {stats['finished']}
└ Хочу: {stats['wishlist']}

За {datetime.now().year} год: *{stats['books_this_year']}* книг
Средняя оценка: *{stats['avg_rating']}*
Цитат: *{stats['quotes_count']}*
"""

    if stats["top_authors"]:
        text += "\n*Топ авторов:*\n"
        for author, count in stats["top_authors"]:
            text += f"  • {author} — {count} книг\n"

    bot.reply_to(message, text, parse_mode="Markdown")

@bot.message_handler(commands=["challenge"])
@bot.message_handler(func=lambda m: m.text == "Челлендж")
def cmd_challenge(message):
    year = datetime.now().year
    challenge = get_challenge(message.from_user.id, year)

    if challenge:
        goal = challenge[0]
        progress = get_challenge_progress(message.from_user.id, year)
        bar = progress_bar(progress, goal, 15)
        percent = int(progress / goal * 100) if goal > 0 else 0

        text = f"""*Челлендж {year}*

Цель: *{goal}* книг
Прочитано: *{progress}*

{bar} {percent}%
"""
        if progress >= goal:
            text += "\n*Поздравляю! Цель достигнута!*"
        else:
            remaining = goal - progress
            text += f"\nОсталось: {remaining} книг"

        kb = types.InlineKeyboardMarkup()
        kb.row(types.InlineKeyboardButton("Изменить цель", callback_data="edit_challenge"))

        bot.reply_to(message, text, reply_markup=kb, parse_mode="Markdown")
    else:
        msg = bot.reply_to(
            message,
            f"*Челлендж {year}*\n\n"
            "У тебя пока нет цели на год.\n"
            "Сколько книг хочешь прочитать?\n\n"
            "_Напиши число (например: 12)_",
            parse_mode="Markdown"
        )
        bot.register_next_step_handler(msg, step_set_challenge)

@bot.callback_query_handler(func=lambda c: c.data == "edit_challenge")
def callback_edit_challenge(c):
    msg = bot.send_message(
        c.message.chat.id,
        "Введи новую цель (число книг):"
    )
    bot.register_next_step_handler(msg, step_set_challenge)
    bot.answer_callback_query(c.id)

def step_set_challenge(message):
    try:
        goal = int(message.text.strip())
        if goal < 1 or goal > 365:
            raise ValueError

        year = datetime.now().year
        set_challenge(message.from_user.id, year, goal)

        bot.reply_to(
            message,
            f"Отлично! Цель на {year}: *{goal}* книг\n\n"
            f"Удачи!",
            parse_mode="Markdown"
        )
        logger.info(f"Челлендж установлен: {goal} книг (user {message.from_user.id})")

    except (ValueError, TypeError):
        bot.reply_to(
            message,
            "Введи корректное число от 1 до 365"
        )

@bot.message_handler(commands=["recommend"])
@bot.message_handler(func=lambda m: m.text == "Рекомендации книг")
def cmd_recommend(message):
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton("По настроению", callback_data="ai:mood"),
        types.InlineKeyboardButton("Похожие", callback_data="ai:similar")
    )
    kb.row(
        types.InlineKeyboardButton("Рандом", callback_data="ai:random")
    )

    bot.reply_to(
        message,
        "*Рекомендации книг*\n\nКак подобрать книгу?",
        reply_markup=kb,
        parse_mode="Markdown"
    )

@bot.callback_query_handler(func=lambda c: c.data.startswith("ai:"))
def callback_ai(c):
    mode = c.data.split(":")[1]

    if mode == "mood":
        user_states[c.from_user.id] = {"action": "ai_mood"}
        bot.edit_message_text(
            "Опиши своё настроение или чего хочется:\n\n"
            "_Например: что-то лёгкое и смешное, или глубокое философское_",
            chat_id=c.message.chat.id,
            message_id=c.message.message_id,
            parse_mode="Markdown"
        )

    elif mode == "similar":
        books = get_all_user_books(c.from_user.id)
        if not books:
            bot.answer_callback_query(c.id, "Сначала добавь прочитанные книги")
            return

        bot.answer_callback_query(c.id, "Анализирую...")
        bot.send_chat_action(c.message.chat.id, "typing")

        books_text = "\n".join([
            f"- {b[0]} ({b[1] or 'автор неизвестен'}), оценка: {b[2] or 'нет'}"
            for b in books[:15]
        ])

        messages = [
            {
                "role": "system",
                "content": "Ты литературный эксперт. Рекомендуй 5 книг на основе прочитанного пользователем. Формат: 'Название — Автор'. Кратко объясни почему."
            },
            {
                "role": "user",
                "content": f"Мои книги:\n{books_text}\n\nПорекомендуй похожие!"
            }
        ]

        try:
            response = chat_once(messages)
            bot.send_message(
                c.message.chat.id,
                f"*Рекомендации на основе твоих книг:*\n\n{response}",
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"AI Error: {e}")
            bot.send_message(c.message.chat.id, "AI временно недоступен")

    elif mode == "random":
        bot.answer_callback_query(c.id, "Генерирую...")
        bot.send_chat_action(c.message.chat.id, "typing")

        messages = [
            {
                "role": "system",
                "content": "Ты литературный эксперт. Порекомендуй 5 неожиданных, интересных книг из разных жанров. Формат: 'Название — Автор'. Добавь краткое описание."
            },
            {
                "role": "user",
                "content": "Удиви меня! Хочу что-то необычное."
            }
        ]

        try:
            response = chat_once(messages)
            bot.send_message(
                c.message.chat.id,
                f"*Случайные рекомендации:*\n\n{response}",
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"AI Error: {e}")
            bot.send_message(c.message.chat.id, "AI временно недоступен")

@bot.message_handler(func=lambda m: m.from_user.id in user_states)
def handle_user_state(message):
    user_id = message.from_user.id
    state = user_states.get(user_id, {})
    action = state.get("action")

    if action == "add_note":
        book_id = state["book_id"]
        update_book_notes(book_id, message.text)
        del user_states[user_id]
        bot.reply_to(message, "Заметка сохранена!")

    elif action == "add_quote":
        book_id = state.get("book_id")
        add_quote(user_id, message.text, book_id)
        del user_states[user_id]
        bot.reply_to(message, "Цитата сохранена!")

    elif action == "ai_mood":
        del user_states[user_id]
        bot.send_chat_action(message.chat.id, "typing")

        messages = [
            {
                "role": "system",
                "content": "Ты литературный эксперт. Порекомендуй 5 книг под настроение пользователя. Формат: 'Название — Автор'. Кратко объясни выбор."
            },
            {
                "role": "user",
                "content": f"Хочу книгу: {message.text}"
            }
        ]

        try:
            response = chat_once(messages)
            bot.reply_to(
                message,
                f"*Книги под твоё настроение:*\n\n{response}",
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"AI Error: {e}")
            bot.reply_to(message, "AI временно недоступен")

@bot.message_handler(commands=["search"])
def cmd_search(message):
    parts = message.text.split(maxsplit=1)

    if len(parts) < 2:
        msg = bot.reply_to(message, "Что ищем? Напиши название или автора:")
        bot.register_next_step_handler(msg, step_search)
    else:
        do_search(message, parts[1])

def step_search(message):
    if message.text and not message.text.startswith("/"):
        do_search(message, message.text)

def do_search(message, query: str):
    results = search_books(message.from_user.id, query)

    if not results:
        bot.reply_to(message, f"По запросу '{query}' ничего не найдено")
        return

    text = f"*Результаты поиска:*\n\n"
    for book in results:
        book_id, title, author, status, rating = book
        status_icon = {"reading": "", "finished": "", "wishlist": ""}.get(status, "")
        text += f"{status_icon} {title}"
        if author:
            text += f" — {author}"
        if rating:
            text += f" {'⭐' * rating}"
        text += "\n"

    bot.reply_to(
        message,
        text,
        reply_markup=make_books_list_kb(results, "book"),
        parse_mode="Markdown"
    )

if __name__ == "__main__":
    logger.info("Book Diary Bot started")
    bot.infinity_polling(skip_pending=True)