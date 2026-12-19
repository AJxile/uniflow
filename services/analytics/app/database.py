"""Connection to analytics_db."""

from sqlalchemy import URL, create_engine, text

from app.config import settings

engine = create_engine(
    URL.create(
        "postgresql+psycopg",
        username=settings.db_user,
        password=settings.db_password.get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    ),
    # Replace connections that died, for example after a database restart.
    pool_pre_ping=True,
    connect_args={"connect_timeout": 3},
)


def check_database() -> None:
    """Raise SQLAlchemyError if the database can't answer."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
