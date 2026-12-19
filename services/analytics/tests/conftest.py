import os

# Unit tests run without a database: nothing listens on port 1.
os.environ.update(
    DB_HOST="127.0.0.1",
    DB_PORT="1",
    DB_NAME="analytics_db",
    DB_USER="analytics_user",
    DB_PASSWORD="test",
)
