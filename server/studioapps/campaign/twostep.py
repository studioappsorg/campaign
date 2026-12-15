"""Optional two-step sign-in and passkeys for Campaign's own login (StudioHub F9), with
studioapps.auth: the same rules as the hub, without an account policy.

Someone who adds an authenticator app or a passkey (Settings > Your login) is asked for it after
their password; a passkey also signs in on its own. Ten recovery codes come with the first one.
Locked out? On the server: `campaign two-step-off EMAIL`. Behind StudioHub the hub signs people
in and this isn't used.
"""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from studioapps.auth import passkeys, recovery, totp

from .config import Settings
from .db import now
from .ids import new_id

STEP_LIFETIME = timedelta(minutes=10)
MAX_ATTEMPTS = 5
ISSUER = "Campaign"


class StepProblem(Exception):
    """A sign-in step that can't go on; the message says why, in words."""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _rp(settings: Settings) -> tuple[str, str]:
    parts = urlsplit(settings.base_url)
    return parts.hostname or "localhost", f"{parts.scheme}://{parts.netloc}"


def factors(conn: sqlite3.Connection, user_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM mfa_factors WHERE user_id = ? ORDER BY kind DESC, created_at", (user_id,)
    ).fetchall()


def methods(conn: sqlite3.Connection, user_id: str) -> list[str]:
    kinds = {f["kind"] for f in factors(conn, user_id)}
    if not kinds:
        return []
    return [m for m, k in (("authenticator", "totp"), ("passkey", "passkey")) if k in kinds] + ["recovery"]


def status(conn: sqlite3.Connection, user_id: str) -> dict[str, Any]:
    rows = factors(conn, user_id)
    left = conn.execute(
        "SELECT COUNT(*) FROM recovery_codes WHERE user_id = ? AND used_at IS NULL", (user_id,)
    ).fetchone()[0]
    authenticator = next((r for r in rows if r["kind"] == "totp"), None)
    return {
        "authenticator": {"id": authenticator["id"], "added_at": authenticator["created_at"]}
        if authenticator
        else None,
        "passkeys": [
            {"id": r["id"], "name": r["name"], "added_at": r["created_at"], "last_used_at": r["last_used_at"]}
            for r in rows
            if r["kind"] == "passkey"
        ],
        "recovery_codes_left": int(left),
    }


# ------------------------------------------------------------------------------ half-done sign-ins


def start(
    conn: sqlite3.Connection, user_id: str | None, purpose: str, *, secret: str = "", challenge: str = ""
) -> str:
    token = secrets.token_urlsafe(32)
    at = datetime.now(UTC)
    conn.execute("DELETE FROM login_steps WHERE expires_at < ?", (_iso(at),))
    conn.execute(
        "INSERT INTO login_steps (token_hash, user_id, purpose, secret, challenge, created_at, expires_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (_hash(token), user_id, purpose, secret, challenge, _iso(at), _iso(at + STEP_LIFETIME)),
    )
    return token


def load(conn: sqlite3.Connection, token: str, *purposes: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM login_steps WHERE token_hash = ?", (_hash(token),)
    ).fetchone()
    if row is None or row["purpose"] not in purposes or row["expires_at"] < _iso(datetime.now(UTC)):
        raise StepProblem("That login has expired. Start again with your password.")
    if row["attempts"] >= MAX_ATTEMPTS:
        raise StepProblem("Too many wrong codes. Start again with your password.")
    return row


def set_challenge(conn: sqlite3.Connection, step: sqlite3.Row, challenge: str) -> None:
    conn.execute("UPDATE login_steps SET challenge = ? WHERE token_hash = ?", (challenge, step["token_hash"]))


def failed(conn: sqlite3.Connection, step: sqlite3.Row) -> None:
    conn.execute("UPDATE login_steps SET attempts = attempts + 1 WHERE token_hash = ?", (step["token_hash"],))


def finish(conn: sqlite3.Connection, step: sqlite3.Row) -> None:
    conn.execute("DELETE FROM login_steps WHERE token_hash = ?", (step["token_hash"],))


# ------------------------------------------------------------------------------ codes


def check_code(conn: sqlite3.Connection, user_id: str, code: str) -> str | None:
    for row in factors(conn, user_id):
        if row["kind"] == "totp":
            step = totp.verify(row["secret"], code, last_step=row["last_step"])
            if step is not None:
                conn.execute(
                    "UPDATE mfa_factors SET last_step = ?, last_used_at = ? WHERE id = ?",
                    (step, now(), row["id"]),
                )
                return "authenticator"
    hashes = [
        r["code_hash"]
        for r in conn.execute(
            "SELECT code_hash FROM recovery_codes WHERE user_id = ? AND used_at IS NULL", (user_id,)
        )
    ]
    found = recovery.match(code, hashes)
    if found is None:
        return None
    conn.execute(
        "UPDATE recovery_codes SET used_at = ? WHERE user_id = ? AND code_hash = ?",
        (now(), user_id, hashes[found]),
    )
    return "recovery"


def new_recovery_codes(conn: sqlite3.Connection, user_id: str) -> list[str]:
    codes = recovery.generate()
    conn.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user_id,))
    for code in codes:
        conn.execute(
            "INSERT INTO recovery_codes (user_id, code_hash, created_at) VALUES (?, ?, ?)",
            (user_id, recovery.hash_code(code), now()),
        )
    return codes


def _first(conn: sqlite3.Connection, user_id: str) -> list[str] | None:
    has = conn.execute("SELECT 1 FROM recovery_codes WHERE user_id = ? LIMIT 1", (user_id,)).fetchone()
    return None if has else new_recovery_codes(conn, user_id)


def authenticator_offer(email: str) -> dict[str, str]:
    secret = totp.new_secret()
    address = totp.address(secret, email, ISSUER)
    return {
        "secret": secret,
        "grouped": totp.grouped(secret),
        "address": address,
        "qr_svg": totp.qr_svg(address),
    }


def add_authenticator(conn: sqlite3.Connection, user_id: str, secret: str, code: str) -> list[str] | None:
    step = totp.verify(secret, code)
    if step is None:
        raise StepProblem("That code isn't right. Check the time on your phone and try the next one.")
    conn.execute("DELETE FROM mfa_factors WHERE user_id = ? AND kind = 'totp'", (user_id,))
    conn.execute(
        "INSERT INTO mfa_factors (id, user_id, kind, name, secret, last_step, created_at, last_used_at)"
        " VALUES (?, ?, 'totp', 'Authenticator app', ?, ?, ?, ?)",
        (new_id("factor"), user_id, secret, step, now(), now()),
    )
    return _first(conn, user_id)


# ------------------------------------------------------------------------------ passkeys


def passkey_options(settings: Settings, conn: sqlite3.Connection, user: sqlite3.Row) -> passkeys.Options:
    rp_id, _ = _rp(settings)
    existing = [r["credential_id"] for r in factors(conn, user["id"]) if r["kind"] == "passkey"]
    return passkeys.registration_options(
        rp_id=rp_id, rp_name=ISSUER, user_id=user["id"], user_name=user["email"],
        display_name=user["name"] or user["email"], existing=existing,
    )  # fmt: skip


def add_passkey(
    settings: Settings,
    conn: sqlite3.Connection,
    user_id: str,
    challenge: str,
    answer: dict[str, Any],
    name: str,
) -> list[str] | None:
    rp_id, origin = _rp(settings)
    try:
        made = passkeys.verify_registration(answer=answer, challenge=challenge, rp_id=rp_id, origin=origin)
    except passkeys.PasskeyError as exc:
        raise StepProblem(str(exc)) from exc
    if conn.execute("SELECT 1 FROM mfa_factors WHERE credential_id = ?", (made.credential_id,)).fetchone():
        raise StepProblem("That passkey is already added")
    count = conn.execute(
        "SELECT COUNT(*) FROM mfa_factors WHERE user_id = ? AND kind = 'passkey'", (user_id,)
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO mfa_factors (id, user_id, kind, name, credential_id, public_key, sign_count, created_at)"
        " VALUES (?, ?, 'passkey', ?, ?, ?, ?, ?)",
        (new_id("factor"), user_id, (name.strip() or f"Passkey {count + 1}")[:60], made.credential_id,
         made.public_key, made.sign_count, now()),
    )  # fmt: skip
    return _first(conn, user_id)


def sign_in_options(settings: Settings, conn: sqlite3.Connection, user_id: str | None) -> passkeys.Options:
    rp_id, _ = _rp(settings)
    allowed = (
        [r["credential_id"] for r in factors(conn, user_id) if r["kind"] == "passkey"] if user_id else None
    )
    return passkeys.authentication_options(rp_id=rp_id, allowed=allowed)


def check_passkey(
    settings: Settings, conn: sqlite3.Connection, challenge: str, answer: dict[str, Any], user_id: str | None
) -> str:
    try:
        credential = passkeys.credential_of(answer)
    except passkeys.PasskeyError as exc:
        raise StepProblem(str(exc)) from exc
    row = conn.execute(
        "SELECT * FROM mfa_factors WHERE kind = 'passkey' AND credential_id = ?", (credential,)
    ).fetchone()
    if row is None or (user_id is not None and row["user_id"] != user_id):
        raise StepProblem("That passkey isn't one of yours here")
    rp_id, origin = _rp(settings)
    try:
        count = passkeys.verify_authentication(
            answer=answer, challenge=challenge, rp_id=rp_id, origin=origin,
            passkey=passkeys.Passkey(row["credential_id"], row["public_key"], row["sign_count"]),
        )  # fmt: skip
    except passkeys.PasskeyError as exc:
        raise StepProblem(str(exc)) from exc
    conn.execute(
        "UPDATE mfa_factors SET sign_count = ?, last_used_at = ? WHERE id = ?", (count, now(), row["id"])
    )
    return str(row["user_id"])


def remove(conn: sqlite3.Connection, user_id: str, factor_id: str) -> None:
    gone = conn.execute("DELETE FROM mfa_factors WHERE id = ? AND user_id = ?", (factor_id, user_id)).rowcount
    if not gone:
        raise StepProblem("There's no such sign-in method")
    if not conn.execute("SELECT 1 FROM mfa_factors WHERE user_id = ?", (user_id,)).fetchone():
        conn.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user_id,))


def clear(conn: sqlite3.Connection, user_id: str) -> int:
    gone = conn.execute("DELETE FROM mfa_factors WHERE user_id = ?", (user_id,)).rowcount
    conn.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM login_steps WHERE user_id = ?", (user_id,))
    return int(gone)
