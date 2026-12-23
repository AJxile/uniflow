# Auth service

Owner: Islem. Port 8001, database `auth_db`. Accounts, login and roles.

## Login token (for every service)

A JWT signed with `JWT_SECRET` (HS256), valid for 60 minutes. The website sends it as
`Authorization: Bearer <token>`. To check it, copy `services/booking/app/security.py`.

| Claim | Meaning |
|---|---|
| `sub` | the user id (a UUID, as text) |
| `role` | `student`, `professor` or `admin`, exactly these names |
| `aud` | always `uniflow` |
| `iat`, `exp` | when it was made and when it expires |

This is the same format Equipment and Analytics already used as a placeholder, so they
accept these tokens without changes. A token can't be taken back before it expires: a new
role counts from the next login.

## Endpoints

| Endpoint | Who | What |
|---|---|---|
| `POST /api/auth/register` | anyone | new account, always as `student`; `409` if the email is taken |
| `POST /api/auth/login` | anyone | `{"access_token": ..., "token_type": "bearer", "expires_in": 3600}`; `401` if wrong |
| `GET /api/users/me` | signed in | your account |
| `PATCH /api/users/me` | signed in | change your name |
| `GET /api/users` | admin | all accounts |
| `PATCH /api/users/{id}/role` | admin | change someone else's role |

The first administrator registers normally, then:

```bash
docker compose exec auth python -m app.make_admin sara@example.com
```

## Security

- Passwords are stored only as Argon2id hashes.
- A wrong password and an unknown email get the same answer, and take about as long.
- Nobody can choose their own role when signing up.
- Not done: limiting repeated login attempts.

## Messages

`UserRegistered` and `UserUpdated` go to `campus.events` through the outbox. The payload is
only `user_id` and `role`: no name or email, to keep personal data out of Kafka.
