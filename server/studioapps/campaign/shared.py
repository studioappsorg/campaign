"""The business details shared with StudioHub (StudioHub-Functional-Design.md §5).

Campaign keeps its own settings groups (business, sender, brand, the sending service) and
its screens work on those, standalone exactly as before. Behind the hub:

- the hub sends the `profile`, `branding`, `regional`, `sending` and `roles` sections it holds
  (`PUT /_studio/accounts/{a}/settings`, or pulled on start-up and hourly). They're stored in
  `shared_settings`, marked "from StudioHub", and copied into Campaign's own groups, so
  everything that reads those (footers, the sender, test sends, bulk sending) uses them;
- the Business and Sender cards show those fields locked, with "Change in StudioHub";
- bulk sending starts out using the hub's `sending` section when no sending service has been
  chosen in Campaign. Choosing one in Campaign keeps it (design §5.3);
- a bulk server or address set in StudioHub (Settings > Bulk email) is used for campaigns, even
  over a service chosen here, until it's taken out there. Other email never goes that way.

Out of the hub (STUDIO_HUB=off), the "from StudioHub" mark is ignored, so the last values
the hub sent are editable again.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from studioapps.settings import Branding, Profile, Sending, SettingsStore

from .document import Brand
from .repositories import settings as groups

USES = ["profile", "branding", "regional", "sending", "roles"]
CHANGE_IN_HUB = "/business"
_PROVIDER_FROM_HUB = "provider_from_hub"
_BEFORE_BULK = "provider_before_bulk"
"""The service in use before StudioHub's bulk server took over, to go back to."""


def store(conn: sqlite3.Connection) -> SettingsStore:
    return SettingsStore(conn)


def locked(conn: sqlite3.Connection, hub_mode: bool) -> dict[str, str | None]:
    """Campaign's groups the hub owns right now, with where to change them."""
    s = store(conn)
    return {
        "business": CHANGE_IN_HUB if s.locked("profile", hub_mode=hub_mode) else None,
        "sender": f"{CHANGE_IN_HUB}/sending" if s.locked("sending", hub_mode=hub_mode) else None,
    }


# --------------------------------------------------------------------------- Campaign → shared


def offered(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Campaign's own values as shared sections, for the hub to offer when Campaign joins (§5.4).
    What came from the hub in the first place isn't offered back."""
    found: dict[str, dict[str, Any]] = {}
    s = store(conn)
    business = groups.get_group(conn, "business", groups.Business)
    if (business.name or business.address) and s.source("profile") != "hub":
        lines = [line.strip() for line in business.address.splitlines() if line.strip()]
        found["profile"] = {
            "business_name": business.name,
            "address": {"line1": lines[0][:200] if lines else "", "line2": ", ".join(lines[1:])[:200]},
        }
    sender = groups.get_group(conn, "sender", groups.Sender)
    smtp = groups.get_group(conn, "smtp", groups.Smtp)
    if (sender.from_email or smtp.host) and s.source("sending") != "hub":
        found["sending"] = {
            "method": "smtp" if smtp.host else "",
            "from_name": sender.from_name,
            "from_email": sender.from_email or "",
            "reply_to": sender.reply_to or "",
            "smtp": {"host": smtp.host, "port": smtp.port, "security": smtp.security,
                     "username": smtp.username, "password": smtp.password},
        }  # fmt: skip
    brand = groups.get_group(conn, "brand", Brand)
    if brand.logo and s.source("branding") != "hub":
        found["branding"] = {"logo_light": brand.logo, "accent": brand.light.accent}
    return found


# --------------------------------------------------------------------------- shared → Campaign


def apply(
    conn: sqlite3.Connection,
    sections: dict[str, dict[str, Any]],
    version: int,
    bulk: dict[str, Any] | None = None,
) -> list[str]:
    """Store what the hub sent and copy it into Campaign's own groups. Call inside a transaction.
    `bulk` None: a hub that doesn't know about it."""
    if bulk is not None and not bulk.get("smtp"):
        _leave_bulk_server(conn)  # first, so the hub's usual server can take its place
    changed = store(conn).apply_from_hub({k: v for k, v in sections.items() if k in USES}, version)
    s = store(conn)
    if "profile" in changed:
        profile: Profile = s.get("profile")
        address = profile.address.lines()
        if profile.address.country:
            address.append(profile.address.country)
        groups.put_group(
            conn,
            "business",
            groups.Business(name=profile.trading_name or profile.business_name, address="\n".join(address)),
        )
    if "sending" in changed:
        _sending(conn, s.get("sending"))
    if "branding" in changed:
        branding: Branding = s.get("branding")
        brand = groups.get_group(conn, "brand", Brand)
        updates: dict[str, Any] = {}
        if branding.logo_light:
            updates["logo"] = branding.logo_light
        if branding.accent:
            updates["light"] = brand.light.model_copy(
                update={"accent": branding.accent, "link": branding.accent}
            )
        if updates:
            groups.put_group(conn, "brand", brand.model_copy(update=updates))
    if bulk is not None:
        _bulk(conn, bulk)
    return changed


def _bulk(conn: sqlite3.Connection, bulk: dict[str, Any]) -> None:
    """The bulk address and server, over what the usual ones just set."""
    if bulk.get("from_email"):
        sender = groups.get_group(conn, "sender", groups.Sender)
        groups.put_group(
            conn,
            "sender",
            groups.Sender(
                from_name=bulk.get("from_name") or sender.from_name,
                from_email=bulk["from_email"],
                reply_to=sender.reply_to,
            ),
        )
    if bulk.get("smtp"):
        if not groups.get_value(conn, _BEFORE_BULK):
            active = groups.get_group(conn, "provider", groups.ProviderChoice).active
            own = not groups.get_value(conn, _PROVIDER_FROM_HUB)
            groups.put_value(conn, _BEFORE_BULK, {"active": active, "own": own})
        relay = groups.get_group(conn, "relay", groups.RelaySettings)
        groups.put_group(
            conn, "relay", groups.RelaySettings.model_validate(relay.model_dump() | bulk["smtp"])
        )
        groups.put_group(conn, "provider", groups.ProviderChoice(active="smtp"))
        groups.put_value(conn, _PROVIDER_FROM_HUB, True)


def _leave_bulk_server(conn: sqlite3.Connection) -> None:
    before = groups.get_value(conn, _BEFORE_BULK)
    if not before:
        return
    groups.put_value(conn, _BEFORE_BULK, None)
    groups.put_group(conn, "provider", groups.ProviderChoice(active=before["active"]))
    groups.put_value(conn, _PROVIDER_FROM_HUB, not before["own"])


def _sending(conn: sqlite3.Connection, sending: Sending) -> None:
    groups.put_group(
        conn,
        "sender",
        groups.Sender(from_name=sending.from_name, from_email=sending.from_email, reply_to=sending.reply_to),
    )
    if sending.method == "smtp" and sending.smtp.host:
        smtp = sending.smtp
        groups.put_group(
            conn,
            "smtp",
            groups.Smtp(host=smtp.host, port=smtp.port, username=smtp.username, password=smtp.password,
                        security=smtp.security),
        )  # fmt: skip
    # Bulk sending starts out with the hub's setup, unless the owner chose a service here.
    chosen = groups.get_group(conn, "provider", groups.ProviderChoice).active
    if chosen and not groups.get_value(conn, _PROVIDER_FROM_HUB):
        return
    active = ""
    if sending.method == "smtp" and sending.smtp.host:
        smtp = sending.smtp
        relay = groups.get_group(conn, "relay", groups.RelaySettings)
        groups.put_group(
            conn,
            "relay",
            relay.model_copy(update={"host": smtp.host, "port": smtp.port, "username": smtp.username,
                                     "password": smtp.password, "security": smtp.security}),
        )  # fmt: skip
        active = "smtp"
    elif sending.method == "provider" and sending.provider.name == "postmark" and sending.provider.api_key:
        postmark = groups.get_group(conn, "postmark", groups.PostmarkSettings)
        groups.put_group(
            conn, "postmark", postmark.model_copy(update={"server_token": sending.provider.api_key})
        )
        active = "postmark"
    elif sending.method == "provider" and sending.provider.name == "smtp2go" and sending.provider.api_key:
        groups.put_group(conn, "smtp2go", groups.Smtp2goSettings(api_key=sending.provider.api_key))
        active = "smtp2go"
    if active:
        groups.put_group(conn, "provider", groups.ProviderChoice(active=active))  # type: ignore[arg-type]
        groups.put_value(conn, _PROVIDER_FROM_HUB, True)


def email_from_hub(conn: sqlite3.Connection, hub_mode: bool) -> bool:
    """Behind StudioHub email is set up there, so nothing here asks for it, unless the owner chose
    a service in Campaign."""
    chosen = groups.get_group(conn, "provider", groups.ProviderChoice).active
    return hub_mode and not (chosen and not groups.get_value(conn, _PROVIDER_FROM_HUB))


def use_hub_email(conn: sqlite3.Connection) -> None:
    """Stop using the service chosen in Campaign. Call inside a transaction."""
    groups.put_group(conn, "provider", groups.ProviderChoice(active=""))
    groups.put_value(conn, _PROVIDER_FROM_HUB, True)
    sender = groups.get_group(conn, "sender", groups.Sender)
    _sending(conn, store(conn).get("sending"))
    groups.put_group(conn, "sender", sender)  # it may be StudioHub's bulk address


def chose_own_provider(conn: sqlite3.Connection) -> None:
    """The owner picked a sending service in Campaign: the hub's no longer replaces it."""
    groups.put_value(conn, _PROVIDER_FROM_HUB, False)
