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
    edited      INTEGER NOT NULL DEFAULT 0, -- admin qo'lda o'zgartirgan bo'lsa 1
    UNIQUE (staff_id, day)
);
CREATE TABLE IF NOT EXISTS edits (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id    INTEGER,
    staff_name  TEXT,
    day         TEXT NOT NULL,
    action      TEXT NOT NULL,             -- keldi | ketdi | qo'shildi | o'chirildi
    old_value   TEXT,
    new_value   TEXT,
    admin_id    INTEGER,
    admin_name  TEXT,
    at          TEXT NOT NULL              -- 'YYYY-MM-DD HH:MM' (Toshkent vaqti)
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
        # Eski bazani yangilash: 'edited' ustuni oldingi versiyada yo'q edi
        cols = {r["name"] for r in c.execute("PRAGMA table_info(attendance)").fetchall()}
        if "edited" not in cols:
            c.execute("ALTER TABLE attendance ADD COLUMN edited INTEGER NOT NULL DEFAULT 0")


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


def delete_faces(staff_id: int) -> None:
    with tx() as c:
        c.execute("DELETE FROM faces WHERE staff_id=?", (staff_id,))


# ---------- Yo'qlama ----------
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
            c.execute(f"UPDATE attendance SET {field}=?, edited=1 WHERE id=?", (time_, row["id"]))
        else:
            c.execute(
                f"INSERT INTO attendance(staff_id, day, {field}, edited) VALUES (?,?,?,1)",
                (staff_id, day, time_),
            )


def admin_add_day(staff_id: int, day: str, in_time: str, out_time: str | None) -> None:
    with tx() as c:
        c.execute(
            "INSERT INTO attendance(staff_id, day, in_time, out_time, edited) VALUES (?,?,?,?,1)",
            (staff_id, day, in_time, out_time),
        )


def admin_delete_day(staff_id: int, day: str) -> None:
    with tx() as c:
        c.execute("DELETE FROM attendance WHERE staff_id=? AND day=?", (staff_id, day))


def log_edit(staff_id: int, staff_name: str, day: str, action: str, old: str | None, new: str | None,
             admin_id: int, admin_name: str, at: str) -> None:
    with tx() as c:
        c.execute(
            """INSERT INTO edits(staff_id, staff_name, day, action, old_value, new_value, admin_id, admin_name, at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (staff_id, staff_name, day, action, old, new, admin_id, admin_name, at),
        )


def month_edits(prefix: str) -> list[sqlite3.Row]:
    with tx() as c:
        return c.execute("SELECT * FROM edits WHERE day LIKE ? ORDER BY at", (prefix + "-%",)).fetchall()
