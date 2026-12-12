"""The Demo module's sample business (StudioHub README, "Demo accounts").

StudioHub's Demo module sends Campaign a document of lists, contacts and campaigns (format 1,
studioappsorg/demo docs/formats/mail.md). `load` writes it straight into the account's database,
as if the studio had been sending for months: sent campaigns keep their rendered snapshot, a sent
job per recipient and their delivery, bounce and complaint events. Nothing is sent and nothing is
passed on to the hub or other apps.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

from .config import Place, Settings
from .document import Document, check_sections
from .ids import new_id
from .schemas import normalise_email, normalise_tag
from .sections import load as load_library
from .worker import build_snapshot

FORMAT = 1

DATA_TABLES = (
    # Children before parents. The account's settings stay.
    "events", "send_jobs", "campaign_tags", "campaign_lists", "campaigns", "consent_events",
    "list_members", "lists", "contact_tags", "suppressions", "contacts", "idempotency_keys",
    "mail_queue", "hub_actions",
)  # fmt: skip
STATUSES = {"draft", "scheduled", "sent"}


class DemoError(ValueError):
    """The document isn't one Campaign can load."""


def is_empty(conn: sqlite3.Connection) -> bool:
    return all(
        conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is None
        for table in ("contacts", "lists", "campaigns")
    )


def clear(conn: sqlite3.Connection) -> None:
    """Everything the account has made, ready for the sample business again."""
    for table in DATA_TABLES:
        conn.execute(f"DELETE FROM {table}")


def _moment(value: Any) -> str | None:
    """A format moment (UTC, with a Z) as Campaign stores it."""
    if value in (None, ""):
        return None
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise DemoError(f"{value!r} has no time zone")
    return parsed.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _required(value: Any) -> str:
    moment = _moment(value)
    if moment is None:
        raise DemoError("A moment is missing")
    return moment


def load(conn: sqlite3.Connection, app: Settings, where: Place, body: dict[str, Any]) -> dict[str, Any]:
    """Write the document's records. The caller holds the transaction and has checked the account is empty."""
    if body.get("format") != FORMAT:
        raise DemoError(f"Campaign loads format {FORMAT}, not {body.get('format')!r}")
    records = body.get("records") or {}
    library = load_library(app.sections_dir)
    ids: dict[str, str] = {}

    # Campaign ids first: an unsubscribe names the campaign it came from.
    campaign_ids = {c["key"]: new_id("campaign") for c in records.get("campaigns", [])}
    lists: dict[str, str] = {}
    for item in records.get("lists", []):
        list_id = new_id("list")
        stamp = _required(item.get("created_at") or "2020-01-01T00:00:00Z")
        conn.execute(
            "INSERT INTO lists (id, name, description, double_opt_in, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                list_id,
                item["name"],
                item.get("description", ""),
                int(bool(item.get("double_opt_in"))),
                stamp,
                stamp,
            ),
        )
        lists[item["key"]] = ids[item["key"]] = list_id

    contacts: dict[str, str] = {}
    emails: dict[str, str] = {}
    for item in records.get("contacts", []):
        contact_id = new_id("contact")
        email = normalise_email(item["email"])
        created = _required(item["created_at"])
        conn.execute(
            "INSERT INTO contacts (id, email, first_name, last_name, fields, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (contact_id, email, item.get("first_name", ""), item.get("last_name", ""),
             json.dumps(item.get("fields") or {}), created, created),
        )  # fmt: skip
        for tag in {normalise_tag(t) for t in item.get("tags", [])}:
            conn.execute("INSERT INTO contact_tags (contact_id, tag) VALUES (?, ?)", (contact_id, tag))
        for m in item.get("lists", []):
            list_id = lists[m["list"]]
            status = m["status"]
            if status not in ("pending", "subscribed", "unsubscribed"):
                raise DemoError(f"{status!r} isn't a list status")
            consented = _required(m.get("consented_at") or item["created_at"])
            subscribed = _moment(m.get("subscribed_at"))
            gone = _moment(m.get("unsubscribed_at"))
            if status == "unsubscribed" and gone is None:
                raise DemoError(f"{item['key']} unsubscribed without a moment")
            changed = gone or subscribed or consented
            conn.execute(
                "INSERT INTO list_members (list_id, contact_id, status, subscribed_at, unsubscribed_at,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (list_id, contact_id, status, subscribed, gone, consented, changed),
            )
            source = m.get("source") or "Demo"
            events = [("consent", consented, source)]
            if subscribed and subscribed != consented:
                events.append(("confirm", subscribed, source))
            if gone:
                how = m.get("unsubscribe_source") or "Unsubscribed"
                if m.get("unsubscribe_campaign"):
                    # As the campaign's report counts them: "<how> (<campaign id>)".
                    how += f" ({campaign_ids[m['unsubscribe_campaign']]})"
                events.append(("unsubscribe", gone, how))
            for action, at, said in events:
                conn.execute(
                    "INSERT INTO consent_events (id, contact_id, list_id, action, source, ip, created_at)"
                    " VALUES (?, ?, ?, ?, ?, NULL, ?)",
                    (new_id("consent"), contact_id, list_id, action, said, at),
                )
        contacts[item["key"]] = ids[item["key"]] = contact_id
        emails[item["key"]] = email

    for item in records.get("suppressions", []):
        if item["reason"] not in ("bounce", "complaint", "manual"):
            raise DemoError(f"{item['reason']!r} isn't a suppression reason")
        conn.execute(
            "INSERT INTO suppressions (email, reason, detail, created_at) VALUES (?, ?, ?, ?)",
            (
                normalise_email(item["email"]),
                item["reason"],
                item.get("detail", ""),
                _required(item["created_at"]),
            ),
        )

    sent_emails = 0
    message = 0
    for item in records.get("campaigns", []):
        status = item.get("status", "draft")
        if status not in STATUSES:
            raise DemoError(f"{status!r} isn't a campaign status Demo can load")
        document = Document.model_validate(item["document"])
        check_sections(document, library)
        campaign_id = campaign_ids[item["key"]]
        created = _required(item["created_at"])
        sent_at = _moment(item.get("sent_at"))
        scheduled_at = _moment(item.get("scheduled_at"))
        if status == "sent" and sent_at is None:
            raise DemoError(f"{item['key']} was sent without a moment")
        if status == "scheduled" and scheduled_at is None:
            raise DemoError(f"{item['key']} is scheduled without a moment")
        values = {
            "name": item["name"], "subject": item.get("subject", ""), "preheader": item.get("preheader", ""),
            "from_name": item.get("from_name", ""), "from_email": item.get("from_email", ""),
            "reply_to": item.get("reply_to", ""), "document": document.dump(),
        }  # fmt: skip
        snapshot = (
            json.dumps(build_snapshot(conn, app, values, where.public_base)) if status == "sent" else None
        )
        conn.execute(
            "INSERT INTO campaigns (id, name, subject, preheader, from_name, from_email, reply_to, document,"
            " status, scheduled_at, sent_at, created_at, updated_at, snapshot, started_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (campaign_id, values["name"], values["subject"], values["preheader"], values["from_name"],
             values["from_email"], values["reply_to"], json.dumps(values["document"]), status, scheduled_at,
             sent_at, created, sent_at or created, snapshot, sent_at),
        )  # fmt: skip
        for key in item.get("lists", []):
            conn.execute(
                "INSERT INTO campaign_lists (campaign_id, list_id) VALUES (?, ?)", (campaign_id, lists[key])
            )
        for tag in {normalise_tag(t) for t in item.get("tags", [])}:
            conn.execute("INSERT INTO campaign_tags (campaign_id, tag) VALUES (?, ?)", (campaign_id, tag))
        ids[item["key"]] = campaign_id
        if status != "sent":
            continue

        assert sent_at is not None
        start = datetime.fromisoformat(sent_at.replace("Z", "+00:00"))
        bounced = set(item.get("bounced", []))
        complained = set(item.get("complained", []))
        for n, key in enumerate(item.get("recipients", [])):
            message += 1
            ref = f"demo-{message:06d}"
            went = start + timedelta(seconds=1 + n // 5)  # about five a second
            stamp = _required(went)
            conn.execute(
                "INSERT INTO send_jobs (campaign_id, contact_id, email, status, attempts, next_attempt_at,"
                " claimed_at, provider_message_id, sent_at) VALUES (?, ?, ?, 'sent', 1, ?, ?, ?, ?)",
                (campaign_id, contacts[key], emails[key], sent_at, stamp, ref, stamp),
            )
            kinds = (
                ["bounce"]
                if key in bounced
                else ["delivery", "complaint"]
                if key in complained
                else ["delivery"]
            )
            for i, kind in enumerate(kinds):
                happened = went + (
                    timedelta(minutes=3) if kind == "bounce" else timedelta(seconds=4 + i * 18000)
                )
                conn.execute(
                    "INSERT INTO events (id, type, email, campaign_id, contact_id, provider_message_id,"
                    " detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (new_id("event"), kind, emails[key], campaign_id, contacts[key], ref,
                     "Demo: no email was sent", _required(happened)),
                )  # fmt: skip
            sent_emails += 1

    return {
        "ids": ids,
        "counts": {
            "lists": len(lists),
            "contacts": len(contacts),
            "campaigns": len(records.get("campaigns", [])),
            "emails": sent_emails,
        },
        "warnings": [],
    }
