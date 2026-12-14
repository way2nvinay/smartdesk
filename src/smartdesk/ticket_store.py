"""Local map from employee email to ticket numbers.

GitHub Issues cannot search by employee email, so we remember which tickets belong to whom.
"""
import sqlite3
from contextlib import closing
from pathlib import Path

from smartdesk.config import TICKET_DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    email TEXT NOT NULL,
    issue_number INTEGER NOT NULL,
    title TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (email, issue_number)
)"""


def _connect(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute(SCHEMA)
    return conn


def save(email: str, issue_number: int, title: str, db_path: str = TICKET_DB) -> None:
    with closing(_connect(db_path)) as conn, conn:
        conn.execute(
            "INSERT OR IGNORE INTO tickets (email, issue_number, title) VALUES (?, ?, ?)",
            (email.lower(), issue_number, title),
        )


def numbers_for(email: str, db_path: str = TICKET_DB) -> list[int]:
    with closing(_connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT issue_number FROM tickets WHERE email = ? ORDER BY issue_number",
            (email.lower(),),
        ).fetchall()
    return [row[0] for row in rows]
