"""/api/v1/overview: what the panel beside every screen shows: what to do next, and how it's going."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from .. import home
from ..deps import Db, ReadKey

router = APIRouter(prefix="/overview", tags=["Overview"])


@router.get("", summary="What to do next, and how it's going")
def overview(conn: Db, _: ReadKey) -> dict[str, Any]:
    drafts = conn.execute(
        "SELECT id, name FROM campaigns WHERE status = 'draft' ORDER BY updated_at DESC, id LIMIT 3"
    ).fetchall()
    scheduled = conn.execute(
        "SELECT id, name, scheduled_at FROM campaigns WHERE status = 'scheduled'"
        " ORDER BY scheduled_at LIMIT 3"
    ).fetchall()
    lists = conn.execute("SELECT COUNT(*) FROM lists").fetchone()[0]
    return {
        # Going out today is in `scheduled`, with its name and time.
        "attention": [i for i in home.attention(conn) if i["key"] != "scheduled-today"],
        "drafts": [dict(r) for r in drafts],
        "scheduled": [dict(r) for r in scheduled],
        "lists": lists,
        **home.stats(conn),
    }
