PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

.PHONY: run test check

run:
	$(PYTHON) -m app

test:
	$(PYTHON) -m pytest -q

check:
	$(PYTHON) -m ruff check app tests
	$(PYTHON) -m ruff format --check app tests
	$(PYTHON) -m mypy app tests
