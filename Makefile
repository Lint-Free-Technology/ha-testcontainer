.PHONY: setup fetch-plugin list-releases list-plugin-releases install test test-visual test-versions update-snapshots up down clean ha-tests ha-tests-visual ha-tests-update-snapshots ha-tests-doc-audit ha-tests-up

PYTHON ?= python3

# The component to fetch when running `make setup`.
# This must be supplied on the command line — there is no default because
# ha-testcontainer is generic and not tied to any specific component.
# Usage:  make setup COMPONENT=owner/repo
#         make setup COMPONENT=owner/repo VERSION=5.3.1
COMPONENT ?=

# Optional overrides for ha-tests targets (consumers pass these in):
#   HA_SETUP_INTEGRATION — integration domain to auto-configure (e.g. uix)
#   HA_INTEGRATIONS_YAML — integrations.yaml to auto-download integrations + setup flows
#   HA_EXTRA_CONFIG_DIR  — component-specific ha-config additions to merge
#   HA_PLUGINS_YAML      — alternative plugins.yaml path
HA_SETUP_INTEGRATION ?=
HA_INTEGRATIONS_YAML ?=
HA_EXTRA_CONFIG_DIR ?=
HA_PLUGINS_YAML ?=

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

## Fetch the latest release of COMPONENT into custom_components/
## Usage:  make setup COMPONENT=owner/repo
##         make setup COMPONENT=owner/repo VERSION=x.y.z
setup:
ifeq ($(COMPONENT),)
	$(error COMPONENT is required. Usage: make setup COMPONENT=owner/repo [VERSION=x.y.z])
endif
	$(PYTHON) scripts/fetch_component.py $(COMPONENT) $(VERSION)

## List releases for COMPONENT
## Usage:  make list-releases COMPONENT=owner/repo
list-releases:
	$(PYTHON) scripts/fetch_component.py $(COMPONENT) --list

## Download a frontend dashboard plugin (JS) and register it as a Lovelace resource
## Usage:  make fetch-plugin PLUGIN=owner/repo
##         make fetch-plugin PLUGIN=owner/repo VERSION=1.2.3
fetch-plugin:
	$(PYTHON) scripts/fetch_plugin.py $(PLUGIN) $(VERSION)

## List available releases for a dashboard plugin
## Usage:  make list-plugin-releases PLUGIN=owner/repo
list-plugin-releases:
	$(PYTHON) scripts/fetch_plugin.py $(PLUGIN) --list

## Install Python dependencies (test extras). Include playright dependencies in codespace
install:
	pip install -e ".[test]"
	@if [ "$$(uname)" = "Linux" ]; then \
		if [ "$$CODESPACES" = "true" ] || sudo -n true 2>/dev/null; then \
			echo "Linux environment with package-install privileges detected. Installing Chromium with system dependencies..."; \
			playwright install --with-deps chromium; \
		else \
			echo "Linux detected without passwordless sudo. Installing Chromium only..."; \
			playwright install chromium; \
		fi \
	else \
		echo "Installing Chromium..."; \
		playwright install chromium; \
	fi

# ---------------------------------------------------------------------------
# Tests (ha-testcontainer's own unit, stable-integration, and visual tests)
# ---------------------------------------------------------------------------

## Run unit tests and one stable Home Assistant integration container (no browser)
test:
	pytest tests/ -v -m "not version_matrix" --ignore=tests/visual

## Run visual (Playwright) tests — requires setup + install
test-visual:
	pytest tests/visual/ -v

## Run the Home Assistant version matrix (stable, beta, dev; slow)
test-versions:
	pytest tests/test_container.py -v -m version_matrix

## Refresh all visual baselines (overwrite existing PNGs)
update-snapshots:
	SNAPSHOT_UPDATE=1 pytest tests/visual/ -v

# ---------------------------------------------------------------------------
# ha-tests — portable Lovelace/visual test suite
# ---------------------------------------------------------------------------
# These targets run the ha-tests/ suite.  Consumers can pass Make variables
# to customise the environment (see top of Makefile for variable docs).
#
_HA_TESTS_ENV = \
  $(if $(HA_SETUP_INTEGRATION),HA_SETUP_INTEGRATION=$(HA_SETUP_INTEGRATION)) \
  $(if $(HA_INTEGRATIONS_YAML),HA_INTEGRATIONS_YAML=$(HA_INTEGRATIONS_YAML)) \
  $(if $(HA_EXTRA_CONFIG_DIR),HA_EXTRA_CONFIG_DIR=$(HA_EXTRA_CONFIG_DIR)) \
  $(if $(HA_PLUGINS_YAML),HA_PLUGINS_YAML=$(HA_PLUGINS_YAML))

## Run non-visual ha-tests (doc audit, import checks)
ha-tests:
	$(_HA_TESTS_ENV) pytest ha-tests/ --ignore=ha-tests/visual -v

## Run visual (Playwright) ha-tests
ha-tests-visual:
	$(_HA_TESTS_ENV) pytest ha-tests/visual/ -v

## Refresh all ha-tests snapshot baselines
ha-tests-update-snapshots:
	$(_HA_TESTS_ENV) SNAPSHOT_UPDATE=1 pytest ha-tests/visual/ -v

## Run doc-image audit (set DOCS_SOURCE_DIR to point at your docs)
ha-tests-doc-audit:
	$(_HA_TESTS_ENV) pytest ha-tests/test_doc_audit.py -v

## Start a persistent HA container for fast iterative ha-tests development
ha-tests-up:
	$(_HA_TESTS_ENV) $(PYTHON) ha-tests/ha_server.py

# ---------------------------------------------------------------------------
# Local dev server
# ---------------------------------------------------------------------------

## Start HA locally with docker compose
up:
	docker compose up

## Stop local HA
down:
	docker compose down

# ---------------------------------------------------------------------------
# Housekeeping
# ---------------------------------------------------------------------------

## Remove all downloaded custom components, plugins, pytest cache, and snapshot actuals
clean:
	find custom_components -mindepth 1 -maxdepth 1 -type d -exec rm -rf {} +
	find ha-config/www/dashboard -mindepth 1 -maxdepth 1 -type d -exec rm -rf {} + 2>/dev/null || true
	rm -rf .pytest_cache __pycache__ tests/__pycache__ tests/visual/__pycache__
	find tests/visual/snapshots -name "*.actual.png" -delete
	find ha-tests/visual/snapshots -name "*.actual.png" -delete 2>/dev/null || true
