"""What StudioHub's Home shows from Campaign (StudioHub design §7, contract 2): figures for an
account, and what needs attention. Owners and users see the same: Campaign's roles differ only
in who can change settings."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

STATS: list[dict[str, Any]] = [
    {"id": "sent_month", "label": "Emails sent this month", "format": "number", "link": "/campaigns"},
    {"id": "subscribers", "label": "Subscribers", "format": "number", "link": "/contacts"},
    {"id": "campaigns_month", "label": "Campaigns sent this month", "format": "number", "link": "/campaigns"},
]

BOUNCE_DAYS = 7


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def stats(conn: sqlite3.Connection, at: datetime | None = None) -> dict[str, Any]:
    moment = at or datetime.now(UTC)
    month = _iso(moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0))

    def one(sql: str, *args: object) -> int:
        return int(conn.execute(sql, args).fetchone()[0])

    return {
        "sent_month": one("SELECT COUNT(*) FROM send_jobs WHERE status = 'sent' AND sent_at >= ?", month),
        "subscribers": one(
            "SELECT COUNT(DISTINCT m.contact_id) FROM list_members m JOIN contacts c ON c.id = m.contact_id"
            " WHERE m.status = 'subscribed' AND c.email NOT IN (SELECT email FROM suppressions)"
        ),
        "campaigns_month": one(
            "SELECT COUNT(*) FROM campaigns WHERE status = 'sent' AND sent_at >= ?", month
        ),
    }


def attention(
    conn: sqlite3.Connection, base_path: str = "", at: datetime | None = None
) -> list[dict[str, Any]]:
    moment = at or datetime.now(UTC)
    items: list[dict[str, Any]] = []
    for row in conn.execute(
        "SELECT id, name, last_error FROM campaigns WHERE status = 'paused' ORDER BY updated_at DESC"
    ).fetchall():
        items.append({
            "key": f"paused-{row['id']}", "text": f"Sending {row['name']} has stopped", "count": 1,
            "detail": (row["last_error"] or "")[:200], "level": "urgent",
            "link": f"{base_path}/campaigns/{row['id']}/send",
        })  # fmt: skip
    since = _iso(moment - timedelta(days=BOUNCE_DAYS))
    counts = dict(
        conn.execute(
            "SELECT type, COUNT(*) FROM events WHERE type IN ('bounce', 'complaint') AND created_at >= ?"
            " GROUP BY type",
            (since,),
        ).fetchall()
    )
    if counts.get("complaint"):
        n = counts["complaint"]
        items.append({
            "key": "complaints", "text": f"{n} spam complaint{'s' if n != 1 else ''} this week", "count": n,
            "detail": "Those addresses won't be sent to again.", "level": "urgent",
            "link": f"{base_path}/contacts/suppressed",
        })  # fmt: skip
    if counts.get("bounce"):
        n = counts["bounce"]
        items.append({
            "key": "bounces", "text": f"{n} email{'s' if n != 1 else ''} bounced this week", "count": n,
            "detail": "Those addresses won't be sent to again.", "level": "normal",
            "link": f"{base_path}/contacts/suppressed",
        })  # fmt: skip
    start = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    today = conn.execute(
        "SELECT COUNT(*) FROM campaigns WHERE status = 'scheduled'"
        " AND scheduled_at >= ? AND scheduled_at < ?",
        (_iso(start), _iso(start + timedelta(days=1))),
    ).fetchone()[0]
    if today:
        items.append({
            "key": "scheduled-today", "text": f"{today} campaign{'s' if today != 1 else ''} going out today",
            "count": today, "level": "info", "link": f"{base_path}/campaigns",
        })  # fmt: skip
    return items
