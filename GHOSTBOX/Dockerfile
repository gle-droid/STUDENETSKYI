FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Fonts for menu banners and .fakechat pictures (text + colour emoji)
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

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

VOLUME ["/app/storage", "/app/logs"]
CMD ["python", "-m", "app"]
