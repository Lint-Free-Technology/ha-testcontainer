"""Shared pytest fixtures for ha-testcontainer tests.

The session-scoped ``ha`` fixture starts one Home Assistant container for the
whole test run and tears it down at the end.  All tests that need a running HA
instance should request ``ha`` (or one of the derived fixtures below).

Environment variables
---------------------
HA_VERSION
    Docker image tag to use.  Defaults to ``stable``.
    Set to ``beta``, ``dev``, or a pinned version such as ``2024.6.0``.
HA_CONFIG_PATH
    Host path to mount as ``/config``.  Defaults to the ``ha-config/``
    directory at the repository root.
HA_CUSTOM_COMPONENTS_PATH
    Host path to mount as ``/config/custom_components``.  Defaults to the
    ``custom_components/`` directory at the repository root.
    Ignored when ``HA_CONFIG_PATH`` is set (the custom_components dir must
    live inside the mounted config tree in that case).
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from ha_testcontainer import HATestContainer, HAVersion

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).parent.parent
HA_CONFIG_DIR = REPO_ROOT / "ha-config"
CUSTOM_COMPONENTS_DIR = REPO_ROOT / "custom_components"

# Runtime files must never be copied from the template config.  In particular,
# copied auth storage would retain previously issued long-lived tokens and make
# a later test run fail before its fixture can start.
_RUNTIME_CONFIG_PATTERNS = (
    ".storage",
    ".HA_VERSION",
    ".ha_run.lock",
    "known_devices.yaml",
    "home-assistant.log",
    "home-assistant.log.*",
    "home-assistant_v2.db*",
    "tts",
    ".cloud",
    "blueprints",
)


def _copy_config_template(source: Path, destination: Path) -> Path:
    """Copy static HA config into an isolated, writable test directory."""
    if source.exists():
        shutil.copytree(
            source,
            destination,
            ignore=shutil.ignore_patterns(*_RUNTIME_CONFIG_PATTERNS),
        )
    else:
        destination.mkdir()
    return destination


# ---------------------------------------------------------------------------
# Session-scoped HA container
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def ha_version() -> str:
    return os.environ.get("HA_VERSION", HAVersion.STABLE)


@pytest.fixture(scope="session")
def ha_config_template_path() -> Path:
    return Path(os.environ.get("HA_CONFIG_PATH", str(HA_CONFIG_DIR)))


@pytest.fixture(scope="session")
def ha_config_path(tmp_path_factory, ha_config_template_path: Path) -> Path:
    """Return a clean per-session copy of the HA configuration template."""
    destination = tmp_path_factory.mktemp("ha-state") / "config"
    return _copy_config_template(ha_config_template_path, destination)


@pytest.fixture()
def isolated_ha_config_path(tmp_path: Path, ha_config_template_path: Path) -> Path:
    """Return a clean config copy for one independent container test."""
    return _copy_config_template(ha_config_template_path, tmp_path / "config")


@pytest.fixture(scope="session")
def ha_custom_components_path() -> Path:
    return Path(os.environ.get("HA_CUSTOM_COMPONENTS_PATH", str(CUSTOM_COMPONENTS_DIR)))


@pytest.fixture(scope="session")
def ha(ha_version: str, ha_config_path: Path, ha_custom_components_path: Path):
    """Session-scoped HATestContainer.

    Mounts an isolated copy of ``ha-config/`` as ``/config`` and
    ``custom_components/`` as ``/config/custom_components``.

    Populate ``custom_components/`` before running tests by using the fetch
    script for any component you want to test, e.g.::

        python scripts/fetch_component.py Lint-Free-Technology/uix
    """
    container = HATestContainer(
        version=ha_version,
        config_path=ha_config_path,
        custom_components_path=ha_custom_components_path,
    )
    container.start()
    yield container
    container.stop()


# ---------------------------------------------------------------------------
# Derived fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def ha_url(ha: HATestContainer) -> str:
    """Base URL of the running HA instance, e.g. ``http://localhost:8123``."""
    return ha.get_url()


@pytest.fixture(scope="session")
def ha_token(ha: HATestContainer) -> str:
    """Long-lived access token for the admin user."""
    return ha.get_token()
