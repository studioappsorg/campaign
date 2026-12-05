"""Notifications: one-to-one email other apps send through Campaign (StudioHub-Functional-Design.md
§5.3, §6.7): an invoice from Ledger, a booking reminder from Timekeeper.

Behind StudioHub, an app hands its message to the hub, and when the account uses Campaign the
hub hands it here (`POST /_studio/accounts/{a}/actions/notifications.send`, with an
Idempotency-Key). Campaign wraps it in the account's brand (logo, colours, the business's
name and address in the footer) and queues it. The worker sends it with the account's
sending settings, retrying for about a day.
"""

from __future__ import annotations

import html
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from studioapps.mail import MailError, MailQueue, Message, Sender, SmtpSender, smtp_sender
from studioapps.settings import Sending

from .db import now
from .document import Brand
from .repositories import settings as groups
from .shared import store

ACTION = "notifications.send"


def branded(conn: sqlite3.Connection, message: Message) -> Message:
    """The message with an HTML part in the account's brand. The plain text is kept as it is."""
    brand = groups.get_group(conn, "brand", Brand)
    business = groups.get_group(conn, "business", groups.Business)
    colours = brand.light
    body = message.html or "".join(
        f'<p style="margin:0 0 14px">{html.escape(part).replace(chr(10), "<br>")}</p>'
        for part in message.text.split("\n\n")
    )
    logo = (
        f'<img src="{html.escape(brand.logo, quote=True)}" alt="{html.escape(business.name, quote=True)}"'
        ' style="max-width:180px;max-height:60px;display:block;margin:0 0 20px">'
        if brand.logo
        else f'<p style="margin:0 0 20px;font-weight:700;color:{colours.heading}">'
        f"{html.escape(business.name)}</p>"
    )
    branding = store(conn).get("branding")
    extra = [branding.email_footer] if branding.email_footer else []
    footer = "<br>".join(
        html.escape(line) for line in [*extra, business.name, *business.address.splitlines()] if line
    )
    message.html = (
        f'<!doctype html><html><body style="margin:0;padding:24px;background:{colours.outer}">'
        f'<div style="max-width:{brand.width}px;margin:0 auto;padding:{brand.padding}px;'
        f"background:{colours.background};color:{colours.text};border-radius:{brand.radius}px;"
        f"border-top:4px solid {colours.accent};"
        f'font-family:Helvetica,Arial,sans-serif;font-size:{brand.fontSize}px;line-height:1.5">'
        f"{logo}{body}"
        f'<p style="margin:24px 0 0;font-size:12px;color:{colours.text};opacity:.8">{footer}</p>'
        "</div></body></html>"
    )
    return message


def hand_over(conn: sqlite3.Connection, key: str, message: Message) -> dict[str, Any]:
    """Queue a message the hub handed over. The same key twice returns the first answer."""
    seen = conn.execute("SELECT result FROM hub_actions WHERE key = ?", (key,)).fetchone()
    if seen:
        result: dict[str, Any] = json.loads(seen["result"])
        return result
    sender = groups.get_group(conn, "sender", groups.Sender)
    if not message.from_email and sender.from_email:
        message.from_email, message.from_name = str(sender.from_email), message.from_name or sender.from_name
    if not message.reply_to and sender.reply_to:
        message.reply_to = str(sender.reply_to)
    mail_id = MailQueue(conn).add(branded(conn, message))
    result = {"id": mail_id, "status": "waiting"}
    conn.execute(
        "INSERT INTO hub_actions (key, result, created_at) VALUES (?, ?, ?)", (key, json.dumps(result), now())
    )
    return result


def sender(conn: sqlite3.Connection) -> Sender | None:
    """The account's way to send one-to-one email: the shared sending section, else Campaign's
    test-email server. None when neither is set up (messages wait until one is)."""
    sending: Sending = store(conn).get("sending")
    if sending.method == "smtp" and sending.smtp.host:
        return smtp_sender(sending)
    smtp = groups.get_group(conn, "smtp", groups.Smtp)
    if smtp.host:
        return SmtpSender(smtp.host, smtp.port, smtp.security, smtp.username, smtp.password)
    return None


def send_due(conn: sqlite3.Connection, moment: datetime | None = None, use: Sender | None = None) -> int:
    queue = MailQueue(conn)
    due = conn.execute(
        "SELECT 1 FROM mail_queue WHERE status = 'waiting' AND next_attempt_at <= ? LIMIT 1",
        ((moment or datetime.now(UTC)).isoformat(timespec="milliseconds").replace("+00:00", "Z"),),
    ).fetchone()
    if not due:
        return 0
    way = use or sender(conn)
    if way is None:
        return 0
    try:
        return queue.send_due(way, moment)
    except MailError:
        return 0
