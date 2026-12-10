.DEFAULT_GOAL := development

SHELL := /bin/sh
PYTHON ?= python3
NPM ?= npx --yes npm@10.8.2

include Makefile.dev
include Makefile.start
include Makefile.tablebase-download

.PHONY: setup development build self-play test lint format clean

setup:
	$(PYTHON) -m pip install --require-hashes -r backend/requirements.txt
	$(PYTHON) -m pip install --require-hashes -r scripts/self_play/requirements.txt
	$(PYTHON) -m playwright install chromium
	$(NPM) --prefix frontend ci

development: dev

build:
	$(NPM) --prefix frontend run build

self-play:
	@test -n "$(SELF_PLAY_TRANSCRIPT_PATH)" || { echo "Set SELF_PLAY_TRANSCRIPT_PATH to the transcript destination." >&2; exit 2; }
	@test -n "$(SELF_PLAY_DASHBOARD_TEMPLATE_PATH)" || { echo "Set SELF_PLAY_DASHBOARD_TEMPLATE_PATH to the backend's dashboard template file." >&2; exit 2; }
	$(MAKE) build
	$(PYTHON) -m scripts.self_play --transcript-destination "$(SELF_PLAY_TRANSCRIPT_PATH)" --dashboard-template-path "$(SELF_PLAY_DASHBOARD_TEMPLATE_PATH)"

test:
	$(PYTHON) -m pytest

lint:
	$(PYTHON) -m ruff check backend
	$(NPM) --prefix frontend run lint

format:
	$(PYTHON) -m ruff format backend
	$(NPM) --prefix frontend run format

clean:
	rm -rf frontend/dist .pytest_cache .ruff_cache
	find backend -type d -name __pycache__ -prune -exec rm -rf {} +
