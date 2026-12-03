PYTHON ?= python3
VENV ?= .venv
BIN := $(VENV)/bin
PY := $(BIN)/python

.PHONY: install test lint fmt typecheck coverage check ui ui-install version clean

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

check: lint typecheck coverage

version:
	$(PY) -m stow --version

clean:
	rm -rf $(VENV) .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov build dist
