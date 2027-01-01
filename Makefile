.PHONY: help install lint format test demo policy-test eval gate roadmap docs check serve evidence clean

PY ?= python

help:  ## show targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-14s %s\n", $$1, $$2}'

install:  ## install the package with dev tools (use a virtualenv)
	$(PY) -m pip install -e ".[dev]"

lint:  ## ruff lint + format check
	ruff check .
	ruff format --check .

format:  ## auto-format
	ruff check . --fix
	ruff format .

test:  ## unit and integration tests with coverage
	pytest --cov=agentplatform --cov-report=term-missing --cov-fail-under=90

demo:  ## the control plane end to end: onboarding, delegation, attacks, blast radius, kill switch
	agentctl demo

policy-test:  ## run config/policy-tests.yaml
	agentctl policy test

eval:  ## every suite; writes reports/latest and refreshes the README results
	agentctl eval run --update-readme

gate:  ## the release gate on the latest report
	agentctl eval gate

roadmap:  ## score the backlog and render docs/product/roadmap.md
	agentctl product roadmap

docs:  ## regenerate generated docs (reach diagrams, OpenAPI contract)
	agentctl docs

check: lint test gate  ## everything CI checks
	agentctl product roadmap --check
	agentctl docs --check

serve:  ## the control plane API on :8090 with dev tokens enabled (development only)
	agentctl serve --dev --with-examples

evidence:  ## re-import customer-zero evidence from a sibling capital-markets-genai-platform checkout
	$(PY) scripts/import_evidence.py ../capital-markets-genai-platform/reports/latest/report.json

clean:  ## remove caches
	rm -rf .pytest_cache .ruff_cache .coverage htmlcov
