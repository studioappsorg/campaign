"""Finding things in Campaign: campaigns by name or subject, lists by name, contacts (subscribers)
by email or name. StudioHub's search everywhere asks through `/_studio/.../search` (contract 2,
design §7.4); Campaign's contact search box uses the same contact match (contacts.page).
Everyone with access to Campaign sees the same: its roles differ only in who changes settings.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from .repositories import contacts


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


STATUS = {
    "draft": "Draft", "scheduled": "Scheduled", "sending": "Sending", "paused": "Paused", "sent": "Sent",
    "cancelled": "Cancelled",
}  # fmt: skip
CAMPAIGNS = (
    "SELECT id, name, subject, status, sent_at, scheduled_at FROM campaigns"
    " WHERE lower(name) LIKE ? ESCAPE '\\' OR lower(subject) LIKE ? ESCAPE '\\'"
    " ORDER BY updated_at DESC LIMIT ?"
)
LISTS = (
    "SELECT l.id, l.name,"
    " (SELECT COUNT(*) FROM list_members m WHERE m.list_id = l.id AND m.status = 'subscribed') AS n"
    " FROM lists l WHERE lower(l.name) LIKE ? ESCAPE '\\' ORDER BY l.name LIMIT ?"
)


def _joined(*parts: object) -> str:
    return " · ".join(str(p) for p in parts if p)


def find(conn: sqlite3.Connection, q: str, limit: int = 8) -> list[dict[str, Any]]:
    """Campaigns, then lists, then subscribers matching `q`."""
    q = q.strip()
    if not q:
        return []
    like = _like(q.lower())
    found: list[dict[str, Any]] = []
    for row in conn.execute(CAMPAIGNS, (like, like, limit)).fetchall():
        when = (row["sent_at"] or row["scheduled_at"] or "")[:10]
        sent = row["status"] == "sent"
        found.append(
            {
                "type": "campaign",
                "title": row["name"],
                "subtitle": _joined(STATUS.get(row["status"], row["status"]), when, row["subject"]),
                "link": f"/campaigns/{row['id']}/report" if sent else f"/campaigns/{row['id']}",
            }
        )
    for row in conn.execute(LISTS, (like, limit)).fetchall():
        found.append(
            {
                "type": "list",
                "title": row["name"],
                "subtitle": f"{row['n']} subscribed",
                "link": f"/lists/{row['id']}",
            }
        )
    for row in contacts.page(conn, after=None, limit=limit, search=q)[:limit]:
        name = " ".join(p for p in (row["first_name"], row["last_name"]) if p)
        state = "Not sent to: on the do-not-send list" if row.get("suppressed") else ""
        found.append(
            {"type": "subscriber", "title": row["email"], "subtitle": _joined(name, state) or "Contact",
             "link": f"/contacts/{row['id']}"}
        )  # fmt: skip
    return found[:limit]
