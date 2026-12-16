# ruff: noqa: F811  (the fixtures come from test_hub)
"""StudioHub automations (F6, contract 2): Campaign's actions, called by the hub signed and once
per Idempotency-Key, and the `subscriber.unsubscribed` event."""

from __future__ import annotations

import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.campaign import hubevents, tenancy, tokens
from studioapps.campaign.config import Settings
from studioapps.campaign.db import connect
from studioapps.campaign.repositories import settings as settings_repo
from tests.test_hub import ACME, KEY, KID, _b64, behind, client, person, public  # noqa: F401

BASE = "/_studio/accounts/acme-bakery/actions"


def signed(run: str = "run_01", automation: str = "Form answer to Campaign") -> dict[str, str]:
    issued = int(time.time())
    claims = {"aud": "mail", "iat": issued, "exp": issued + 120, "sub": "studiohub", "run": run,
              "automation": automation}  # fmt: skip
    parts = [
        _b64(json.dumps(p, separators=(",", ":")).encode())
        for p in ({"alg": "EdDSA", "typ": "JWT", "kid": KID}, claims)
    ]
    signing_input = ".".join(parts)
    return {"Authorization": f"Bearer {signing_input}.{_b64(KEY.sign(signing_input.encode()))}"}


def act(client: TestClient, action: str, body: dict[str, Any], key: str) -> Any:
    return client.post(f"{BASE}/{action}", json=body, headers={**signed(), "Idempotency-Key": key})


def news(client: TestClient) -> str:
    made = client.post("/mail/api/v1/lists", json={"name": "News"}, headers=person())
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


def db(behind: Settings) -> Any:
    return connect(tenancy.place(behind, ACME).database_path)


def test_the_manifest_offers_the_actions(client: TestClient) -> None:
    manifest = client.get("/_studio/manifest").json()
    offered = {a["id"]: a for a in manifest["actions"]}
    assert offered["list.subscribe"]["input"]["required"] == ["list_id", "email"]
    assert "subscriber_id" in offered["list.subscribe"]["returns"]
    assert offered["notifications.send"]["roles"] == []  # the hub's own mail, not for automations
    event = next(e for e in manifest["events"] if e["type"] == "subscriber.unsubscribed")
    assert event["example"]["email"] == "sam@example.com"


def test_list_subscribe_once_per_key_and_never_back_after_unsubscribing(
    client: TestClient, behind: Settings
) -> None:
    list_id = news(client)
    body = {"list_id": list_id, "email": "Sam@Example.com", "name": "Sam Lee"}
    assert (
        client.post(f"{BASE}/list.subscribe", json=body, headers={"Idempotency-Key": "k"}).status_code == 401
    )

    first = act(client, "list.subscribe", body, "run_01:1")
    assert first.status_code == 200, first.text
    made = first.json()
    assert made["email"] == "sam@example.com" and made["status"] == "added" and made["created"] is True
    assert act(client, "list.subscribe", body, "run_01:1").json() == made  # a retry: the same answer
    again = act(client, "list.subscribe", body, "run_02:1").json()  # another run: already there
    assert again["status"] == "already_subscribed" and again["subscriber_id"] == made["subscriber_id"]

    contact = client.get(f"/mail/api/v1/contacts/{made['contact_id']}", headers=person()).json()
    assert (contact["first_name"], contact["last_name"]) == ("Sam", "Lee")
    history = client.get(f"/mail/api/v1/contacts/{made['contact_id']}/history", headers=person()).json()
    assert history[0]["source"] == "By automation: Form answer to Campaign"

    client.post(f"/mail/api/v1/lists/{list_id}/members/{made['contact_id']}/unsubscribe", headers=person())
    back = act(client, "list.subscribe", body, "run_03:1").json()
    assert back["status"] == "skipped_unsubscribed"

    gone = act(client, "list.subscribe", {**body, "list_id": "lst_nope"}, "run_04:1")
    assert gone.status_code == 422 and gone.json()["title"] == "No list lst_nope"
    conn = db(behind)
    kept = conn.execute("SELECT key, action FROM hub_actions ORDER BY key").fetchall()
    conn.close()
    assert [(r["key"], r["action"]) for r in kept] == [
        ("run_01:1", "list.subscribe"), ("run_02:1", "list.subscribe"), ("run_03:1", "list.subscribe"),
    ]  # fmt: skip


def test_contact_suppress_and_notification_send(client: TestClient, behind: Settings) -> None:
    news(client)
    suppressed = act(client, "contact.suppress", {"email": "spam@example.com"}, "run_01:1")
    assert suppressed.json() == {"email": "spam@example.com", "suppressed": True, "created": True}
    found = client.get("/mail/api/v1/suppressions/spam@example.com", headers=person()).json()
    assert found["reason"] == "manual" and found["detail"] == "By automation: Form answer to Campaign"

    sent = act(client, "notification.send", {"to": "sam@example.com", "subject": "Thanks", "text": "Hi Sam"},
               "run_01:2")  # fmt: skip
    assert sent.status_code == 200, sent.text and sent.json()["status"] == "waiting"
    conn = db(behind)
    queued = conn.execute("SELECT * FROM mail_queue").fetchall()
    conn.close()
    assert len(queued) == 1 and "Thanks" in queued[0]["message"]
    assert act(client, "notification.send", {"to": "x"}, "run_01:3").status_code == 422
    assert act(client, "nothing.here", {}, "run_01:4").status_code == 404


def test_unsubscribing_tells_the_hub(
    client: TestClient, behind: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[tuple[Any, ...]] = []
    monkeypatch.setattr(hubevents, "emit", lambda *args, **kw: told.append((*args, kw)))
    list_id = news(client)
    made = act(client, "list.subscribe", {"list_id": list_id, "email": "sam@example.com"}, "run_01:1").json()
    conn = db(behind)
    token = tokens.make(settings_repo.secret_key(conn), made["contact_id"], "cmp_01JGONE0000000000000000000")
    conn.commit()  # the secret, if this made it
    conn.close()

    page = client.post(f"/mail/u/{token}", headers=public())
    assert page.status_code == 200, page.text
    [(_, account_id, kind, event_id, data, extra)] = told
    assert account_id == ACME and kind == "subscriber.unsubscribed"
    assert event_id.startswith(f"unsubscribed-{made['contact_id']}-")
    assert data["email"] == "sam@example.com" and data["list_ids"] == [list_id]
    assert data["lists"] == [{"id": list_id, "name": "News"}] and data["source"] == "Unsubscribe link"
    assert extra == {"link": f"/contacts/{made['contact_id']}"}

    client.post(f"/mail/u/{token}", headers=public())  # already out: nothing more to tell
    assert len(told) == 1


def test_a_hosted_signup_form_sends_to_campaign_not_the_hub(client: TestClient) -> None:
    """Behind StudioHub, Campaign lives under /mail: the signup form posts back to the address it
    was shown at, never to the hub's own /f/… (which answers 405)."""
    list_id = news(client)
    made = client.patch(f"/mail/api/v1/lists/{list_id}", json={"signup": {"enabled": True}}, headers=person())
    assert made.status_code == 200, made.text
    page = client.get(f"/mail/f/{list_id}", headers=public())
    assert page.status_code == 200, page.text
    assert '<form method="post">' in page.text and 'action="/f/' not in page.text
    sent = client.post(f"/mail/f/{list_id}", data={"email": "nope"}, headers=public())
    assert sent.status_code == 400 and '<form method="post">' in sent.text


def test_people_list_and_link_for_bring_in(client: TestClient) -> None:
    """StudioHub F10: "Bring in existing contacts" pages through Campaign's people and tells it
    their Contact ids."""
    list_id = news(client)
    for i, email in enumerate(["sam@example.com", "al@example.com", "jo@example.com"]):
        body = {"list_id": list_id, "email": email, "first_name": f"P{i}", "consent_source": "test"}
        assert act(client, "list.subscribe", body, f"run_09:{i}").status_code == 200
    first = act(client, "people.list", {"limit": 2}, "list:0").json()
    assert [p["email"] for p in first["people"]] == ["al@example.com", "jo@example.com"]
    assert first["people"][0]["name"] == "P1" and "contact_id" not in first["people"][0]
    rest = act(client, "people.list", {"limit": 2, "after": first["next"]}, "list:1").json()
    assert [p["email"] for p in rest["people"]] == ["sam@example.com"] and rest["next"] is None
    linked = act(
        client, "people.link", {"links": [{"email": "SAM@example.com", "contact_id": "per_1"}]}, "link:0"
    )
    assert linked.json() == {"linked": 1}
    again = act(client, "people.list", {}, "list:2").json()
    assert next(p for p in again["people"] if p["email"] == "sam@example.com")["contact_id"] == "per_1"
