"""Unified e-mail sign-in / sign-up (`POST /auth/continue`) and the account module behind it."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URI", "mongodb://localhost:27017")

from modules import user_accounts  # noqa: E402
from modules.auth import verify_token  # noqa: E402


class FakeUsersCollection:
    """The two Motor calls the account module uses, with upsert semantics."""

    def __init__(self) -> None:
        self.documents: dict[str, dict] = {}
        self.fail = False

    async def find_one(self, query: dict) -> dict | None:
        if self.fail:
            raise ConnectionError("mongo down")
        document = self.documents.get(query["username"])
        return dict(document) if document else None

    async def update_one(self, query: dict, update: dict, upsert: bool = False):
        if self.fail:
            raise ConnectionError("mongo down")
        key = query["username"]
        if key in self.documents:
            return SimpleNamespace(upserted_id=None, matched_count=1)
        if not upsert:
            return SimpleNamespace(upserted_id=None, matched_count=0)
        self.documents[key] = dict(update.get("$setOnInsert", {}))
        return SimpleNamespace(upserted_id=key, matched_count=0)


STRONG = "maple-river-lantern"


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient
    import main as main_module

    store = FakeUsersCollection()
    synced: list[tuple[str, str]] = []

    async def fake_ensure_user(username: str, role: str = "student"):
        synced.append((username, role))
        return {"username": username, "role": role}

    monkeypatch.setattr(main_module, "users_collection", store)
    monkeypatch.setattr(main_module, "ensure_user", fake_ensure_user)
    monkeypatch.setattr(main_module, "STUDENT_USERNAME", "student")
    monkeypatch.setattr(main_module, "STUDENT_PASSWORD", "demo-student-pass")
    monkeypatch.setattr(main_module, "ADMIN_USERNAME", "admin")
    monkeypatch.setattr(main_module, "ADMIN_PASSWORD", "demo-admin-pass")
    monkeypatch.delenv("ACCOUNT_EMAIL_DOMAINS", raising=False)
    main_module.resource_controller.reset_for_tests()
    test_client = TestClient(main_module.app)
    test_client.store = store  # type: ignore[attr-defined]
    test_client.synced = synced  # type: ignore[attr-defined]
    try:
        yield test_client
    finally:
        main_module.resource_controller.reset_for_tests()


def _continue(client, identifier: str, password: str, language: str = "en"):
    return client.post(
        "/auth/continue",
        json={"identifier": identifier, "password": password, "language": language},
    )


def test_first_continue_creates_account_and_signs_in(client):
    response = _continue(client, "Ada.Lovelace@SabanciUniv.edu", STRONG)
    assert response.status_code == 200
    body = response.json()
    assert body["created"] is True
    assert body["username"] == "ada.lovelace@sabanciuniv.edu"
    assert body["role"] == "student"
    assert body["token_type"] == "bearer"
    principal = verify_token(body["access_token"])
    assert principal.username == "ada.lovelace@sabanciuniv.edu"
    assert principal.role == "student"
    stored = client.store.documents["ada.lovelace@sabanciuniv.edu"]
    assert stored["password_hash"].startswith("scrypt$v1$n=16384,r=8,p=1$")
    assert stored["email_verified"] is False


def test_second_continue_signs_in_existing_account(client):
    assert _continue(client, "ada@sabanciuniv.edu", STRONG).json()["created"] is True
    again = _continue(client, "  ADA@sabanciuniv.edu ", STRONG)
    assert again.status_code == 200
    assert again.json()["created"] is False
    assert again.json()["username"] == "ada@sabanciuniv.edu"


def test_bare_username_is_normalized_to_the_default_domain(client):
    response = _continue(client, "Grace", STRONG)
    assert response.status_code == 200
    assert response.json()["username"] == "grace@sabanciuniv.edu"
    assert _continue(client, "grace@sabanciuniv.edu", STRONG).json()["created"] is False


def test_wrong_password_is_a_generic_localized_401(client):
    _continue(client, "ada@sabanciuniv.edu", STRONG)
    english = _continue(client, "ada@sabanciuniv.edu", "not-the-right-one")
    assert english.status_code == 401
    assert english.json()["detail"]["code"] == "auth.invalid_credentials"
    assert "match" in english.json()["detail"]["message"]
    turkish = _continue(client, "ada@sabanciuniv.edu", "not-the-right-one", language="tr")
    assert turkish.status_code == 401
    assert "eşleşmiyor" in turkish.json()["detail"]["message"]


def test_new_accounts_are_restricted_to_the_configured_domain(client, monkeypatch):
    refused = _continue(client, "someone@gmail.com", STRONG)
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "auth.domain_not_allowed"
    assert client.store.documents == {}

    monkeypatch.setenv("ACCOUNT_EMAIL_DOMAINS", "alumni.sabanciuniv.edu, sabanciuniv.edu")
    assert _continue(client, "old@alumni.sabanciuniv.edu", STRONG).status_code == 200
    # The first configured domain is used for bare usernames.
    assert _continue(client, "bare", STRONG).json()["username"] == "bare@alumni.sabanciuniv.edu"


@pytest.mark.parametrize(
    "identifier",
    ["", "   ", "a b@sabanciuniv.edu", "@sabanciuniv.edu", "x@@sabanciuniv.edu", "x@localhost"],
)
def test_malformed_identifiers_are_rejected(client, identifier):
    response = _continue(client, identifier or " ", STRONG)
    assert response.status_code in {400, 422}
    assert client.store.documents == {}


@pytest.mark.parametrize(
    ("password", "code"),
    [
        ("short", "auth.password_too_short"),
        ("x" * 129, "auth.password_too_long"),
        ("password123", "auth.password_common"),
        ("Sabanci123", "auth.password_common"),
        ("aaaaaaaaaa", "auth.password_common"),
        ("newcomer@sabanciuniv.edu", "auth.password_matches_email"),
        ("newcomer", "auth.password_matches_email"),
    ],
)
def test_weak_passwords_are_refused_at_creation(client, password, code):
    response = _continue(client, "newcomer@sabanciuniv.edu", password)
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == code
    assert client.store.documents == {}


def test_policy_has_no_composition_rules():
    assert user_accounts.password_policy_error("all lowercase words here") is None
    assert user_accounts.password_policy_error("çok güzel bir kış sabahı") is None


def test_continue_shares_the_login_brute_force_limit(client, monkeypatch):
    import modules.resource_controls as rc

    monkeypatch.setattr(rc, "LOGIN_ATTEMPTS_PER_MINUTE", 2)
    _continue(client, "ada@sabanciuniv.edu", STRONG)
    second = _continue(client, "ada@sabanciuniv.edu", "wrong-password-1")
    third = _continue(client, "ada@sabanciuniv.edu", "wrong-password-2")
    assert second.status_code == 401
    assert third.status_code == 429


def test_demo_accounts_keep_working_through_continue(client):
    student = _continue(client, "student", "demo-student-pass")
    assert student.status_code == 200
    assert student.json()["role"] == "student"
    assert student.json()["username"] == "student"
    assert student.json()["created"] is False

    admin = _continue(client, "admin", "demo-admin-pass")
    assert admin.status_code == 200
    assert admin.json()["role"] == "admin"
    assert ("admin", "admin") in client.synced

    wrong = _continue(client, "student", "demo-admin-pass")
    assert wrong.status_code == 401
    # Env accounts never create a Mongo password document.
    assert client.store.documents == {}


def test_legacy_documents_without_a_hash_cannot_be_claimed(client):
    client.store.documents["legacy@sabanciuniv.edu"] = {
        "username": "legacy@sabanciuniv.edu",
        "role": "student",
    }
    response = _continue(client, "legacy@sabanciuniv.edu", STRONG)
    assert response.status_code == 401
    assert "password_hash" not in client.store.documents["legacy@sabanciuniv.edu"]


def test_existing_admin_document_keeps_its_role(client):
    client.store.documents["ops@sabanciuniv.edu"] = {
        "username": "ops@sabanciuniv.edu",
        "role": "admin",
        "password_hash": user_accounts.hash_password(STRONG),
    }
    assert _continue(client, "ops@sabanciuniv.edu", STRONG).json()["role"] == "admin"


def test_store_outage_fails_closed_without_details(client):
    client.store.fail = True
    response = _continue(client, "ada@sabanciuniv.edu", STRONG)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "auth.unavailable"
    assert "mongo" not in response.text.lower()


def test_password_and_hash_never_leak(client, caplog):
    caplog.set_level(logging.DEBUG)
    created = _continue(client, "ada@sabanciuniv.edu", STRONG)
    failed = _continue(client, "ada@sabanciuniv.edu", "wrong-guess-123")
    stored_hash = client.store.documents["ada@sabanciuniv.edu"]["password_hash"]
    for response in (created, failed):
        assert STRONG not in response.text
        assert "wrong-guess-123" not in response.text
        assert stored_hash not in response.text
        assert "password_hash" not in response.text
        assert "scrypt" not in response.text
    assert STRONG not in caplog.text
    assert stored_hash not in caplog.text


def test_concurrent_creation_has_exactly_one_winner():
    store = FakeUsersCollection()

    async def race():
        return await asyncio.gather(
            user_accounts.continue_with_password(store, "race@sabanciuniv.edu", STRONG),
            user_accounts.continue_with_password(store, "race@sabanciuniv.edu", "another-good-pass"),
            return_exceptions=True,
        )

    first, second = asyncio.run(race())
    outcomes = [first, second]
    winners = [item for item in outcomes if isinstance(item, user_accounts.ContinueResult)]
    losers = [item for item in outcomes if isinstance(item, user_accounts.AccountError)]
    assert len(winners) == 1 and winners[0].created is True
    assert len(losers) == 1 and losers[0].code == "auth.invalid_credentials"


def test_hash_format_and_verification():
    first = user_accounts.hash_password(STRONG)
    second = user_accounts.hash_password(STRONG)
    assert first != second  # random salt
    assert user_accounts.verify_password(STRONG, first)
    assert not user_accounts.verify_password("other-password", first)
    assert not user_accounts.verify_password(STRONG, "md5$abc")
    assert not user_accounts.verify_password(STRONG, first.replace("n=16384", "n=1048576"))


def test_legacy_login_route_is_unchanged(client):
    response = client.post(
        "/auth/login", json={"username": "student", "password": "demo-student-pass"}
    )
    assert response.status_code == 200
    assert "created" not in response.json()
