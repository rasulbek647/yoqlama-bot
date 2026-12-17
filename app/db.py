"""SQLite baza. Xodimlar soni kichik bo'lgani uchun oddiy sqlite3 yetarli."""
import json
import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS branches (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name    TEXT NOT NULL,
    lat     REAL NOT NULL,
    lon     REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS staff (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id       INTEGER NOT NULL UNIQUE,
    full_name   TEXT NOT NULL,
    phone       TEXT,
    status      TEXT NOT NULL DEFAULT 'pending',  -- pending | active | blocked
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS faces (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id    INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
    descriptor  TEXT NOT NULL              -- 128 ta son, JSON
);
CREATE TABLE IF NOT EXISTS attendance (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id    INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
    day         TEXT NOT NULL,             -- 'YYYY-MM-DD'
    in_time     TEXT,                      -- 'HH:MM:SS'
    in_branch   INTEGER,
    in_dist     INTEGER,
    out_time    TEXT,
    out_branch  INTEGER,
    out_dist    INTEGER,
    UNIQUE (staff_id, day)
);
CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT
);
CREATE TABLE IF NOT EXISTS admins (
    tg_id       INTEGER PRIMARY KEY,
    name        TEXT,
    is_admin    INTEGER NOT NULL DEFAULT 1,  -- 0: faqat ruxsat yozuvi (ADMIN_IDS dagi admin uchun)
    can_edit    INTEGER NOT NULL DEFAULT 0,  -- vaqtni tahrirlash ruxsati
    added_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def tx():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init() -> None:
    with tx() as c:
        c.executescript(SCHEMA)
        # Oldingi versiyadan qolgan tahrir izlarini tozalash
        c.execute("DROP TABLE IF EXISTS edits")
        cols = {r["name"] for r in c.execute("PRAGMA table_info(attendance)").fetchall()}
        if "edited" in cols:
            c.execute("UPDATE attendance SET edited=0")


# ---------- Filiallar ----------
def add_branch(name: str, lat: float, lon: float) -> int:
    with tx() as c:
        return c.execute("INSERT INTO branches(name, lat, lon) VALUES (?,?,?)", (name, lat, lon)).lastrowid


def list_branches() -> list[sqlite3.Row]:
    with tx() as c:
        return c.execute("SELECT * FROM branches ORDER BY id").fetchall()


def get_branch(branch_id: int) -> sqlite3.Row | None:
    with tx() as c:
        return c.execute("SELECT * FROM branches WHERE id=?", (branch_id,)).fetchone()


def delete_branch(branch_id: int) -> None:
    with tx() as c:
        c.execute("DELETE FROM branches WHERE id=?", (branch_id,))


# ---------- Xodimlar ----------
def get_staff_by_tg(tg_id: int) -> sqlite3.Row | None:
    with tx() as c:
        return c.execute("SELECT * FROM staff WHERE tg_id=?", (tg_id,)).fetchone()


def get_staff(staff_id: int) -> sqlite3.Row | None:
    with tx() as c:
        return c.execute("SELECT * FROM staff WHERE id=?", (staff_id,)).fetchone()


def create_staff(tg_id: int, full_name: str, phone: str | None) -> int:
    with tx() as c:
        row = c.execute("SELECT id FROM staff WHERE tg_id=?", (tg_id,)).fetchone()
        if row:
            c.execute("UPDATE staff SET full_name=?, phone=? WHERE id=?", (full_name, phone, row["id"]))
            return row["id"]
        return c.execute(
            "INSERT INTO staff(tg_id, full_name, phone) VALUES (?,?,?)", (tg_id, full_name, phone)
        ).lastrowid


def set_status(staff_id: int, status: str) -> None:
    with tx() as c:
        c.execute("UPDATE staff SET status=? WHERE id=?", (status, staff_id))


def set_name(staff_id: int, full_name: str) -> None:
    with tx() as c:
        c.execute("UPDATE staff SET full_name=? WHERE id=?", (full_name, staff_id))


def list_staff(status: str | None = None) -> list[sqlite3.Row]:
    with tx() as c:
        if status:
            return c.execute("SELECT * FROM staff WHERE status=? ORDER BY full_name", (status,)).fetchall()
        return c.execute("SELECT * FROM staff ORDER BY full_name").fetchall()


def delete_staff(staff_id: int) -> None:
    with tx() as c:
        c.execute("DELETE FROM staff WHERE id=?", (staff_id,))


# ---------- Yuzlar ----------
def replace_faces(staff_id: int, descriptors: list[list[float]]) -> None:
    with tx() as c:
        c.execute("DELETE FROM faces WHERE staff_id=?", (staff_id,))
        c.executemany(
            "INSERT INTO faces(staff_id, descriptor) VALUES (?,?)",
            [(staff_id, json.dumps(d)) for d in descriptors],
        )


def get_faces(staff_id: int) -> list[list[float]]:
    with tx() as c:
        rows = c.execute("SELECT descriptor FROM faces WHERE staff_id=?", (staff_id,)).fetchall()
    return [json.loads(r["descriptor"]) for r in rows]


def learn_face(staff_id: int, descriptor: list[float], keep_first: int = 4, cap: int = 10) -> None:
    """Muvaffaqiyatli belgilashdagi yuz izini qo'shadi — vaqt o'tib (yorug'lik, soch, ko'zoynak)
    tanish yaxshilanadi. Ro'yxatdan o'tishdagi birinchi izlar doim saqlanadi, qolganlari
    eng eskisidan boshlab almashadi."""
    with tx() as c:
        c.execute("INSERT INTO faces(staff_id, descriptor) VALUES (?,?)", (staff_id, json.dumps(descriptor)))
        ids = [r["id"] for r in c.execute("SELECT id FROM faces WHERE staff_id=? ORDER BY id", (staff_id,))]
        if len(ids) > cap:
            extra = ids[keep_first:][: len(ids) - cap]
            c.executemany("DELETE FROM faces WHERE id=?", [(i,) for i in extra])


def delete_faces(staff_id: int) -> None:
    with tx() as c:
        c.execute("DELETE FROM faces WHERE staff_id=?", (staff_id,))


# ---------- Yo'qlama ----------
def last_days(staff_id: int, limit: int = 7) -> list[sqlite3.Row]:
    with tx() as c:
        return c.execute(
            "SELECT day, in_time, out_time FROM attendance WHERE staff_id=? ORDER BY day DESC LIMIT ?",
            (staff_id, limit),
        ).fetchall()


def get_attendance(staff_id: int, day: str) -> sqlite3.Row | None:
    with tx() as c:
        return c.execute("SELECT * FROM attendance WHERE staff_id=? AND day=?", (staff_id, day)).fetchone()


def mark_in(staff_id: int, day: str, time_: str, branch_id: int, dist: int) -> None:
    with tx() as c:
        c.execute(
            "INSERT INTO attendance(staff_id, day, in_time, in_branch, in_dist) VALUES (?,?,?,?,?)",
            (staff_id, day, time_, branch_id, dist),
        )


def mark_out(staff_id: int, day: str, time_: str, branch_id: int, dist: int) -> None:
    with tx() as c:
        c.execute(
            "UPDATE attendance SET out_time=?, out_branch=?, out_dist=? WHERE staff_id=? AND day=?",
            (time_, branch_id, dist, staff_id, day),
        )


def day_records(day: str) -> list[sqlite3.Row]:
    with tx() as c:
        return c.execute(
            """SELECT a.*, s.full_name, b.name AS branch_name
               FROM attendance a JOIN staff s ON s.id=a.staff_id
               LEFT JOIN branches b ON b.id=a.in_branch
               WHERE a.day=? ORDER BY a.in_time""",
            (day,),
        ).fetchall()


def export_records(date_from: str, date_to: str) -> list[sqlite3.Row]:
    with tx() as c:
        return c.execute(
            """SELECT a.day, a.in_time, a.out_time, s.tg_id, s.phone, s.full_name, b.name AS branch_name
               FROM attendance a JOIN staff s ON s.id=a.staff_id
               LEFT JOIN branches b ON b.id=a.in_branch
               WHERE a.day BETWEEN ? AND ? AND a.in_time IS NOT NULL
               ORDER BY a.day, s.full_name""",
            (date_from, date_to),
        ).fetchall()


def month_records(prefix: str) -> list[sqlite3.Row]:
    """prefix: 'YYYY-MM'"""
    with tx() as c:
        return c.execute(
            """SELECT a.*, b.name AS branch_name FROM attendance a
               LEFT JOIN branches b ON b.id=a.in_branch
               WHERE a.day LIKE ? ORDER BY a.day""",
            (prefix + "-%",),
        ).fetchall()


# ---------- Admin tahriri ----------
def recent_records(staff_id: int, days: list[str]) -> dict[str, sqlite3.Row]:
    if not days:
        return {}
    with tx() as c:
        rows = c.execute(
            f"SELECT * FROM attendance WHERE staff_id=? AND day IN ({','.join('?' * len(days))})",
            (staff_id, *days),
        ).fetchall()
    return {r["day"]: r for r in rows}


def admin_set_time(staff_id: int, day: str, field: str, time_: str) -> None:
    """field: 'in_time' yoki 'out_time'. Yozuv bo'lmasa yaratadi."""
    assert field in ("in_time", "out_time")
    with tx() as c:
        row = c.execute("SELECT id FROM attendance WHERE staff_id=? AND day=?", (staff_id, day)).fetchone()
        if row:
            c.execute(f"UPDATE attendance SET {field}=? WHERE id=?", (time_, row["id"]))
        else:
            c.execute(
                f"INSERT INTO attendance(staff_id, day, {field}) VALUES (?,?,?)",
                (staff_id, day, time_),
            )


def admin_add_day(staff_id: int, day: str, in_time: str, out_time: str | None) -> None:
    with tx() as c:
        c.execute(
            "INSERT INTO attendance(staff_id, day, in_time, out_time) VALUES (?,?,?,?)",
            (staff_id, day, in_time, out_time),
        )


def admin_clear_out(staff_id: int, day: str) -> None:
    """Ketdi vaqtini olib tashlaydi — xodim yana «ishda» bo'lib ko'rinadi."""
    with tx() as c:
        c.execute("UPDATE attendance SET out_time=NULL, out_branch=NULL, out_dist=NULL WHERE staff_id=? AND day=?",
                  (staff_id, day))


def admin_delete_day(staff_id: int, day: str) -> None:
    with tx() as c:
        c.execute("DELETE FROM attendance WHERE staff_id=? AND day=?", (staff_id, day))


# ---------- Bot orqali qo'shilgan adminlar ----------
def list_admins() -> list[sqlite3.Row]:
    with tx() as c:
        return c.execute("SELECT * FROM admins WHERE is_admin=1 ORDER BY added_at").fetchall()


def get_admin(tg_id: int) -> sqlite3.Row | None:
    with tx() as c:
        return c.execute("SELECT * FROM admins WHERE tg_id=?", (tg_id,)).fetchone()


def is_db_admin(tg_id: int) -> bool:
    row = get_admin(tg_id)
    return bool(row and row["is_admin"])


def add_admin(tg_id: int, name: str) -> None:
    with tx() as c:
        c.execute(
            """INSERT INTO admins(tg_id, name, is_admin) VALUES (?,?,1)
               ON CONFLICT(tg_id) DO UPDATE SET name=excluded.name, is_admin=1""",
            (tg_id, name),
        )


def remove_admin(tg_id: int) -> None:
    with tx() as c:
        c.execute("DELETE FROM admins WHERE tg_id=?", (tg_id,))


def admin_can_edit(tg_id: int) -> bool:
    row = get_admin(tg_id)
    return bool(row and row["can_edit"])


def set_admin_can_edit(tg_id: int, name: str, value: bool, is_admin_row: bool) -> None:
    with tx() as c:
        c.execute(
            """INSERT INTO admins(tg_id, name, is_admin, can_edit) VALUES (?,?,?,?)
               ON CONFLICT(tg_id) DO UPDATE SET can_edit=excluded.can_edit""",
            (tg_id, name, 1 if is_admin_row else 0, 1 if value else 0),
        )


# ---------- Sozlamalar ----------
def get_setting(key: str, default: str = "") -> str:
    with tx() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row and row["value"] is not None else default


def set_setting(key: str, value: str) -> None:
    with tx() as c:
        c.execute("INSERT INTO settings(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, value))
