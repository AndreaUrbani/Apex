.PHONY: setup demo live preflight test lint check sync-db release-check

setup:
	./scripts/setup.sh

demo:
	./scripts/start-demo.sh

live:
	./scripts/start-local.sh

preflight:
	./scripts/check-live-source.py

test:
	.venv/bin/python -m pytest

lint:
	pnpm lint

check:
	.venv/bin/python -m pytest
	pnpm lint
	pnpm test

sync-db:
	./scripts/sync-f1-database.py

release-check:
	./scripts/check-public-release.sh --audit
