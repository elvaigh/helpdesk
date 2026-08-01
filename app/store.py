"""Persistance SQLite des tickets et de leur historique de conversation.

Sert de socle commun à tous les canaux (Streamlit, email, portail client) :
un ticket créé depuis n'importe quel canal peut être repris/consulté de la même façon.
"""
import sqlite3
from contextlib import contextmanager

from . import config
from .models import Message, Ticket

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel TEXT NOT NULL,
    user_email TEXT NOT NULL,
    subject TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    level TEXT NOT NULL DEFAULT 'N1',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


@contextmanager
def _conn():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with _conn() as conn:
        conn.executescript(_SCHEMA)


def create_ticket(channel: str, user_email: str, subject: str) -> int:
    with _conn() as conn:
        cur = conn.execute(
            "INSERT INTO tickets (channel, user_email, subject, created_at) VALUES (?, ?, ?, ?)",
            (channel, user_email, subject, Ticket(id=0, channel=channel, user_email=user_email, subject=subject).created_at),
        )
        return cur.lastrowid


def add_message(ticket_id: int, role: str, content: str) -> None:
    with _conn() as conn:
        conn.execute(
            "INSERT INTO messages (ticket_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (ticket_id, role, content, Message(role=role, content=content).created_at),
        )


def update_ticket_status(ticket_id: int, status: str, level: str) -> None:
    with _conn() as conn:
        conn.execute(
            "UPDATE tickets SET status = ?, level = ? WHERE id = ?",
            (status, level, ticket_id),
        )


def get_ticket(ticket_id: int) -> Ticket | None:
    with _conn() as conn:
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if row is None:
            return None
        msg_rows = conn.execute(
            "SELECT role, content, created_at FROM messages WHERE ticket_id = ? ORDER BY id", (ticket_id,)
        ).fetchall()
        ticket = Ticket(
            id=row["id"],
            channel=row["channel"],
            user_email=row["user_email"],
            subject=row["subject"],
            status=row["status"],
            level=row["level"],
            created_at=row["created_at"],
        )
        ticket.messages = [Message(role=m["role"], content=m["content"], created_at=m["created_at"]) for m in msg_rows]
        return ticket


def list_tickets() -> list[Ticket]:
    with _conn() as conn:
        rows = conn.execute("SELECT * FROM tickets ORDER BY id DESC").fetchall()
        return [
            Ticket(
                id=r["id"],
                channel=r["channel"],
                user_email=r["user_email"],
                subject=r["subject"],
                status=r["status"],
                level=r["level"],
                created_at=r["created_at"],
            )
            for r in rows
        ]
