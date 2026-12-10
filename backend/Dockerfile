# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie AS kokoro
COPY scripts/install_kokoro.py /tmp/install_kokoro.py
RUN python /tmp/install_kokoro.py --directory /opt/kokoro

FROM python:3.13-slim-trixie
COPY --from=ghcr.io/astral-sh/uv:0.12.0 /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential pkg-config libcairo2-dev libpango1.0-dev \
    ffmpeg fonts-dejavu-core dvisvgm texlive-latex-extra texlive-fonts-recommended \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    IMAGEIO_FFMPEG_EXE=/usr/bin/ffmpeg \
    ANIMIND_KOKORO_MODEL_DIR=/opt/kokoro \
    ANIMIND_DATABASE_URL=/data/animind.db \
    ANIMIND_MEDIA_DIR=/data/media
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev
COPY --from=kokoro /opt/kokoro /opt/kokoro
COPY alembic.ini ./
COPY app ./app
COPY assets ./assets
RUN useradd --create-home --uid 10001 animind && install -d -o animind -g animind /data
USER animind
EXPOSE 8000
VOLUME ["/data"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
