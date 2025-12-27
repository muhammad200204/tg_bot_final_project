import sqlite3
from datetime import datetime
from typing import Optional

DB_NAME = "books.db"


def get_connection():
    return sqlite3.connect(DB_NAME)


def init_db():
    with get_connection() as conn:
        c = conn.cursor()

        # Книги пользователей
        c.execute("""
        CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            author TEXT,
            status TEXT DEFAULT 'wishlist',
            rating INTEGER,
            notes TEXT,
            added_at TEXT,
            finished_at TEXT
        )
        """)

        # Цитаты
        c.execute("""
        CREATE TABLE IF NOT EXISTS quotes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            book_id INTEGER,
            text TEXT NOT NULL,
            page INTEGER,
            added_at TEXT,
            FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE SET NULL
        )
        """)

        # Челленджи (годовые цели)
        c.execute("""
        CREATE TABLE IF NOT EXISTS challenges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            year INTEGER NOT NULL,
            goal INTEGER NOT NULL,
            created_at TEXT,
            UNIQUE(user_id, year)
        )
        """)

        # Индексы для быстрого поиска
        c.execute("CREATE INDEX IF NOT EXISTS idx_books_user ON books(user_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_books_status ON books(user_id, status)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_quotes_user ON quotes(user_id)")

        conn.commit()



def add_book(user_id: int, title: str, author: str = None, status: str = "wishlist") -> int:
    """Добавляет книгу и возвращает её ID"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute(
            """
            INSERT INTO books (user_id, title, author, status, added_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, title, author, status, datetime.utcnow().isoformat())
        )
        conn.commit()
        return c.lastrowid


def get_book_by_id(book_id: int) -> Optional[tuple]:
    """Получить книгу по ID"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute("SELECT * FROM books WHERE id = ?", (book_id,))
        return c.fetchone()


def get_books_by_status(user_id: int, status: str, limit: int = 20) -> list:
    """Получить книги по статусу (reading, finished, wishlist)"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute(
            """
            SELECT id, title, author, rating, added_at 
            FROM books 
            WHERE user_id = ? AND status = ?
            ORDER BY added_at DESC
            LIMIT ?
            """,
            (user_id, status, limit)
        )
        return c.fetchall()


def update_book_status(book_id: int, status: str):
    """Изменить статус книги"""
    with get_connection() as conn:
        c = conn.cursor()
        if status == "finished":
            c.execute(
                "UPDATE books SET status = ?, finished_at = ? WHERE id = ?",
                (status, datetime.utcnow().isoformat(), book_id)
            )
        else:
            c.execute(
                "UPDATE books SET status = ? WHERE id = ?",
                (status, book_id)
            )
        conn.commit()


def update_book_rating(book_id: int, rating: int):
    """Поставить оценку книге"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute("UPDATE books SET rating = ? WHERE id = ?", (rating, book_id))
        conn.commit()


def update_book_notes(book_id: int, notes: str):
    """Добавить заметку к книге"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute("UPDATE books SET notes = ? WHERE id = ?", (notes, book_id))
        conn.commit()


def delete_book(book_id: int):
    """Удалить книгу"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute("DELETE FROM books WHERE id = ?", (book_id,))
        conn.commit()


def search_books(user_id: int, query: str, limit: int = 10) -> list:
    """Поиск книг пользователя по названию или автору"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute(
            """
            SELECT id, title, author, status, rating 
            FROM books 
            WHERE user_id = ? AND (title LIKE ? OR author LIKE ?)
            ORDER BY added_at DESC
            LIMIT ?
            """,
            (user_id, f"%{query}%", f"%{query}%", limit)
        )
        return c.fetchall()



def add_quote(user_id: int, text: str, book_id: int = None, page: int = None) -> int:
    """Добавить цитату"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute(
            """
            INSERT INTO quotes (user_id, book_id, text, page, added_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, book_id, text, page, datetime.utcnow().isoformat())
        )
        conn.commit()
        return c.lastrowid


def get_quotes(user_id: int, book_id: int = None, limit: int = 20) -> list:
    """Получить цитаты пользователя (опционально — по книге)"""
    with get_connection() as conn:
        c = conn.cursor()
        if book_id:
            c.execute(
                """
                SELECT q.id, q.text, q.page, b.title
                FROM quotes q
                LEFT JOIN books b ON q.book_id = b.id
                WHERE q.user_id = ? AND q.book_id = ?
                ORDER BY q.added_at DESC
                LIMIT ?
                """,
                (user_id, book_id, limit)
            )
        else:
            c.execute(
                """
                SELECT q.id, q.text, q.page, b.title
                FROM quotes q
                LEFT JOIN books b ON q.book_id = b.id
                WHERE q.user_id = ?
                ORDER BY q.added_at DESC
                LIMIT ?
                """,
                (user_id, limit)
            )
        return c.fetchall()


def delete_quote(quote_id: int):
    """Удалить цитату"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute("DELETE FROM quotes WHERE id = ?", (quote_id,))
        conn.commit()


# ==================== ЧЕЛЛЕНДЖИ ====================

def set_challenge(user_id: int, year: int, goal: int):
    """Установить или обновить челлендж на год"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute(
            """
            INSERT INTO challenges (user_id, year, goal, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, year)
            DO UPDATE SET goal = ?
            """,
            (user_id, year, goal, datetime.utcnow().isoformat(), goal)
        )
        conn.commit()


def get_challenge(user_id: int, year: int) -> Optional[tuple]:
    """Получить челлендж пользователя на год"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute(
            "SELECT goal FROM challenges WHERE user_id = ? AND year = ?",
            (user_id, year)
        )
        return c.fetchone()


def get_challenge_progress(user_id: int, year: int) -> int:
    """Сколько книг прочитано за год"""
    with get_connection() as conn:
        c = conn.cursor()
        c.execute(
            """
            SELECT COUNT(*) FROM books 
            WHERE user_id = ? AND status = 'finished' 
            AND finished_at LIKE ?
            """,
            (user_id, f"{year}%")
        )
        return c.fetchone()[0]

def get_user_stats(user_id: int) -> dict:
    """Полная статистика пользователя"""
    with get_connection() as conn:
        c = conn.cursor()

        # Всего книг по статусам
        c.execute(
            """
            SELECT status, COUNT(*) FROM books
            WHERE user_id = ?
            GROUP BY status
            """,
            (user_id,)
        )
        status_counts = dict(c.fetchall())

        # Средний рейтинг
        c.execute(
            """
            SELECT AVG(rating) FROM books
            WHERE user_id = ? AND rating IS NOT NULL
            """,
            (user_id,)
        )
        avg_rating = c.fetchone()[0]

        # Количество цитат
        c.execute("SELECT COUNT(*) FROM quotes WHERE user_id = ?", (user_id,))
        quotes_count = c.fetchone()[0]

        # Топ авторов
        c.execute(
            """
            SELECT author, COUNT(*) as cnt FROM books
            WHERE user_id = ? AND author IS NOT NULL AND status = 'finished'
            GROUP BY author
            ORDER BY cnt DESC
            LIMIT 5
            """,
            (user_id,)
        )
        top_authors = c.fetchall()

        # Книги за текущий год
        current_year = datetime.now().year
        c.execute(
            """
            SELECT COUNT(*) FROM books
            WHERE user_id = ? AND status = 'finished' AND finished_at LIKE ?
            """,
            (user_id, f"{current_year}%")
        )
        books_this_year = c.fetchone()[0]

        return {
            "reading": status_counts.get("reading", 0),
            "finished": status_counts.get("finished", 0),
            "wishlist": status_counts.get("wishlist", 0),
            "avg_rating": round(avg_rating, 1) if avg_rating else 0,
            "quotes_count": quotes_count,
            "top_authors": top_authors,
            "books_this_year": books_this_year
        }


def get_all_user_books(user_id: int) -> list:
    with get_connection() as conn:
        c = conn.cursor()
        c.execute(
            """
            SELECT title, author, rating, status FROM books
            WHERE user_id = ?
            ORDER BY rating DESC NULLS LAST
            """,
            (user_id,)
        )
        return c.fetchall()