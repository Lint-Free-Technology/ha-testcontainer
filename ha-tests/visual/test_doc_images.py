"""Generate and verify documentation images and animations from scenario YAML files.

Any scenario that declares a ``doc_image:`` or ``doc_animation:`` key participates
in doc asset generation.  See ``scenario_runner.py`` for full documentation of
the schema and supported keys.

Scenarios are loaded from two locations:

* ``ha-tests/visual/scenarios/`` — regular test scenarios that *also* declare
  ``doc_image:`` and/or ``doc_animation:``.
* ``docs/scenarios/`` — documentation-asset-only scenarios.

Usage
-----

.. code-block:: bash

    # Makefile aliases (recommended)
    make ha-tests-visual        # run all visual tests including doc images
    make ha-tests-update-snapshots  # regenerate ALL doc images (overwrite existing)

    # Or run pytest directly
    pytest ha-tests/visual/test_doc_images.py
    DOC_IMAGE_UPDATE=1 pytest ha-tests/visual/test_doc_images.py

    # Single image by scenario id
    pytest ha-tests/visual/test_doc_images.py -k card_basic_style
"""

from __future__ import annotations

import pytest
from ha_testcontainer import HATestContainer
from playwright.sync_api import Page

from ha_testcontainer.visual.scenario_runner import (
    capture_doc_animation,
    capture_doc_image,
    clear_scenario,
    fail_on_console_errors,
    goto_scenario,
    load_all_doc_image_scenarios,
    push_scenario,
    reset_theme,
    run_interactions,
    set_theme,
)

# ---------------------------------------------------------------------------
# Collect scenarios that declare a doc_image: or doc_animation: key.
# ---------------------------------------------------------------------------

_DOC_SCENARIOS = load_all_doc_image_scenarios()
_DOC_SCENARIO_IDS = [s["id"] for s in _DOC_SCENARIOS]
_DOC_SCENARIO_MAP = {s["id"]: s for s in _DOC_SCENARIOS}


# ---------------------------------------------------------------------------
# Parametrised test
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("scenario_id", _DOC_SCENARIO_IDS)
def test_doc_image(
    scenario_id: str,
    ha: HATestContainer,
    ha_scenario_page,
    ha_url: str,
    ha_lovelace_url_path: str,
) -> None:
    """Capture and verify documentation assets for a scenario.

    The test pushes the scenario's card configuration to the shared
    ``lovelace-tests`` Lovelace dashboard, navigates to it, runs any declared
    interactions (setup and post-navigation), then calls
    :func:`capture_doc_image` and :func:`capture_doc_animation` to produce
    the requested documentation assets and compare them against the on-disk
    files.

    The test fails when a captured asset differs from the stored file beyond
    the configured ``threshold``.  Run with ``DOC_IMAGE_UPDATE=1`` to
    regenerate all doc assets.
    """
    scenario = _DOC_SCENARIO_MAP[scenario_id]
    theme = scenario.get("theme")

    with ha_scenario_page(scenario) as ha_page, fail_on_console_errors(ha_page, scenario):
        push_scenario(ha, ha_lovelace_url_path, scenario)
        if theme:
            set_theme(ha, theme)

        try:
            run_interactions(ha_page, scenario, ha=ha, key="setup")
            goto_scenario(ha_page, ha_url, ha_lovelace_url_path, scenario["view_path"])
            run_interactions(ha_page, scenario, ha=ha)
            capture_doc_image(ha_page, scenario, ha=ha)
            capture_doc_animation(ha_page, scenario, ha=ha)
        finally:
            run_interactions(ha_page, scenario, ha=ha, key="teardown")
            if theme:
                reset_theme(ha)
            clear_scenario(ha, ha_lovelace_url_path)
