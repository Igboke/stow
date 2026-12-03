# syntax=docker/dockerfile:1

FROM python:3.12-alpine AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --upgrade pip \
 && /opt/venv/bin/pip install .

FROM python:3.12-alpine AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    STOW_HOST=0.0.0.0 \
    STOW_PORT=8080 \
    STOW_DATA_DIR=/data \
    STOW_DOWNLOAD_DIR=/downloads

RUN apk add --no-cache ca-certificates ffmpeg libstdc++ su-exec tzdata \
 && adduser -D -u 1000 -h /home/stow stow \
 && mkdir -p /data /downloads \
 && chown -R stow:stow /data /downloads

COPY --from=builder /opt/venv /opt/venv
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

LABEL org.opencontainers.image.title="Stow" \
      org.opencontainers.image.description="A local-first YouTube video and playlist downloader" \
      org.opencontainers.image.licenses="MIT"

WORKDIR /home/stow
EXPOSE 8080
ENTRYPOINT ["docker-entrypoint.sh"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('STOW_PORT', '8080') + '/api/health', timeout=3)"

CMD ["stow", "serve"]
