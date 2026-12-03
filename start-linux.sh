#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
PORT="${STOW_PORT:-8080}"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is required. Install Docker Desktop or Docker Engine first."
  echo "https://www.docker.com/products/docker-desktop/"
  exit 1
fi

docker compose up -d --build

printf 'Waiting for Stow'
for _ in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
    echo
    break
  fi
  printf '.'
  sleep 1
done

if ! curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
  echo
  echo "Stow did not become healthy. Run: docker compose logs stow"
  exit 1
fi

if command -v xdg-open >/dev/null 2>&1; then
  xdg-open "http://127.0.0.1:${PORT}" >/dev/null 2>&1 || true
else
  echo "Open http://127.0.0.1:${PORT} in your browser."
fi
