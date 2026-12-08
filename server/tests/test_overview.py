"""0.15: the panel beside every screen, and lists a page at a time with a total."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient


def _ok(response: Any) -> Any:
    assert response.status_code < 300, response.text
    return response.json()


def test_overview(client: TestClient, auth: dict[str, str]) -> None:
    empty = _ok(client.get("/api/v1/overview", headers=auth))
    assert empty["drafts"] == [] and empty["lists"] == 0 and empty["subscribers"] == 0
    made = _ok(client.post("/api/v1/lists", json={"name": "News"}, headers=auth))
    body = {"email": "a@example.com", "lists": [made["id"]], "consent": {"source": "Asked"}}
    _ok(client.post("/api/v1/contacts", json=body, headers=auth))
    _ok(client.post("/api/v1/campaigns", json={"name": "March"}, headers=auth))
    seen = _ok(client.get("/api/v1/overview", headers=auth))
    assert [d["name"] for d in seen["drafts"]] == ["March"]
    assert seen["lists"] == 1 and seen["subscribers"] == 1 and seen["scheduled"] == []
    assert client.get("/api/v1/overview").status_code == 401


def test_members_by_offset(client: TestClient, auth: dict[str, str]) -> None:
    made = _ok(client.post("/api/v1/lists", json={"name": "News"}, headers=auth))
    for n in range(3):
        body = {"email": f"p{n}@example.com", "lists": [made["id"]], "consent": {"source": "Asked"}}
        _ok(client.post("/api/v1/contacts", json=body, headers=auth))
    url = f"/api/v1/lists/{made['id']}/members?status=subscribed&limit=2&offset=0"
    page = _ok(client.get(url, headers=auth))
    assert [m["email"] for m in page["data"]] == ["p2@example.com", "p1@example.com"] and page["total"] == 3


def test_lists_by_offset_are_newest_first_with_a_total(client: TestClient, auth: dict[str, str]) -> None:
    for n in range(5):
        _ok(client.post("/api/v1/campaigns", json={"name": f"C{n}"}, headers=auth))
        _ok(client.post("/api/v1/contacts", json={"email": f"p{n}@example.com"}, headers=auth))
    page = _ok(client.get("/api/v1/campaigns?limit=2&offset=1", headers=auth))
    assert [c["name"] for c in page["data"]] == ["C3", "C2"] and page["total"] == 5
    page = _ok(client.get("/api/v1/contacts?limit=2&offset=0&q=example", headers=auth))
    assert [c["email"] for c in page["data"]] == ["p4@example.com", "p3@example.com"] and page["total"] == 5
    assert _ok(client.get("/api/v1/contacts?limit=2&offset=0&q=p1", headers=auth))["total"] == 1
    # Without one, as before.
    page = _ok(client.get("/api/v1/campaigns?limit=2", headers=auth))
    assert [c["name"] for c in page["data"]] == ["C0", "C1"] and page["total"] is None and page["next_cursor"]
