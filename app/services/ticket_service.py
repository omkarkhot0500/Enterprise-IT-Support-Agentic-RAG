from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any
from app.core.config import get_settings

VALID_CATEGORIES = ("Network", "Hardware", "Software", "Account", "Other")
VALID_PRIORITIES = ("Low", "Medium", "High")
VALID_STATUSES = ("Open", "In Progress", "Resolved")

_CATEGORY_MAP = {item.lower(): item for item in VALID_CATEGORIES}
_PRIORITY_MAP = {item.lower(): item for item in VALID_PRIORITIES}
_STATUS_MAP = {item.lower(): item for item in VALID_STATUSES}


def _resolve_db_path(db_path: str | None = None) -> str:
    resolved = db_path or get_settings().audit_db_path
    Path(resolved).parent.mkdir(parents=True, exist_ok=True)
    return resolved


def _connect(db_path: str | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(_resolve_db_path(db_path), timeout=10.0)
    con.row_factory = sqlite3.Row
    return con


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "ticket_id": row["ticket_id"],
        "issue": row["issue"],
        "category": row["category"],
        "priority": row["priority"],
        "description": row["description"],
        "status": row["status"],
        "created_at": row["created_at"],
        "created_by": row["created_by"],
    }


def normalize_category(category: str) -> str:
    cleaned = (category or "").strip().lower()
    if cleaned not in _CATEGORY_MAP:
        raise ValueError(f"Invalid category '{category}'. Must be one of: {', '.join(VALID_CATEGORIES)}")
    return _CATEGORY_MAP[cleaned]


def normalize_priority(priority: str) -> str:
    cleaned = (priority or "").strip().lower()
    if cleaned not in _PRIORITY_MAP:
        raise ValueError(f"Invalid priority '{priority}'. Must be one of: {', '.join(VALID_PRIORITIES)}")
    return _PRIORITY_MAP[cleaned]


def normalize_status(status: str) -> str:
    cleaned = (status or "").strip().lower()
    if cleaned not in _STATUS_MAP:
        raise ValueError(f"Invalid status '{status}'. Must be one of: {', '.join(VALID_STATUSES)}")
    return _STATUS_MAP[cleaned]


def init_tickets_db(db_path: str | None = None) -> None:
    """Create the tickets table in the existing SQLite database if it does not exist."""
    con = _connect(db_path)
    try:
        con.execute(
            """CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id TEXT NOT NULL UNIQUE,
                issue TEXT NOT NULL,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Open',
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL DEFAULT 'AI Agent'
            )"""
        )
        con.commit()
    finally:
        con.close()


def create_ticket(
    issue: str,
    category: str,
    priority: str,
    description: str,
    status: str = "Open",
    created_by: str = "AI Agent",
    db_path: str | None = None,
) -> dict[str, Any]:
    """Validate inputs, generate a unique ticket ID, and persist a new ticket in SQLite."""
    clean_issue = (issue or "").strip()
    clean_description = (description or "").strip()
    clean_created_by = (created_by or "").strip() or "AI Agent"

    if len(clean_issue) < 3:
        raise ValueError("Issue summary must be at least 3 characters long.")
    if len(clean_description) < 3:
        raise ValueError("Ticket description must be at least 3 characters long.")

    canonical_category = normalize_category(category)
    canonical_priority = normalize_priority(priority)
    canonical_status = normalize_status(status)
    created_at = datetime.now(timezone.utc).isoformat()

    init_tickets_db(db_path)
    con = _connect(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        next_num = con.execute("SELECT COALESCE(MAX(id), 0) + 1001 FROM tickets").fetchone()[0]
        ticket_id = f"IT-{next_num}"
        con.execute(
            """INSERT INTO tickets (
                ticket_id, issue, category, priority, description, status, created_at, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                ticket_id,
                clean_issue,
                canonical_category,
                canonical_priority,
                clean_description,
                canonical_status,
                created_at,
                clean_created_by,
            ),
        )
        con.commit()
        row = con.execute(
            """SELECT ticket_id, issue, category, priority, description, status, created_at, created_by
               FROM tickets WHERE ticket_id = ?""",
            (ticket_id,),
        ).fetchone()
        return _row_to_dict(row)
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def get_ticket_by_id(ticket_id: str, db_path: str | None = None) -> dict[str, Any] | None:
    """Fetch a single ticket by its unique ticket_id (case-insensitive)."""
    clean_id = (ticket_id or "").strip()
    if not clean_id:
        return None
    init_tickets_db(db_path)
    con = _connect(db_path)
    try:
        row = con.execute(
            """SELECT ticket_id, issue, category, priority, description, status, created_at, created_by
               FROM tickets WHERE UPPER(ticket_id) = UPPER(?)""",
            (clean_id,),
        ).fetchone()
        return _row_to_dict(row) if row else None
    finally:
        con.close()


def list_tickets(
    status: str | None = None,
    category: str | None = None,
    priority: str | None = None,
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """Return all tickets ordered newest first, with optional status/category/priority filters."""
    clauses = []
    params: list[str] = []
    if status:
        clauses.append("status = ?")
        params.append(normalize_status(status))
    if category:
        clauses.append("category = ?")
        params.append(normalize_category(category))
    if priority:
        clauses.append("priority = ?")
        params.append(normalize_priority(priority))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    init_tickets_db(db_path)
    con = _connect(db_path)
    try:
        rows = con.execute(
            f"""SELECT ticket_id, issue, category, priority, description, status, created_at, created_by
                FROM tickets {where_sql} ORDER BY id DESC""",
            params,
        ).fetchall()
        return [_row_to_dict(row) for row in rows]
    finally:
        con.close()


def update_ticket_status(
    ticket_id: str,
    status: str,
    db_path: str | None = None,
) -> dict[str, Any] | None:
    """Update an existing ticket's status in SQLite and return the updated ticket, or None if not found."""
    clean_id = (ticket_id or "").strip()
    if not clean_id:
        return None
    canonical_status = normalize_status(status)

    init_tickets_db(db_path)
    con = _connect(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute(
            "UPDATE tickets SET status = ? WHERE UPPER(ticket_id) = UPPER(?)",
            (canonical_status, clean_id),
        )
        if cur.rowcount == 0:
            con.rollback()
            return None
        con.commit()
        row = con.execute(
            """SELECT ticket_id, issue, category, priority, description, status, created_at, created_by
               FROM tickets WHERE UPPER(ticket_id) = UPPER(?)""",
            (clean_id,),
        ).fetchone()
        return _row_to_dict(row) if row else None
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
