PYTHON ?= python3
VENV ?= .venv
BIN := $(VENV)/bin
PY := $(BIN)/python

.PHONY: install test lint fmt typecheck coverage check check-all ui ui-install desktop standalone docker-build docker-up docker-down docker-logs screenshots version clean

install:
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install --upgrade pip
	$(BIN)/pip install -e ".[dev]"

test:
	$(BIN)/pytest

lint:
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .

fmt:
	$(BIN)/ruff check --fix .
	$(BIN)/ruff format .

typecheck:
	$(BIN)/mypy

coverage:
	$(BIN)/pytest --cov=stow --cov-report=term-missing --cov-fail-under=85

ui:
	$(BIN)/pytest -m ui -o addopts="-q --strict-markers"

ui-install:
	$(PY) -m playwright install chromium

desktop:
	$(BIN)/stow-desktop

standalone:
	$(PY) scripts/fetch_ffmpeg.py
	STOW_BUNDLED_FFMPEG=vendor/ffmpeg $(BIN)/pyinstaller --clean --noconfirm stow.spec
	$(PY) scripts/smoke_standalone.py dist/Stow

check: lint typecheck coverage

check-all: check ui

docker-build:
	docker build -t stow:local .

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

docker-logs:
	docker compose logs -f stow

screenshots:
	$(PY) scripts/make_screenshots.py

version:
	$(PY) -m stow --version

clean:
	rm -rf $(VENV) .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov build dist
