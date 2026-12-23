"""Makes an existing account an administrator. Needed once, for the first one:

  docker compose exec auth python -m app.make_admin sara@example.com

After that, administrators change roles with PATCH /api/users/{id}/role.
"""

import sys

from app import accounts
from app.config import settings
from app.database import Begin, engine


def make_admin(email: str, begin: Begin) -> bool:
    with begin() as connection:
        user = accounts.find_by_email(connection, email.strip().lower())
        if user is None:
            return False
        accounts.change(connection, user["user_id"], {"role": settings.admin_role})
        return True


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m app.make_admin <email>")
    if not make_admin(sys.argv[1], engine.begin):
        sys.exit("no account has this email: register it first")
    print("Done. Sign in again to get a token with the new role.")
