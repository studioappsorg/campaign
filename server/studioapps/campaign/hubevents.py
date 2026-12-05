"""Telling StudioHub what happened, for its activity feed (contract 2 events, StudioHub design
§4.3). Behind the hub only, sent from a background thread after the change is saved. Each event
has a stable id, so sending one twice is harmless: the hub keeps it once."""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from .config import Settings

log = logging.getLogger("studioapps.campaign")

Sender = Callable[[Settings, dict[str, Any]], None]


def _post(settings: Settings, body: dict[str, Any]) -> None:
    from .hub import SLUG

    request = urllib.request.Request(
        f"{settings.hub_url}/_hub/api/apps/{SLUG}/events",
        data=json.dumps(body).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {settings.app_credential}"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:  # the hub's internal address
        response.read()


send: Sender = _post
"""Replaced in tests."""


def emit(settings: Settings, account_id: str, event_type: str, event_id: str, data: dict[str, Any],
         link: str = "") -> None:  # fmt: skip
    """Report an event for an account, once its change is saved. `link` is inside Campaign."""
    if not (settings.hub and settings.hub_url and settings.app_credential):
        return
    from .hub import known_name

    try:
        username = known_name(settings, account_id)
    except Exception:
        return
    body = {
        "id": event_id,
        "type": event_type,
        "account": username,
        "occurred_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "data": data,
        "link": f"{settings.base_path}{link}" if link else None,
    }

    def deliver() -> None:
        for attempt in range(3):
            try:
                send(settings, body)
                return
            except Exception as exc:
                if attempt == 2:
                    log.info("Couldn't tell StudioHub about %s: %s", event_type, exc)
                time.sleep(2 * (attempt + 1))

    threading.Thread(target=deliver, name="campaign-hub-event", daemon=True).start()
