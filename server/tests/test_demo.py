"""The Demo module's sample business (demo.py): Swan River Yoga's lists, contacts and six months
of newsletters.

`tests/demo/mail-demo.json` is Demo's document for Campaign, made with
`studio-demo build --app mail --now 2026-12-12T07:30:00Z` (studioappsorg/demo). Make it again
when the format or the sample business changes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from studioapps.campaign.config import Settings
from studioapps.campaign.db import connect

from .test_hub import ACME, behind, client, person, token

__all__ = ["behind", "client"]

DOC: dict[str, Any] = json.loads((Path(__file__).parent / "demo" / "mail-demo.json").read_text())
LOAD = "/_studio/accounts/acme-bakery/demo/load"


def signed() -> dict[str, str]:
    return {"Authorization": f"Bearer {token()}"}


def body(**changes: Any) -> dict[str, Any]:
    return {
        **DOC,
        "business": {"name": "Swan River Yoga"},
        "people": {},
        "refs": {},
        "replace": False,
        **changes,
    }


def provision(client: TestClient) -> None:
    r = client.post("/_studio/accounts/acme-bakery/provision", json={"account_id": ACME}, headers=signed())
    assert r.status_code == 200, r.text


def count(behind: Settings, sql: str) -> int:
    assert behind.hub_root is not None
    conn = connect(behind.hub_root / "acme-bakery" / "mail" / "campaign.db")
    try:
        return int(conn.execute(sql).fetchone()[0])
    finally:
        conn.close()


def test_loads_the_lists_contacts_and_campaigns(client: TestClient, behind: Settings) -> None:
    provision(client)
    assert client.get("/_studio/manifest").json()["demo"] == {"format": 1}
    assert client.get("/_studio/accounts/acme-bakery/demo", headers=signed()).json() == {
        "empty": True,
        "format": 1,
    }
    r = client.post(LOAD, json=body(), headers=signed())
    assert r.status_code == 200, r.text
    result = r.json()
    records = DOC["records"]
    sent = [c for c in records["campaigns"] if c["status"] == "sent"]
    assert result["counts"] == {
        "lists": 2,
        "contacts": len(records["contacts"]),
        "campaigns": len(records["campaigns"]),
        "emails": sum(len(c["recipients"]) for c in sent),
    }
    assert client.get("/_studio/accounts/acme-bakery/demo", headers=signed()).json()["empty"] is False
    assert count(behind, "SELECT COUNT(*) FROM mail_queue") == 0  # nothing waiting to go

    # The campaigns read like any others, with their delivery figures.
    listed = client.get("/mail/api/v1/campaigns?limit=50", headers=person()).json()["data"]
    assert sorted(c["status"] for c in listed).count("sent") == len(sent)
    bounced = next(c for c in records["campaigns"] if c["bounced"])
    stats = client.get(
        f"/mail/api/v1/campaigns/{result['ids'][bounced['key']]}/stats", headers=person()
    ).json()
    assert stats["sent"] == len(bounced["recipients"]) and stats["bounced"] == len(bounced["bounced"])
    assert stats["delivered"] == len(bounced["recipients"]) - len(bounced["bounced"])
    left = next(
        m["unsubscribe_campaign"]
        for c in records["contacts"]
        for m in c["lists"]
        if m.get("unsubscribe_campaign")
    )
    stats = client.get(f"/mail/api/v1/campaigns/{result['ids'][left]}/stats", headers=person()).json()
    assert stats["unsubscribed"] >= 1
    assert count(behind, "SELECT COUNT(*) FROM suppressions") == len(records["suppressions"])

    # A sent one has its web version, rendered when it went.
    row = count(behind, "SELECT COUNT(*) FROM campaigns WHERE status = 'sent' AND snapshot IS NOT NULL")
    assert row == len(sent)


def test_only_into_an_empty_account_unless_replacing(client: TestClient, behind: Settings) -> None:
    provision(client)
    assert client.post(LOAD, json=body(), headers=signed()).status_code == 200
    assert client.post(LOAD, json=body(), headers=signed()).status_code == 409
    again = client.post(LOAD, json=body(replace=True), headers=signed())
    assert again.status_code == 200, again.text
    assert count(behind, "SELECT COUNT(*) FROM lists") == 2
    assert client.post(LOAD, json=body()).status_code == 401
    assert client.post(LOAD, json=body(format=2, replace=True), headers=signed()).status_code == 422
    bad = json.loads(json.dumps(DOC["records"]))
    bad["campaigns"][0]["document"]["sections"][0]["type"] = "nonsense"
    r = client.post(LOAD, json=body(records=bad, replace=True), headers=signed())
    assert r.status_code == 422, r.text
    assert count(behind, "SELECT COUNT(*) FROM lists") == 2  # the failed load changed nothing
