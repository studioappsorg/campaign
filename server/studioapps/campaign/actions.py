"""What StudioHub's automations can ask Campaign to do (contract 2, design §6), and the
`subscriber.unsubscribed` event they can start from.

Each action goes through the same code as Campaign's own API (contacts, list members,
suppressions, the branded one-to-one mail), so an automation can't do anything a script with an
API key couldn't. Called once per Idempotency-Key (hubactions.py).

- `list.subscribe`: add someone to a list, making the contact if they're new. Consent is
  recorded as coming from the automation. Someone who unsubscribed from that list is never
  added back (`status: "skipped_unsubscribed"`).
- `contact.suppress`: stop all email to an address, as Suppressions does.
- `notification.send`: one email in the account's brand, sent with its sending settings.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any

from .errors import ProblemError
from .hubactions import author, missing
from .repositories import contacts, lists, suppressions
from .schemas import ConsentIn, normalise_email

_EMAIL = {"type": "string", "format": "email", "maxLength": 320}


_PAGE = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "after": {"type": "string", "maxLength": 100},
        "limit": {"type": "integer", "minimum": 1, "maximum": 500},
    },
}
_LINKS = {
    "type": "object",
    "required": ["links"],
    "additionalProperties": False,
    "properties": {
        "links": {
            "type": "array",
            "maxItems": 500,
            "items": {
                "type": "object",
                "required": ["email", "contact_id"],
                "properties": {"email": _EMAIL, "contact_id": {"type": "string", "maxLength": 40}},
            },
        }
    },
}

MANIFEST_ACTIONS: list[dict[str, Any]] = [
    {
        "id": "list.subscribe",
        "name": "Add to a list",
        "input": {
            "type": "object",
            "required": ["list_id", "email"],
            "additionalProperties": False,
            "properties": {
                "list_id": {"type": "string", "minLength": 1, "maxLength": 60},
                "email": _EMAIL,
                "name": {"type": "string", "maxLength": 200},
                "first_name": {"type": "string", "maxLength": 100},
                "last_name": {"type": "string", "maxLength": 100},
                "consent_source": {"type": "string", "maxLength": 200},
                "tags": {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 50}},
            },
        },
        "returns": ["subscriber_id", "contact_id", "email", "list_id", "status", "created"],
    },
    {
        "id": "contact.suppress",
        "name": "Stop all email to someone",
        "input": {
            "type": "object",
            "required": ["email"],
            "additionalProperties": False,
            "properties": {"email": _EMAIL, "reason": {"type": "string", "maxLength": 200}},
        },
        "returns": ["email", "suppressed", "created"],
    },
    {
        "id": "notification.send",
        "name": "Send an email in your brand",
        "input": {
            "type": "object",
            "required": ["to", "subject", "text"],
            "additionalProperties": False,
            "properties": {
                "to": _EMAIL,
                "subject": {"type": "string", "minLength": 1, "maxLength": 300},
                "text": {"type": "string", "minLength": 1, "maxLength": 50_000},
                "reply_to": _EMAIL,
            },
        },
        "returns": ["id", "status"],
    },
    # StudioHub's "Bring in existing contacts" (F10): everyone Campaign knows, in the shared shape.
    {"id": "people.list", "name": "List people", "input": _PAGE, "returns": ["people", "next"]},
    {"id": "people.link", "name": "Keep people's Contact ids", "input": _LINKS, "returns": ["linked"]},
]

UNSUBSCRIBED_EXAMPLE: dict[str, Any] = {
    "contact_id": "con_01JEXAMPLE0000000000000000",
    "email": "sam@example.com",
    "first_name": "Sam",
    "last_name": "Lee",
    "name": "Sam Lee",
    "lists": [{"id": "lst_01JEXAMPLE0000000000000000", "name": "Newsletter"}],
    "list_ids": ["lst_01JEXAMPLE0000000000000000"],
    "source": "Unsubscribe link",
}


def _by() -> str:
    """ "By automation: Welcome", for consent records and suppressions."""
    said = author() or "by automation"
    return said[:1].upper() + said[1:]


def _text(given: dict[str, Any], name: str, limit: int = 200) -> str:
    value = given.get(name)
    return str(value).strip()[:limit] if value is not None else ""


def _email(given: dict[str, Any], name: str) -> str:
    email = normalise_email(_text(given, name, 320))
    if "@" not in email:
        raise ProblemError(422, "bad-input", f"{name} isn't an email address")
    return email


def list_subscribe(conn: sqlite3.Connection, given: dict[str, Any]) -> dict[str, Any]:
    list_id = _text(given, "list_id", 60)
    if lists.get(conn, list_id) is None:
        raise missing("list", list_id)
    email = _email(given, "email")
    first, last = _text(given, "first_name", 100), _text(given, "last_name", 100)
    if not (first or last) and _text(given, "name"):
        first, _, last = _text(given, "name").partition(" ")
    contact_id = contacts.id_for_email(conn, email)
    created = contact_id is None
    if contact_id is None:
        contact_id = contacts.create(conn, email=email, first_name=first[:100], last_name=last[:100])
    tags = [str(t)[:50] for t in given.get("tags") or [] if str(t).strip()]
    if tags:
        contacts.add_tags(conn, contact_id, tags)
    source = _text(given, "consent_source") or _by()
    status = lists.subscribe(conn, list_id, contact_id, ConsentIn(source=source[:200]))
    return {
        "subscriber_id": contact_id,
        "contact_id": contact_id,
        "email": email,
        "list_id": list_id,
        "status": status,
        "created": created,
    }


def contact_suppress(conn: sqlite3.Connection, given: dict[str, Any]) -> dict[str, Any]:
    email = _email(given, "email")
    detail = _text(given, "reason") or _by()
    created = suppressions.add(conn, email, "manual", detail[:200])
    return {"email": email, "suppressed": True, "created": created}


def notification_send(conn: sqlite3.Connection, given: dict[str, Any]) -> dict[str, Any]:
    from studioapps.mail import MailError, MailQueue, Message

    from . import transactional
    from .repositories import settings as groups

    sender = groups.get_group(conn, "sender", groups.Sender)
    try:
        message = Message(
            to=_email(given, "to"),
            subject=_text(given, "subject", 300),
            text=str(given.get("text") or ""),
            reply_to=_email(given, "reply_to") if given.get("reply_to") else str(sender.reply_to or ""),
            from_email=str(sender.from_email or ""),
            from_name=sender.from_name or "",
        )
        mail_id = MailQueue(conn).add(transactional.branded(conn, message))
    except (MailError, TypeError, ValueError) as exc:
        raise ProblemError(422, "bad-message", f"That email can't be sent: {exc}") from exc
    return {"id": mail_id, "status": "waiting"}


def people_list(conn: sqlite3.Connection, given: dict[str, Any]) -> dict[str, Any]:
    """A page of contacts, by email, in the shared Person shape (StudioHub design §4.4)."""
    after = _text(given, "after", 320)
    limit = max(1, min(int(given.get("limit") or 200), 500))
    rows = conn.execute(
        "SELECT email, first_name, last_name, hub_contact_id FROM contacts WHERE email > ?"
        " ORDER BY email LIMIT ?",
        (after, limit + 1),
    ).fetchall()
    people = [
        {
            "email": r["email"],
            "name": f"{r['first_name']} {r['last_name']}".strip(),
            **({"contact_id": r["hub_contact_id"]} if r["hub_contact_id"] else {}),
        }
        for r in rows[:limit]
    ]
    return {"people": people, "next": rows[limit - 1]["email"] if len(rows) > limit else None}


def people_link(conn: sqlite3.Connection, given: dict[str, Any]) -> dict[str, Any]:
    linked = 0
    for link in given.get("links") or []:
        email = normalise_email(str(link.get("email") or ""))
        contact_id = str(link.get("contact_id") or "")[:40]
        if email and contact_id:
            linked += conn.execute(
                "UPDATE contacts SET hub_contact_id = ? WHERE email = ?", (contact_id, email)
            ).rowcount
    return {"linked": linked}


ACTIONS: dict[str, Callable[[sqlite3.Connection, dict[str, Any]], dict[str, Any]]] = {
    "list.subscribe": list_subscribe,
    "contact.suppress": contact_suppress,
    "notification.send": notification_send,
    "people.list": people_list,
    "people.link": people_link,
}


# ---------------------------------------------------------------------------- the event


def unsubscribed_data(
    conn: sqlite3.Connection, contact_id: str, list_ids: list[str], source: str
) -> dict[str, Any] | None:
    """`subscriber.unsubscribed`: who, from which lists, and how."""
    contact = contacts.get(conn, contact_id)
    if contact is None or not list_ids:
        return None
    named = [{"id": i, "name": (lists.get(conn, i) or {}).get("name", "")} for i in list_ids]
    name = " ".join(p for p in (contact.get("first_name", ""), contact.get("last_name", "")) if p)
    return {
        "contact_id": contact_id,
        "email": contact["email"],
        "first_name": contact.get("first_name", ""),
        "last_name": contact.get("last_name", ""),
        "name": name,
        "lists": named,
        "list_ids": list_ids,
        "source": source,
    }


def tell_hub_unsubscribed(
    settings: Any, account_id: str | None, data: dict[str, Any] | None, stamp: str
) -> None:
    """After the change is saved. The id is stable, so sending it twice is harmless."""
    if data is None or not account_id:
        return
    from . import hubevents

    hubevents.emit(
        settings, account_id, "subscriber.unsubscribed",
        f"unsubscribed-{data['contact_id']}-{stamp}", data, link=f"/contacts/{data['contact_id']}",
    )  # fmt: skip
