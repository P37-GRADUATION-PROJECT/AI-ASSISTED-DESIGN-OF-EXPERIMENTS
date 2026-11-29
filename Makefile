.PHONY: install install-engine test lint run

# Use the project's virtual environment when it exists, so the commands work
# without activating it first (the system Python lacks the dependencies).
PY := $(if $(wildcard .venv/bin/python),.venv/bin/python,python)

install:
	$(PY) -m pip install -r requirements-dev.txt

install-engine:
	$(PY) -m pip install -r requirements-engine.txt

test:
	$(PY) -m pytest

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

run:
	$(PY) -m uvicorn app.main:app --reload
