from pathlib import Path
import sqlite3
from typing import Any


class Database:
    def __init__(self, db_path: str, migrations_dir: str = "migrations") -> None:
        self.db_path = db_path
        self.migrations_dir = Path(migrations_dir)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self.apply_migrations()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    version TEXT NOT NULL UNIQUE,
                    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    full_name TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS consultation_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    username TEXT,
                    full_name TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS applications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    username TEXT,
                    student_name TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    age_or_grade TEXT NOT NULL,
                    preferred_time TEXT NOT NULL,
                    courses TEXT NOT NULL,
                    course_count INTEGER NOT NULL DEFAULT 1,
                    price_uzs INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'new',
                    admin_note TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.commit()

    def _get_applied_versions(self, conn: sqlite3.Connection) -> set[str]:
        rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
        return {str(row["version"]) for row in rows}

    def apply_migrations(self) -> list[str]:
        if not self.migrations_dir.exists():
            return []

        sql_files = sorted(
            [p for p in self.migrations_dir.iterdir() if p.is_file() and p.suffix == ".sql"],
            key=lambda p: p.name,
        )
        applied_now: list[str] = []

        with self._connect() as conn:
            applied_versions = self._get_applied_versions(conn)
            for sql_file in sql_files:
                version = sql_file.name
                if version in applied_versions:
                    continue

                sql_script = sql_file.read_text(encoding="utf-8")
                conn.executescript(sql_script)
                conn.execute(
                    "INSERT INTO schema_migrations (version) VALUES (?)",
                    (version,),
                )
                conn.commit()
                applied_now.append(version)

        return applied_now

    def upsert_user(self, user_id: int, username: str | None, full_name: str | None) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO users (user_id, username, full_name)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    username = excluded.username,
                    full_name = excluded.full_name
                """,
                (user_id, username, full_name),
            )
            conn.commit()

    def get_all_user_ids(self) -> list[int]:
        with self._connect() as conn:
            rows = conn.execute("SELECT user_id FROM users").fetchall()
            return [int(row["user_id"]) for row in rows]

    def create_consultation(
        self,
        user_id: int,
        username: str | None,
        full_name: str,
        phone: str,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO consultation_requests (user_id, username, full_name, phone)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, username, full_name, phone),
            )
            conn.commit()
            row_id = int(cursor.lastrowid)
            row = conn.execute(
                "SELECT * FROM consultation_requests WHERE id = ?",
                (row_id,),
            ).fetchone()
            return dict(row) if row else {
                "id": row_id,
                "user_id": user_id,
                "username": username,
                "full_name": full_name,
                "phone": phone,
            }

    def get_recent_consultations(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM consultation_requests ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def create_application(
        self,
        user_id: int,
        username: str | None,
        student_name: str,
        phone: str,
        age_or_grade: str,
        preferred_time: str,
        courses: list[str],
    ) -> dict[str, Any]:
        count = len(courses)
        if count == 1:
            price = 350_000
        elif count == 2:
            price = 600_000
        else:
            price = 600_000 + (count - 2) * 300_000

        courses_str = ", ".join(courses)
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO applications (
                    user_id, username, student_name, phone,
                    age_or_grade, preferred_time, courses, course_count, price_uzs, status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new')
                """,
                (
                    user_id,
                    username,
                    student_name,
                    phone,
                    age_or_grade,
                    preferred_time,
                    courses_str,
                    count,
                    price,
                ),
            )
            conn.commit()
            app_id = int(cursor.lastrowid)
            return self.get_application(app_id)  # type: ignore[return-value]

    def get_application(self, app_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
            return dict(row) if row else None

    def get_recent_applications(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM applications ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def update_status(
        self,
        app_id: int,
        status: str,
        admin_note: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            if admin_note is not None:
                conn.execute(
                    "UPDATE applications SET status = ?, admin_note = ? WHERE id = ?",
                    (status, admin_note, app_id),
                )
            else:
                conn.execute(
                    "UPDATE applications SET status = ? WHERE id = ?",
                    (status, app_id),
                )
            conn.commit()
            return self.get_application(app_id)

    def get_stats(self) -> dict[str, int]:
        with self._connect() as conn:
            total_users = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
            total_apps = conn.execute("SELECT COUNT(*) AS c FROM applications").fetchone()["c"]
            new_apps = conn.execute(
                "SELECT COUNT(*) AS c FROM applications WHERE status = 'new'"
            ).fetchone()["c"]
            approved_apps = conn.execute(
                "SELECT COUNT(*) AS c FROM applications WHERE status = 'approved'"
            ).fetchone()["c"]
            return {
                "users": int(total_users),
                "apps": int(total_apps),
                "new_apps": int(new_apps),
                "approved_apps": int(approved_apps),
            }
