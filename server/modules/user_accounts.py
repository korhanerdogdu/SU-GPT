from __future__ import annotations

"""E-mail + password accounts behind the single "continue" sign-in step.

One request both signs in and signs up: if an account exists for the normalised e-mail the
password is verified, otherwise the account is created and signed in. Nothing else is asked at
sign-up; academic details are collected later, inside the product.

Storage and secrets:

* Accounts live in the existing MongoDB ``users`` collection, keyed by ``username`` (the
  normalised e-mail), with ``role="student"`` and a versioned scrypt hash. The legacy demo/admin
  documents keep working; they never carry a password hash and are matched against the
  environment instead.
* Hash format: ``scrypt$v1$n=16384,r=8,p=1$<salt b64>$<digest b64>`` — a random 16-byte salt,
  a 32-byte derived key and a constant-time comparison. The version prefix lets a future
  migration (for example to argon2id) re-hash on the next successful sign-in.
* Neither the password nor the hash is logged, returned or placed in an error message.

Password policy follows NIST SP 800-63B §3.1.1.2: at least 8 and at most 128 characters
(Unicode NFKC, counted in code points), no composition rules, and a refusal of a small built-in
list of very common passwords and of passwords that merely repeat the e-mail address.

Known limits (see docs/auth_flow.md): there is no e-mail ownership verification yet, so the
domain restriction proves only the *shape* of the address; Sabancı SSO is required before
production. The unified flow also reveals whether an address already has an account.
"""

import asyncio
import base64
import hashlib
import hmac
import os
import re
import secrets
import time
import unicodedata
from dataclasses import dataclass
from typing import Any, Protocol


HASH_SCHEME = "scrypt"
HASH_VERSION = "v1"
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SALT_BYTES = 16

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128
IDENTIFIER_MAX_LENGTH = 254
DEFAULT_ACCOUNT_DOMAINS = ("sabanciuniv.edu",)

# Context-specific blocklist (NIST 800-63B): the most common global passwords that satisfy the
# 8-character minimum, plus local favourites (university, football clubs, Turkish "şifre/parola").
COMMON_PASSWORDS = frozenset(
    {
        "password", "password1", "password12", "password123", "passw0rd", "p@ssw0rd",
        "12345678", "123456789", "1234567890", "12341234", "87654321", "11111111",
        "00000000", "123123123", "11223344", "1q2w3e4r", "1qaz2wsx", "qwertyui",
        "qwerty12", "qwerty123", "qwertyuiop", "asdfghjk", "asdfasdf", "zxcvbnm1",
        "abcdefgh", "abc12345", "abcd1234", "iloveyou", "letmein1", "welcome1", "welcome123",
        "admin123", "administrator", "trustno1", "football", "baseball", "superman",
        "sunshine", "princess", "starwars", "whatever", "changeme", "computer",
        "sabanci", "sabanci1", "sabanci123", "sabanciuniv", "sabanciuniversity",
        "sabanciuniv1", "sabanciuniv123", "advisu123", "student1", "student123",
        "sifre123", "şifre123", "sifre1234", "parola123", "parola1234",
        "galatasaray", "fenerbahce", "fenerbahçe", "besiktas", "beşiktaş", "trabzonspor",
        "istanbul", "istanbul34", "ankara06", "turkiye1", "türkiye1",
    }
)

_LOCAL_PART_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._+-]{0,62}[a-z0-9])?$")
_DOMAIN_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")


class AccountError(ValueError):
    """A sign-in or sign-up refusal with a localisation key and an HTTP status."""

    def __init__(self, code: str, status_code: int) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


class UsersCollection(Protocol):  # pragma: no cover - structural type only
    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None: ...

    async def update_one(
        self, query: dict[str, Any], update: dict[str, Any], upsert: bool = False
    ) -> Any: ...


@dataclass(frozen=True)
class ContinueResult:
    username: str
    role: str
    created: bool


def allowed_domains() -> tuple[str, ...]:
    """Domains that may create accounts (`ACCOUNT_EMAIL_DOMAINS`, comma separated)."""

    raw = os.getenv("ACCOUNT_EMAIL_DOMAINS", "")
    domains = tuple(
        dict.fromkeys(
            part.strip().lower().lstrip("@") for part in raw.split(",") if part.strip()
        )
    )
    return domains or DEFAULT_ACCOUNT_DOMAINS


def normalize_identifier(identifier: str) -> str:
    """Lower-case an e-mail; a bare username gets the first allowed domain appended.

    Raises ``AccountError("auth.invalid_email")`` for anything that is not a plausible address.
    """

    clean = unicodedata.normalize("NFKC", str(identifier or "")).strip().lower()
    if not clean or len(clean) > IDENTIFIER_MAX_LENGTH or any(ch.isspace() for ch in clean):
        raise AccountError("auth.invalid_email", 400)
    if "@" not in clean:
        clean = f"{clean}@{allowed_domains()[0]}"
    local, _, domain = clean.rpartition("@")
    if not local or "@" in local or not _LOCAL_PART_RE.match(local) or ".." in local:
        raise AccountError("auth.invalid_email", 400)
    if not _DOMAIN_RE.match(domain):
        raise AccountError("auth.invalid_email", 400)
    return f"{local}@{domain}"


def email_domain_allowed(email: str) -> bool:
    domain = email.rpartition("@")[2]
    return domain in allowed_domains()


def _normalize_password(password: str) -> str:
    return unicodedata.normalize("NFKC", str(password or ""))


def password_policy_error(password: str, *, email: str | None = None) -> str | None:
    """The localisation key of the first policy violation, or ``None`` when acceptable."""

    clean = _normalize_password(password)
    if len(clean) < PASSWORD_MIN_LENGTH:
        return "auth.password_too_short"
    if len(clean) > PASSWORD_MAX_LENGTH:
        return "auth.password_too_long"
    folded = clean.casefold()
    if folded in COMMON_PASSWORDS or len(set(folded)) == 1:
        return "auth.password_common"
    if email:
        local = email.rpartition("@")[0]
        if folded in {email.casefold(), local.casefold()}:
            return "auth.password_matches_email"
    return None


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.scrypt(
        _normalize_password(password).encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    params = f"n={SCRYPT_N},r={SCRYPT_R},p={SCRYPT_P}"
    return f"{HASH_SCHEME}${HASH_VERSION}${params}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time verification; any malformed hash simply fails."""

    try:
        scheme, version, params, salt_b64, digest_b64 = str(stored or "").split("$")
        if scheme != HASH_SCHEME or version != HASH_VERSION:
            return False
        values = dict(item.split("=", 1) for item in params.split(","))
        n, r, p = int(values["n"]), int(values["r"]), int(values["p"])
        if n > 2**17 or r > 16 or p > 4:  # refuse attacker-sized work factors
            return False
        salt = base64.b64decode(salt_b64, validate=True)
        expected = base64.b64decode(digest_b64, validate=True)
        candidate = hashlib.scrypt(
            _normalize_password(password).encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
    except Exception:
        return False
    return hmac.compare_digest(candidate, expected)


# A fixed hash makes a missing-hash account take the same time as a wrong password.
_DUMMY_HASH: str | None = None


def _burn_verification_time(password: str) -> None:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
    verify_password(password, _DUMMY_HASH)


def demo_account_role(
    identifier: str,
    password: str,
    *,
    accounts: dict[str, tuple[str, str]],
) -> str | None:
    """Match the environment demo/admin accounts (username -> (password, role)).

    Returns the role when the identifier names an env account and the password matches, raises
    ``AccountError("auth.invalid_credentials")`` when it names one but the password is wrong, and
    returns ``None`` when the identifier is not an env account at all.
    """

    clean = str(identifier or "").strip()
    for username, (expected_password, role) in accounts.items():
        if username and clean.casefold() == username.casefold():
            if expected_password and hmac.compare_digest(
                str(password or "").encode("utf-8"), expected_password.encode("utf-8")
            ):
                return role
            raise AccountError("auth.invalid_credentials", 401)
    return None


def _verify_existing(document: dict[str, Any], password: str) -> ContinueResult:
    stored = document.get("password_hash")
    if not stored:
        # Legacy or env-provisioned documents have no password; they cannot be claimed here.
        _burn_verification_time(password)
        raise AccountError("auth.invalid_credentials", 401)
    if not verify_password(password, stored):
        raise AccountError("auth.invalid_credentials", 401)
    role = "admin" if document.get("role") == "admin" else "student"
    return ContinueResult(username=str(document["username"]), role=role, created=False)


async def continue_with_password(
    collection: UsersCollection,
    identifier: str,
    password: str,
    *,
    now: float | None = None,
) -> ContinueResult:
    """Sign in to an existing account or create one, in one step.

    Creation is a single ``$setOnInsert`` upsert, so two concurrent first sign-ins with
    different passwords cannot both win: the loser falls through to verification and fails.
    """

    email = normalize_identifier(identifier)
    if len(_normalize_password(password)) > PASSWORD_MAX_LENGTH:
        raise AccountError("auth.password_too_long", 400)

    existing = await collection.find_one({"username": email})
    if existing is not None:
        return await asyncio.to_thread(_verify_existing, existing, password)

    if not email_domain_allowed(email):
        raise AccountError("auth.domain_not_allowed", 403)
    policy_error = password_policy_error(password, email=email)
    if policy_error:
        raise AccountError(policy_error, 400)

    password_hash = await asyncio.to_thread(hash_password, password)
    created_at = time.time() if now is None else now
    result = await collection.update_one(
        {"username": email},
        {
            "$setOnInsert": {
                "username": email,
                "email": email,
                "role": "student",
                "account_type": "email_password",
                "password_hash": password_hash,
                "created_at": created_at,
                "email_verified": False,
            }
        },
        upsert=True,
    )
    if getattr(result, "upserted_id", None) is not None:
        return ContinueResult(username=email, role="student", created=True)

    # Someone else created the same account between our read and write.
    winner = await collection.find_one({"username": email})
    if winner is None:
        raise AccountError("auth.unavailable", 503)
    return await asyncio.to_thread(_verify_existing, winner, password)
