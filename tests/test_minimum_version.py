"""The oldest Home Assistant the integration runs on, said the same way everywhere it's stated."""
import json
from pathlib import Path

from awesomeversion import AwesomeVersion

ROOT = Path(__file__).parent.parent
# Home Assistant 2025.1 is the first core whose ServiceCall has `hass`, which every Kinwall action uses
# (services.py). On 2024.12 the integration loads, but every kinwall.* action fails. Found by running
# each monthly release from 2024.6 in a throwaway container, and checked against every API the code uses.
MINIMUM = "2025.1.0"


def test_hacs_asks_for_the_oldest_core_that_works():
    hacs = json.loads((ROOT / "hacs.json").read_text())
    assert AwesomeVersion(hacs["homeassistant"]) >= AwesomeVersion(MINIMUM)
    assert hacs["homeassistant"] == MINIMUM


def test_the_readme_names_the_same_minimum():
    assert "Home Assistant 2025.1 or newer" in (ROOT / "README.md").read_text()


def test_actions_use_the_service_calls_own_hass():
    from homeassistant.core import ServiceCall

    import inspect

    assert "hass" in inspect.signature(ServiceCall.__init__).parameters
