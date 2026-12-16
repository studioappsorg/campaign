# ruff: noqa: F811  (the fixtures come from test_hub)
"""0.11 (StudioHub F2): the business details held by StudioHub, and Notifications for other apps."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from studioapps.mail import Message

from studioapps.campaign import hub, tenancy
from studioapps.campaign.config import Settings
from studioapps.campaign.db import connect
from studioapps.campaign.worker import Worker
from tests.test_hub import ACME, behind, client, person, token  # noqa: F401 (fixtures)

SIGNED = {"Authorization": f"Bearer {token()}"}
DOC = {
    "version": 3,
    "mail_through_hub": True,
    "settings": {
        "profile": {
            "business_name": "Acme Bakery Pty Ltd",
            "trading_name": "Acme Bakery",
            "address": {
                "line1": "1 Hay St",
                "city": "Perth",
                "region": "WA",
                "postcode": "6000",
                "country": "AU",
            },
        },
        "sending": {
            "method": "smtp",
            "from_name": "Acme Bakery",
            "from_email": "hello@acme.example",
            "smtp": {"host": "smtp.acme.example", "port": 587, "username": "acme", "password": "s3cret"},
        },
        "branding": {
            "logo_light": "https://studio.acme.test/_hub/brand/acme-bakery/logo_light-abc.png",
            "accent": "#a0522d",
        },
        "tax": {"tax_name": "GST"},  # not one Campaign uses: ignored
    },
}


def _settings(client: TestClient) -> dict[str, Any]:
    response = client.get("/mail/api/v1/settings", headers=person())
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    return data


def test_the_manifest_says_contract_2(client: TestClient) -> None:
    manifest = client.get("/_studio/manifest").json()
    assert manifest["contract"] == 2
    assert manifest["uses_settings"] == ["profile", "branding", "regional", "sending", "roles"]
    assert [a["id"] for a in manifest["actions"]] == [
        "notifications.send", "list.subscribe", "contact.suppress", "notification.send", "people.list",
        "people.link",
    ]  # fmt: skip


def test_campaigns_own_details_are_offered_to_the_hub(client: TestClient) -> None:
    client.get("/mail/api/v1/auth/status", headers=person())  # the account exists
    client.patch(
        "/mail/api/v1/settings",
        json={"business": {"name": "Acme", "address": "1 Hay St\nPerth WA 6000"},
              "sender": {"from_name": "Acme", "from_email": "news@acme.example", "reply_to": None}},
        headers=person(),
    )  # fmt: skip
    assert client.get("/_studio/accounts/acme-bakery/settings").status_code == 401
    offered = client.get("/_studio/accounts/acme-bakery/settings", headers=SIGNED).json()["settings"]
    assert offered["profile"] == {
        "business_name": "Acme",
        "address": {"line1": "1 Hay St", "line2": "Perth WA 6000"},
    }
    assert offered["sending"]["from_email"] == "news@acme.example"


def test_the_hubs_values_are_used_and_locked(client: TestClient) -> None:
    client.get("/mail/api/v1/auth/status", headers=person())
    put = client.put("/_studio/accounts/acme-bakery/settings", json=DOC, headers=SIGNED)
    assert put.status_code == 200, put.text
    assert put.json()["changed"] == ["profile", "sending", "branding"]
    # What came from the hub isn't offered back to it.
    assert client.get("/_studio/accounts/acme-bakery/settings", headers=SIGNED).json()["settings"] == {}

    shown = _settings(client)
    assert shown["business"] == {"name": "Acme Bakery", "address": "1 Hay St\nPerth WA 6000\nAU"}
    assert shown["sender"]["from_email"] == "hello@acme.example"
    assert shown["locked"] == {"business": "/business", "sender": "/business/sending"}
    assert shown["brand"]["logo"].endswith("logo_light-abc.png")
    assert shown["brand"]["light"]["accent"] == "#a0522d"
    # Bulk sending starts out with the hub's mail server, as no service was chosen here.
    assert shown["provider"]["active"] == "smtp" and shown["relay"]["host"] == "smtp.acme.example"
    assert shown["smtp"]["password_set"] is True

    refused = client.patch(
        "/mail/api/v1/settings", json={"business": {"name": "X", "address": ""}}, headers=person()
    )
    assert refused.status_code == 409 and refused.json()["title"] == "Change this in StudioHub"
    # What the hub doesn't hold stays Campaign's to change.
    assert (
        client.patch(
            "/mail/api/v1/settings", json={"sending": {"rate_per_second": 5}}, headers=person()
        ).status_code
        == 200
    )


def test_a_service_chosen_in_campaign_stays(client: TestClient) -> None:
    client.get("/mail/api/v1/auth/status", headers=person())
    client.patch("/mail/api/v1/settings", json={"provider": {"active": "postmark"}}, headers=person())
    client.put("/_studio/accounts/acme-bakery/settings", json=DOC, headers=SIGNED)
    assert _settings(client)["provider"]["active"] == "postmark"


BULK = {
    "from_name": "Acme News",
    "from_email": "news@acme.example",
    "smtp": {"host": "bulk.acme.example", "port": 587, "security": "starttls",
             "username": "b", "password": "bulk-pw"},
}  # fmt: skip
NO_BULK = {"from_name": "", "from_email": "", "smtp": None}


def _put(client: TestClient, **extra: Any) -> dict[str, Any]:
    put = client.put("/_studio/accounts/acme-bakery/settings", json=DOC | extra, headers=SIGNED)
    assert put.status_code == 200, put.text
    return _settings(client)


def test_the_hubs_bulk_server_sends_campaigns_only(client: TestClient, behind: Settings) -> None:
    from studioapps.campaign import transactional

    client.get("/mail/api/v1/auth/status", headers=person())
    shown = _put(client, bulk=BULK)
    assert shown["provider"]["active"] == "smtp" and shown["relay"]["host"] == "bulk.acme.example"
    assert shown["sender"]["from_email"] == "news@acme.example"
    assert shown["sender"]["from_name"] == "Acme News"
    # Invoices and the like still go through the usual server.
    conn = connect(tenancy.place(behind, ACME).database_path)
    assert transactional.store(conn).get("sending").smtp.host == "smtp.acme.example"
    assert shown["smtp"]["host"] == "smtp.acme.example"

    shown = _put(client, bulk=NO_BULK)
    assert shown["provider"]["active"] == "smtp" and shown["relay"]["host"] == "smtp.acme.example"
    assert shown["sender"]["from_email"] == "hello@acme.example"


def test_a_bulk_address_alone_keeps_the_usual_server(client: TestClient) -> None:
    client.get("/mail/api/v1/auth/status", headers=person())
    shown = _put(client, bulk=BULK | {"smtp": None, "from_name": ""})
    assert shown["sender"]["from_email"] == "news@acme.example"
    assert shown["sender"]["from_name"] == "Acme Bakery"
    assert shown["relay"]["host"] == "smtp.acme.example"


def test_taking_the_bulk_server_out_goes_back_to_the_service_chosen_here(client: TestClient) -> None:
    client.get("/mail/api/v1/auth/status", headers=person())
    client.patch("/mail/api/v1/settings", json={"provider": {"active": "postmark"}}, headers=person())
    assert _put(client, bulk=BULK)["provider"]["active"] == "smtp"
    assert _put(client, bulk=BULK)["relay"]["host"] == "bulk.acme.example"
    assert _put(client, bulk=NO_BULK)["provider"]["active"] == "postmark"
    assert _put(client)["provider"]["active"] == "postmark"


def test_leaving_the_hub_makes_them_editable(client: TestClient, behind: Settings) -> None:
    from studioapps.campaign import shared

    client.get("/mail/api/v1/auth/status", headers=person())
    client.put("/_studio/accounts/acme-bakery/settings", json=DOC, headers=SIGNED)
    conn = connect(tenancy.place(behind, ACME).database_path)
    assert shared.locked(conn, hub_mode=False) == {"business": None, "sender": None}
    assert shared.store(conn).get("profile").trading_name == "Acme Bakery"  # the last values stay


def test_campaign_pulls_what_it_missed(
    client: TestClient,
    behind: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client.get("/mail/api/v1/auth/status", headers=person())
    asked: list[str] = []

    def fake(url: str, credential: str = "") -> dict[str, Any]:
        asked.append(url)
        if url.endswith("version=3"):
            return {"version": 3, "changed": False}
        return {"changed": True, **DOC}

    monkeypatch.setattr(hub, "_get_json", fake)
    assert hub.pull_settings(behind) == 1
    assert hub.pull_settings(behind) == 0
    assert asked[0].endswith("/_hub/api/apps/mail/accounts/acme-bakery/settings")
    assert asked[1].endswith("settings?version=3")
    assert _settings(client)["business"]["name"] == "Acme Bakery"


class Captured:
    def __init__(self) -> None:
        self.sent: list[Message] = []

    def send(self, message: Message) -> None:
        self.sent.append(message)


def test_notifications_send_other_apps_email_in_the_brand(client: TestClient, behind: Settings) -> None:
    client.get("/mail/api/v1/auth/status", headers=person())
    client.put("/_studio/accounts/acme-bakery/settings", json=DOC, headers=SIGNED)
    message = {
        "to": "sam@example.com",
        "subject": "Invoice INV-0001",
        "text": "Hi Sam,\n\nYour invoice is attached.",
    }
    body = {"message": message, "from_app": {"slug": "ledger", "name": "Ledger"}}
    no_key = client.post(
        "/_studio/accounts/acme-bakery/actions/notifications.send", json=body, headers=SIGNED
    )
    assert no_key.status_code == 422
    keyed = {**SIGNED, "Idempotency-Key": "mail_01"}
    first = client.post("/_studio/accounts/acme-bakery/actions/notifications.send", json=body, headers=keyed)
    again = client.post("/_studio/accounts/acme-bakery/actions/notifications.send", json=body, headers=keyed)
    assert first.status_code == 200, first.text
    assert first.json() == again.json()

    where = tenancy.place(behind, ACME)
    worker = Worker(behind, lambda conn: None, where)  # type: ignore[arg-type,return-value]
    worker.mail_sender = Captured()
    worker.tick()
    [sent] = worker.mail_sender.sent
    worker.close()
    assert (sent.to, sent.from_email, sent.from_name) == (
        "sam@example.com",
        "hello@acme.example",
        "Acme Bakery",
    )
    assert sent.text == message["text"]
    assert sent.html and "logo_light-abc.png" in sent.html and "Your invoice is attached." in sent.html
    assert "1 Hay St" in sent.html
    conn = connect(where.database_path)
    assert conn.execute("SELECT COUNT(*) AS n FROM mail_queue WHERE status = 'sent'").fetchone()["n"] == 1


def test_email_is_set_up_in_studiohub(client: TestClient) -> None:
    """Nothing in Campaign asks for it, unless the owner chose a service here."""
    v1 = "/mail/api/v1"
    setup = client.get(f"{v1}/setup", headers=person()).json()
    assert _settings(client)["email_from_hub"] and setup["complete"] and not setup["steps"]
    warnings = client.get(f"{v1}/sending/account", headers=person()).json()["warnings"]
    assert len(warnings) == 1 and "StudioHub" in warnings[0]

    client.put("/_studio/accounts/acme-bakery/settings", json=DOC, headers=SIGNED)
    account = client.get(f"{v1}/sending/account", headers=person()).json()
    assert account["provider"] == "smtp" and account["warnings"] == []

    client.patch(f"{v1}/settings", json={"provider": {"active": "postmark"}}, headers=person())
    assert not _settings(client)["email_from_hub"]
    assert client.get(f"{v1}/setup", headers=person()).json()["steps"]

    assert client.post(f"{v1}/sending/from-hub", headers=person(role="user")).status_code == 403
    assert client.post(f"{v1}/sending/from-hub", headers=person()).status_code == 204
    now = _settings(client)
    assert now["email_from_hub"] and now["provider"]["active"] == "smtp"
    assert now["sender"]["from_email"] == "hello@acme.example"
