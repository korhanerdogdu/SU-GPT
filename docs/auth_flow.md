# Sign-in flow

Status: December 2026. Implementation: `server/modules/user_accounts.py`, route
`POST /auth/continue` in `server/main.py`, tests in `server/tests/test_user_accounts.py`.

## What the student sees

One screen, two fields (Sabancı e-mail, password) and one button, **Devam et / Continue**. The
server decides whether this is a first visit or a returning one:

| Situation | Result |
|---|---|
| No account for the e-mail | Account is created and the student is signed in (`created: true`) |
| Account exists, password correct | Signed in (`created: false`) |
| Account exists, password wrong | `401`, generic "e-mail and password don't match" |

Nothing else is asked at sign-up. Program, entry term and transcript are collected afterwards in
the chat (guided onboarding in `frontend/src/components/chat/Onboarding.tsx`) and can be edited
on the profile page.

## Contract

`POST /auth/continue`

```json
{ "identifier": "name@sabanciuniv.edu", "password": "…", "language": "tr" }
```

Response: the same shape as `/auth/login` (`username`, `role`, `access_token`, `token_type`,
`expires_at`) plus `created`. Errors carry `detail = {"code": "auth.*", "message": "…"}` with the
message localised through `server/modules/localization.py` in the requested language.

- **Identifier**: lower-cased after Unicode NFKC; a bare username gets the first allowed domain
  appended (`ada` → `ada@sabanciuniv.edu`). The normalised e-mail is the account's `username`.
- **Allowed domains**: `ACCOUNT_EMAIL_DOMAINS` (comma separated, default `sabanciuniv.edu`).
  The restriction applies to account *creation*.
- **Password policy** (NIST SP 800-63B §3.1.1.2): 8–128 characters, no composition rules,
  refusal of a built-in list of very common passwords, single repeated characters, and passwords
  equal to the e-mail or its local part. The policy is checked only when an account is created.
- **Storage**: the existing MongoDB `users` collection (`username`, `email`, `role="student"`,
  `password_hash`, `created_at`, `email_verified=false`). Hash format
  `scrypt$v1$n=16384,r=8,p=1$<salt>$<digest>` with a random 16-byte salt and constant-time
  comparison; the `v1` prefix allows re-hashing to a stronger scheme on a later sign-in.
- **Concurrency**: creation is one `$setOnInsert` upsert; of two simultaneous first sign-ins
  with different passwords, exactly one creates the account and the other fails verification.
- **Rate limiting**: the same per-account and per-network window as `/auth/login`
  (`LOGIN_ATTEMPTS_PER_MINUTE`), keyed by the normalised e-mail, applied before any lookup.
  Unlike `/auth/login`, the admin account is not exempt here.
- **Demo accounts**: `STUDENT_USERNAME` / `ADMIN_USERNAME` from the environment still sign in
  through this route (and through the unchanged `/auth/login`). They never get a Mongo password
  document; a legacy `users` document without a hash cannot be claimed through this route.
- **Daily allowance**: every student account, including newly created ones, has the per-student
  daily question allowance. Only `ADMIN_USERNAME` is exempt.
- Passwords and hashes are never logged, returned, or echoed in errors.

## Known limitations (must be closed before production)

1. **No e-mail ownership verification.** Anyone can create an account for any well-formed
   `@sabanciuniv.edu` address they do not own, and the real owner would then be locked out.
   The domain check proves the shape of the address, not ownership.
2. **Sabancı SSO is the intended production path.** The university identity provider (SAML/OIDC)
   should replace local passwords; this flow is a local/pilot stand-in.
3. **Account enumeration.** A unified continue step necessarily reveals whether an address has an
   account (wrong password vs. account created). The login rate limit bounds probing, but does not
   remove it.
4. **No password reset or change yet**, and no session revocation beyond token expiry
   (`AUTH_TOKEN_TTL_SECONDS`).
5. **Passkeys** are not implemented; the web form only carries `autocomplete="username webauthn"`
   markup so a later WebAuthn step can use conditional UI.
