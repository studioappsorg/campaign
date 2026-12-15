"""Optional two-step sign-in and passkeys on Campaign's own login (StudioHub F9). A fake device
makes real WebAuthn answers for Campaign's address."""

from __future__ import annotations

import base64
import hashlib
import json
import struct
from typing import Any

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from studioapps.auth import totp

from studioapps.campaign import cli
from studioapps.campaign.config import Settings

EMAIL, PASSWORD = "gavin@bakery.example", "correct horse battery staple"
ORIGIN = "http://localhost:8080"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Device:
    def __init__(self) -> None:
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.id = b"campaign-passkey-1"
        self.count = 0

    def create(self, options: dict[str, Any]) -> dict[str, Any]:
        n = self.key.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})
        attested = b"\0" * 16 + struct.pack(">H", len(self.id)) + self.id + cose
        auth = (
            hashlib.sha256(options["rp"]["id"].encode()).digest() + b"\x45" + struct.pack(">I", 0) + attested
        )
        client = json.dumps({"type": "webauthn.create", "challenge": options["challenge"], "origin": ORIGIN})
        return {
            "id": b64(self.id), "rawId": b64(self.id), "type": "public-key", "clientExtensionResults": {},
            "response": {
                "clientDataJSON": b64(client.encode()),
                "attestationObject": b64(cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth})),
            },
        }  # fmt: skip

    def get(self, options: dict[str, Any]) -> dict[str, Any]:
        self.count += 1
        auth = hashlib.sha256(options["rpId"].encode()).digest() + b"\x05" + struct.pack(">I", self.count)
        client = json.dumps(
            {"type": "webauthn.get", "challenge": options["challenge"], "origin": ORIGIN}
        ).encode()
        signature = self.key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {
            "id": b64(self.id), "rawId": b64(self.id), "type": "public-key", "clientExtensionResults": {},
            "response": {"clientDataJSON": b64(client), "authenticatorData": b64(auth),
                         "signature": b64(signature), "userHandle": None},
        }  # fmt: skip


def owner(client: TestClient) -> dict[str, str]:
    made = client.post("/api/v1/auth/setup", json={"name": "Gavin", "email": EMAIL, "password": PASSWORD})
    assert made.status_code in (200, 201), made.text
    return {"X-CSRF-Token": made.json()["csrf_token"]}


def login(client: TestClient) -> dict[str, Any]:
    client.cookies.clear()
    response = client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_campaign_standalone_signs_in_with_a_passkey(client: TestClient) -> None:
    headers = owner(client)
    device = Device()
    asked = client.post("/api/v1/auth/two-step/passkeys/options", headers=headers).json()
    added = client.post(
        "/api/v1/auth/two-step/passkeys",
        json={"token": asked["token"], "answer": device.create(asked["options"]), "name": "Laptop"},
        headers=headers,
    )
    assert added.status_code == 200, added.text
    assert len(added.json()["recovery_codes"]) == 10

    client.cookies.clear()
    start = client.post("/api/v1/auth/login/passkey/options", json={}).json()
    signed = client.post(
        "/api/v1/auth/login/passkey", json={"token": start["token"], "answer": device.get(start["options"])}
    )
    assert signed.status_code == 200, signed.text
    assert client.get("/api/v1/auth/me").status_code == 200

    # With a passkey, the password alone is no longer enough.
    first = login(client)
    assert first["two_step"]["methods"] == ["passkey", "recovery"]
    options = client.post(
        "/api/v1/auth/login/passkey/options", json={"token": first["two_step"]["token"]}
    ).json()
    done = client.post(
        "/api/v1/auth/login/passkey",
        json={"token": first["two_step"]["token"], "answer": device.get(options["options"])},
    )
    assert done.status_code == 200, done.text


def test_an_authenticator_app_and_recovery_codes(client: TestClient) -> None:
    headers = owner(client)
    offer = client.post("/api/v1/auth/two-step/authenticator", headers=headers).json()
    assert offer["qr_svg"].startswith("<svg")
    confirmed = client.post(
        "/api/v1/auth/two-step/authenticator/confirm",
        json={"token": offer["token"], "code": totp.code_at(offer["secret"], totp.step_now())},
        headers=headers,
    )
    assert confirmed.status_code == 200, confirmed.text
    codes = confirmed.json()["recovery_codes"]

    token = login(client)["two_step"]["token"]
    assert client.post("/api/v1/auth/login/code", json={"token": token, "code": "000000"}).status_code == 401
    assert client.post("/api/v1/auth/login/code", json={"token": token, "code": codes[0]}).status_code == 200
    token = login(client)["two_step"]["token"]
    assert client.post("/api/v1/auth/login/code", json={"token": token, "code": codes[0]}).status_code == 401
    following = totp.code_at(offer["secret"], totp.step_now() + 1)
    assert client.post("/api/v1/auth/login/code", json={"token": token, "code": following}).status_code == 200


def test_two_step_off_on_the_server(client: TestClient, settings: Settings, monkeypatch: Any) -> None:
    headers = owner(client)
    offer = client.post("/api/v1/auth/two-step/authenticator", headers=headers).json()
    client.post(
        "/api/v1/auth/two-step/authenticator/confirm",
        json={"token": offer["token"], "code": totp.code_at(offer["secret"], totp.step_now())},
        headers=headers,
    )
    assert "two_step" in login(client)
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls: settings))
    assert cli.main(["two-step-off", EMAIL]) == 0
    assert "csrf_token" in login(client)
