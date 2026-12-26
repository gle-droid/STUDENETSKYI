FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# ffmpeg turns .sound clips into voice messages and makes what .say and .mic send;
# without its rubberband filter the voices of .say would fail, so the build stops instead
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && ffmpeg -hide_banner -filters | grep -w rubberband

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini pyproject.toml ./
COPY migrations ./migrations
COPY app ./app

RUN useradd --system --uid 10001 ghostbox \
    && mkdir -p storage logs \
    && chown -R ghostbox:ghostbox storage logs
USER ghostbox

# Persistent data lives in /app/storage: mount a volume there (docker-compose does;
# on Railway add a volume at /app/storage and set RAILWAY_RUN_UID=0 so it is writable).
CMD ["python", "-m", "app"]
