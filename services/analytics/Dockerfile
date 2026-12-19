FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
# Copied before the code, so a code change doesn't reinstall the libraries.
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore -r requirements.txt
COPY app ./app

# Tests: docker build --target test --output type=cacheonly --progress=plain services/analytics
FROM base AS test
COPY requirements-dev.txt .
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore -r requirements-dev.txt
COPY tests ./tests
RUN python -m pytest -q -p no:cacheprovider

# The image that runs. Last, so it is the default.
FROM base AS runtime
# Don't run as root inside the container.
RUN useradd --system --no-create-home app
USER app
EXPOSE 8006
HEALTHCHECK --interval=10s --timeout=8s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8006/health/ready', timeout=7)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8006"]
