# ruff: noqa: F811  (pytest fixtures imported from test_hub)
"""StudioHub's Home (contract 2, StudioHub design §7): Campaign's figures, what needs attention,
and a finished campaign reported for the activity feed."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.campaign import home, hubevents, tenancy
from studioapps.campaign.config import Settings
from studioapps.campaign.db import connect, now, transaction
from studioapps.campaign.worker import Worker
from tests.test_hub import ACME, behind, client, token  # noqa: F401  (fixtures)

AT = datetime(2026, 12, 6, 3, 0, tzinfo=UTC)


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def fill(conn: sqlite3.Connection) -> None:
    """Two subscribers (one suppressed), a sent campaign, a paused one, one going out today,
    and this week's bounces and a complaint."""
    stamp = now()
    with transaction(conn):
        conn.execute(
            "INSERT INTO lists (id, name, created_at, updated_at) VALUES ('lst_1', 'News', ?, ?)",
            (stamp, stamp),
        )
        for n, email in enumerate(("sam@example.com", "gone@example.com", "lee@example.com")):
            conn.execute(
                "INSERT INTO contacts (id, email, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (f"con_{n}", email, stamp, stamp),
            )
            conn.execute(
                "INSERT INTO list_members (list_id, contact_id, status, created_at, updated_at)"
                " VALUES ('lst_1', ?, ?, ?, ?)",
                (f"con_{n}", "subscribed" if n < 2 else "pending", stamp, stamp),
            )
        conn.execute(
            "INSERT INTO suppressions (email, reason, created_at) VALUES ('gone@example.com', 'bounce', ?)",
            (stamp,),
        )
        for cid, status, extra in (
            ("cmp_sent", "sent", _iso(AT - timedelta(days=2))),
            ("cmp_stop", "paused", None),
            ("cmp_today", "scheduled", _iso(AT + timedelta(hours=5))),
            ("cmp_later", "scheduled", _iso(AT + timedelta(days=3))),
        ):
            conn.execute(
                "INSERT INTO campaigns (id, name, document, status, sent_at, scheduled_at, last_error,"
                " created_at, updated_at) VALUES (?, ?, '{}', ?, ?, ?, ?, ?, ?)",
                (
                    cid,
                    cid.split("_")[1].title(),
                    status,
                    extra if status == "sent" else None,
                    extra if status == "scheduled" else None,
                    "The provider refused the key" if status == "paused" else None,
                    stamp,
                    stamp,
                ),
            )
        conn.execute(
            "INSERT INTO send_jobs (campaign_id, contact_id, email, status, next_attempt_at, sent_at)"
            " VALUES ('cmp_sent', 'con_0', 'sam@example.com', 'sent', ?, ?)",
            (stamp, _iso(AT - timedelta(days=2))),
        )
        for n, kind in enumerate(("bounce", "bounce", "complaint", "delivery")):
            conn.execute(
                "INSERT INTO events (id, type, email, created_at) VALUES (?, ?, ?, ?)",
                (f"evt_{n}", kind, f"x{n}@example.com", _iso(AT - timedelta(days=1))),
            )
        conn.execute(
            "INSERT INTO events (id, type, email, created_at) VALUES ('evt_old', 'bounce', 'o@x.com', ?)",
            (_iso(AT - timedelta(days=30)),),
        )


@pytest.fixture
def account(client: TestClient, behind: Settings) -> Path:
    made = client.post(
        "/_studio/accounts/acme-bakery/provision",
        json={"account_id": ACME},
        headers={"Authorization": f"Bearer {token()}"},
    )
    assert made.status_code == 200, made.text
    path = tenancy.place(behind, ACME).database_path
    conn = connect(path)
    try:
        fill(conn)
    finally:
        conn.close()
    return path


def test_the_manifest_declares_home(client: TestClient) -> None:
    manifest = client.get("/_studio/manifest").json()
    assert manifest["attention"] is True
    assert [s["id"] for s in manifest["stats"]] == ["sent_month", "subscribers", "campaigns_month"]
    assert manifest["stats"][1]["link"] == "/mail/contacts"
    assert manifest["events"][0] == {
        "type": "campaign.sent",
        "summary": "{name} sent to {recipients} people",
        "feed": True,
    }
    assert [e["type"] for e in manifest["events"]] == ["campaign.sent", "subscriber.unsubscribed"]


def test_figures_and_attention(client: TestClient, account: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    conn = connect(account)
    try:
        figures = home.stats(conn, AT)
        items = {i["key"]: i for i in home.attention(conn, "/mail", AT)}
    finally:
        conn.close()
    assert figures == {"sent_month": 1, "subscribers": 1, "campaigns_month": 1}
    assert items["paused-cmp_stop"]["level"] == "urgent" and "refused" in items["paused-cmp_stop"]["detail"]
    assert items["paused-cmp_stop"]["link"] == "/mail/campaigns/cmp_stop/send"
    assert items["complaints"]["count"] == 1 and items["complaints"]["level"] == "urgent"
    assert (
        items["bounces"]["text"] == "2 emails bounced this week"
        and items["bounces"]["link"] == "/mail/contacts/suppressed"
    )
    assert items["scheduled-today"]["count"] == 1 and items["scheduled-today"]["level"] == "info"

    signed = {"Authorization": f"Bearer {token()}"}
    assert client.get("/_studio/accounts/acme-bakery/stats").status_code == 401
    assert set(client.get("/_studio/accounts/acme-bakery/stats", headers=signed).json()["stats"]) == set(
        figures
    )
    # The hub asks about now; these events happened the week before AT.
    real = home.attention
    monkeypatch.setattr(
        home, "attention", lambda conn, base_path="", at=None: real(conn, base_path, at or AT)
    )
    reply = client.get("/_studio/accounts/acme-bakery/attention?user=usr_ada", headers=signed)
    assert reply.status_code == 200 and any(i["key"] == "complaints" for i in reply.json()["items"])


def test_a_finished_campaign_is_reported(
    account: Path, behind: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    reported: list[tuple[Any, ...]] = []
    monkeypatch.setattr(hubevents, "emit", lambda *args, **kw: reported.append((*args, kw)))
    conn = connect(account)
    with transaction(conn):
        conn.execute("UPDATE campaigns SET status = 'sending' WHERE id = 'cmp_sent'")
    conn.close()
    worker = Worker(
        behind, lambda _: None, tenancy.place(behind, ACME), clock=lambda: AT, sleep=lambda _: None
    )  # type: ignore[arg-type,return-value]
    try:
        assert worker.finish_campaigns() == 1
    finally:
        worker.close()
    ((_, account_id, kind, event_id, data, extra),) = reported
    assert account_id == ACME and kind == "campaign.sent" and event_id == "sent-cmp_sent"
    assert data == {"id": "cmp_sent", "name": "Sent", "recipients": 1}
    assert extra == {"link": "/campaigns/cmp_sent/report"}


def test_events_carry_the_account_and_link(
    behind: Settings, account: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    sent: list[dict[str, Any]] = []
    done = threading.Event()
    monkeypatch.setattr(hubevents, "send", lambda _settings, body: (sent.append(body), done.set()))
    hubevents.emit(behind, ACME, "campaign.sent", "sent-x", {"name": "News"}, link="/campaigns/x/report")
    assert done.wait(5)
    assert sent[0]["account"] == "acme-bakery" and sent[0]["link"] == "/mail/campaigns/x/report"

    sent.clear()
    hubevents.emit(Settings(data_dir=behind.data_dir), ACME, "campaign.sent", "y", {})  # on its own: nothing
    threading.Event().wait(0.2)
    assert sent == []


def test_search_for_the_hubs_search_everywhere(client: TestClient, account: Path) -> None:
    """Contract 2 search (StudioHub design §7.4): campaigns, lists and subscribers."""
    signed = {"Authorization": f"Bearer {token()}"}
    path = "/_studio/accounts/acme-bakery/search?user=usr_ada&q="
    assert client.get(path + "sam").status_code == 401
    found = client.get(path + "sam", headers=signed).json()["results"]
    assert found == [
        {"type": "subscriber", "title": "sam@example.com", "subtitle": "Contact", "link": "/contacts/con_0"}
    ]
    gone = client.get(path + "gone", headers=signed).json()["results"]
    assert gone[0]["subtitle"] == "Not sent to: on the do-not-send list"
    lists = client.get(path + "news", headers=signed).json()["results"]
    assert lists[0] == {"type": "list", "title": "News", "subtitle": "2 subscribed", "link": "/lists/lst_1"}
    sent = client.get(path + "sent", headers=signed).json()["results"]
    assert sent[0]["type"] == "campaign" and sent[0]["link"] == "/campaigns/cmp_sent/report"
    assert sent[0]["subtitle"].startswith("Sent · 2026-12-04")
    stopped = client.get(path + "stop", headers=signed).json()["results"]
    assert stopped[0]["link"] == "/campaigns/cmp_stop" and stopped[0]["subtitle"].startswith("Paused")
    assert client.get(path + "%25", headers=signed).json()["results"] == []  # a % is just a character
    assert client.get("/_studio/manifest").json()["search"] is True
