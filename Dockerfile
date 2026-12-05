# Dockerfile — the app as one small image.
# Build:  docker build -t hr-infra-tracker .
# Run:    docker compose up -d        (see compose.yaml)

# "slim" = Debian with only the basics: ~50 MB instead of ~400 MB for the full image.
FROM python:3.13-slim

# Don't write .pyc files; print logs immediately (so `docker logs` shows them live).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HRINFRA_DB=/app/var/hrinfra.db

WORKDIR /app

# A normal user, so a bug in the app can't act as root inside the container.
# uid 1000 matches the first user on Fedora, so files it writes into the
# bind-mounted data/ folder are owned by you on the host.
RUN useradd --create-home --uid 1000 app

# Requirements FIRST, code second. Docker caches each step: if you only edit
# Python code, this slow pip step is reused instead of re-downloading packages.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=app:app . .
RUN mkdir -p /app/var && chown app:app /app/var
USER app

EXPOSE 8000

# Docker marks the container "unhealthy" if the API stops answering.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/sources', timeout=4)"

# Build the database from data/*.csv, then start the web server.
# 0.0.0.0 = listen on the container's network (127.0.0.1 would be unreachable from Caddy).
CMD ["sh", "-c", "python3 load_seed.py && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]
