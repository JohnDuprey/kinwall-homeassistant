"""Pet identity is a calendar subject, never a points or Free time participant."""
import pytest

from custom_components.kinwall.members import human_members, is_child


def test_pet_eligibility():
    members = [{"id": "alex", "grownUp": True}, {"id": "maya", "kind": "person", "grownUp": False}, {"id": "mochi", "kind": "pet", "grownUp": False}]
    assert [m["id"] for m in human_members(members)] == ["alex", "maya"]
    assert is_child(members[1])
    assert not is_child(members[2])
    assert len(members) == 3



# --- Upgrading from before pets were left out: the pet's old entities go, a person's stay ---
from homeassistant.config_entries import ConfigEntryState  # noqa: E402
from homeassistant.const import CONF_API_KEY, CONF_URL  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from custom_components.kinwall.const import DOMAIN  # noqa: E402

BASE_URL = "http://kinwall.local:8080"
PEOPLE_AND_PET = [
    {"id": "alex", "name": "Alex", "kind": "person", "grownUp": True, "pointsToday": 1, "pointsWeek": 2},
    {"id": "mochi", "name": "Mochi", "kind": "pet", "grownUp": False, "pointsToday": 0, "pointsWeek": 0},
]
# Before #13 every member, pets too, got these (by unique ID after "<entry_id>_").
OLD_PER_MEMBER = (("sensor", "sensor_{}_points_today"), ("sensor", "sensor_{}_points_week"),
                  ("sensor", "sensor_{}_chores_remaining_today"), ("todo", "todo_{}"))


def _mock(aioclient_mock, members=PEOPLE_AND_PET, members_status=200, members_exc=None):
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE_URL}/api/rev", json={"rev": 1})
    aioclient_mock.get(f"{BASE_URL}/api/settings", json={})
    aioclient_mock.get(f"{BASE_URL}/api/members", json=members, status=members_status, exc=members_exc)
    aioclient_mock.get(f"{BASE_URL}/api/routine-mode/alex", status=404)
    for path in ("calendars", "events", "chores", "chores/day", "lists"):
        aioclient_mock.get(f"{BASE_URL}/api/{path}", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/displays/night-screen", status=404)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", json={"id": "wh1"})


def _old_entities(hass, entry):
    """Registry entries as the integration left them before #13."""
    registry = er.async_get(hass)
    for member in ("alex", "mochi"):
        for domain, pattern in OLD_PER_MEMBER + (("calendar", "calendar_{}"),):
            registry.async_get_or_create(domain, DOMAIN, f"{entry.entry_id}_{pattern.format(member)}", config_entry=entry)


def _kept(hass, entry) -> set[str]:
    return {r.unique_id.removeprefix(f"{entry.entry_id}_") for r in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}


async def test_pet_entities_from_before_pets_were_left_out_are_removed(hass, aioclient_mock):
    _mock(aioclient_mock)
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "key"})
    entry.add_to_hass(hass)
    _old_entities(hass, entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    kept = _kept(hass, entry)
    for _, pattern in OLD_PER_MEMBER:
        assert pattern.format("mochi") not in kept
        assert pattern.format("alex") in kept  # a person's entities, and their history, stay
    assert "calendar_mochi" in kept  # pets keep their calendars
    alex = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_sensor_alex_points_today")
    assert hass.states.get(alex).state == "1"


async def test_nothing_is_removed_when_the_members_cannot_be_read(hass, aioclient_mock):
    _mock(aioclient_mock, members_status=500)
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "key"})
    entry.add_to_hass(hass)
    _old_entities(hass, entry)
    before = _kept(hass, entry)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert _kept(hass, entry) == before


PEOPLE_FROM_AN_OLDER_SERVER = [  # no `kind` at all: everyone is a person
    {"id": "alex", "name": "Alex", "grownUp": True, "pointsToday": 1, "pointsWeek": 2},
    {"id": "mochi", "name": "Mochi", "grownUp": False, "pointsToday": 0, "pointsWeek": 0},
]


@pytest.mark.parametrize(
    ("members", "exc", "loads"),
    [(PEOPLE_FROM_AN_OLDER_SERVER, None, True), ([], None, True), (PEOPLE_AND_PET, TimeoutError(), False)],
    ids=["members without kind", "no members", "members read times out"],
)
async def test_no_person_entity_is_ever_removed(hass, aioclient_mock, members, exc, loads):
    _mock(aioclient_mock, members=members, members_exc=exc)
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "key"})
    entry.add_to_hass(hass)
    _old_entities(hass, entry)
    before = _kept(hass, entry)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert (entry.state is ConfigEntryState.LOADED) is loads
    assert _kept(hass, entry) >= before  # nothing removed: without a pet kind, no member is a pet
