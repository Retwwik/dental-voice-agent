"""Let the API's role log in with the password in DATABASE_URL. Run after migrations.

The role itself comes from a migration, which cannot hold a password. Safe to rerun.
"""

from psycopg import sql
from sqlalchemy import make_url

from app.config import UnsafeSettings, settings
from app.db import APP_ROLE, owner_engine


def main() -> None:
    url = make_url(settings.database_url)
    if url.username != APP_ROLE or not url.password:
        raise UnsafeSettings(f"DATABASE_URL must use the {APP_ROLE} role and a password")
    with owner_engine().begin() as connection:
        raw = connection.connection.driver_connection
        # Hashed here, so the password itself never reaches the server or its logs.
        hashed = raw.pgconn.encrypt_password(
            url.password.encode(), APP_ROLE.encode(), b"scram-sha-256"
        )
        raw.execute(
            sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(APP_ROLE), sql.Literal(hashed.decode())
            )
        )
    print(f"{APP_ROLE} can log in")


if __name__ == "__main__":
    main()
