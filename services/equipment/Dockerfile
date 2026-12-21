FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
# Copied before the code, so a code change doesn't reinstall the libraries.
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore -r requirements.txt
COPY alembic.ini .
COPY migrations ./migrations
COPY app ./app

# PostgreSQL 17 for the tests, like docker-compose.yml. A stage of its own, so
# it is installed once and not again after every code change.
FROM python:3.12-slim AS test-tools
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-17 \
  && rm -rf /var/lib/apt/lists/*

# Tests: docker build --target test --output type=cacheonly --progress=plain services/equipment
FROM test-tools AS test
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY --from=base /usr/local /usr/local
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore -r requirements-dev.txt
COPY --from=base /srv ./
COPY tests ./tests
# The test database lives in memory and disappears afterwards.
RUN --mount=type=tmpfs,target=/pgtest \
  chown postgres /pgtest \
  && cd /pgtest \
  && export PATH="$PATH:/usr/lib/postgresql/17/bin" \
  && runuser -u postgres -- initdb -D /pgtest/data -A trust > /dev/null \
  && runuser -u postgres -- pg_ctl -D /pgtest/data -o "-c fsync=off" -l /pgtest/log -w start \
  && cd /srv \
  && TEST_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1/postgres \
     python -m pytest -q -p no:cacheprovider

# The image that runs. Last, so it is the default.
FROM base AS runtime
# Don't run as root inside the container.
RUN useradd --system --no-create-home app
USER app
EXPOSE 8004
HEALTHCHECK --interval=10s --timeout=8s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8004/health/ready', timeout=7)"]
# Create or update the tables first. "exec" lets uvicorn receive stop signals.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8004"]
