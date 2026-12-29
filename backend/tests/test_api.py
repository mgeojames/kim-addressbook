"""Tests for the web routes, with an in-memory address book instead of PostgreSQL."""

import base64
import hashlib
import hmac
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.memory_store import MemoryAddressBook
from backend.app.store import get_address_book


def handoff_token(aud="kim-addressbook", age=0, secret=None, admin=True):
    """Make a hand-off token the way the ATS portal does."""
    payload = json.dumps({"aud": aud, "username": "admin" if admin else "staff", "display_name": "Test User",
                          "role": "Admin" if admin else "User", "groups": [],
                          "timestamp": int(time.time()) - age}).encode()
    signature = hmac.new((secret or os.environ["SSO_SECRET"]).encode(), payload, hashlib.sha256).hexdigest()
    return f"{base64.b64encode(payload).decode()}.{signature}"


@pytest.fixture
def book():
    return MemoryAddressBook()


@pytest.fixture
def client(book):
    app.dependency_overrides[get_address_book] = lambda: book
    yield TestClient(app)
    app.dependency_overrides.clear()


def admin_headers(client):
    r = client.post("/api/auth/session", json={"sso_token": handoff_token()})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


SAMPLE = {"name": "Erika Mustermann", "street": "Lindenstr. 12", "postcode": "48488", "town": "Emsbüren"}
NEW_ENTRY = {**SAMPLE, "name": "Dr. med. Erika Mustermann", "street": "Lindenstraße 12",
             "kim_address": "praxis-mustermann@test.kim.telematik"}


# ----- extension: lookup without sign-in ---------------------------------

def test_health_needs_no_sign_in(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_lookup_needs_no_sign_in_and_says_where_to_report(client):
    r = client.post("/api/lookup", json=SAMPLE)
    assert r.status_code == 200
    assert r.json()["matches"] == []
    assert r.json()["report_email"] == "admin@ats.de"


def test_lookup_finds_admin_entry(client):
    client.post("/api/entries", json=NEW_ENTRY, headers=admin_headers(client))
    found = client.post("/api/lookup", json=SAMPLE).json()
    assert found["confident"] is True
    assert found["matches"][0]["kim_address"] == "praxis-mustermann@test.kim.telematik"
    # The extension gets only what staff need: no notes, no admin names.
    assert set(found["matches"][0]) == {"display_name", "street", "postcode", "town", "kim_address", "score", "differs"}
    assert found["matches"][0]["differs"] == []


def test_lookup_rejects_bad_postcode(client):
    assert client.post("/api/lookup", json={**SAMPLE, "postcode": "4848"}).status_code == 422


# ----- writing: admins only ----------------------------------------------

def test_nobody_can_write_without_sign_in(client):
    assert client.post("/api/entries", json=NEW_ENTRY).status_code == 401
    assert client.put("/api/entries/1", json=NEW_ENTRY).status_code == 401
    assert client.get("/api/entries").status_code == 401


def test_staff_cannot_open_the_admin_page(client):
    r = client.post("/api/auth/session", json={"sso_token": handoff_token(admin=False)})
    assert r.status_code == 403


@pytest.mark.parametrize("token", [
    handoff_token(aud="pdf-mailer"),       # meant for another ATS app
    handoff_token(age=600),                # older than 5 minutes
    handoff_token(secret="x" * 40),        # not signed by the portal
    "not-a-token",
])
def test_bad_handoff_is_refused(client, token):
    assert client.post("/api/auth/session", json={"sso_token": token}).status_code == 401


def test_admin_adds_edits_and_switches_off(client):
    headers = admin_headers(client)
    added = client.post("/api/entries", json=NEW_ENTRY, headers=headers)
    assert added.status_code == 201
    entry_id = added.json()["id"]
    assert added.json()["changed_by"] == "admin"

    changed = client.put(f"/api/entries/{entry_id}", headers=headers,
                         json={**NEW_ENTRY, "kim_address": "neu@test.kim.telematik"})
    assert changed.json()["kim_address"] == "neu@test.kim.telematik"

    client.put(f"/api/entries/{entry_id}", headers=headers, json={**NEW_ENTRY, "is_active": False})
    assert client.post("/api/lookup", json=SAMPLE).json()["matches"] == []
    # Still there for the admin, and can be switched on again.
    listed = client.get("/api/entries", params={"include_inactive": True}, headers=headers).json()["entries"]
    assert [e["is_active"] for e in listed] == [False]
    assert client.get("/api/entries", headers=headers).json()["entries"] == []


def test_duplicate_is_refused(client):
    headers = admin_headers(client)
    assert client.post("/api/entries", json=NEW_ENTRY, headers=headers).status_code == 201
    assert client.post("/api/entries", json=NEW_ENTRY, headers=headers).status_code == 409


def test_editing_unknown_entry_gives_404(client):
    assert client.put("/api/entries/99", json=NEW_ENTRY, headers=admin_headers(client)).status_code == 404


def test_non_kim_address_is_refused(client):
    r = client.post("/api/entries", json={**NEW_ENTRY, "kim_address": "praxis@gmail.com"},
                    headers=admin_headers(client))
    assert r.status_code == 422


def test_admin_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "KIM-Adressbuch" in r.text
