"""A member removed from Kinwall: their entities go unavailable, and their device can be removed."""
from homeassistant.const import CONF_API_KEY, CONF_URL, STATE_UNAVAILABLE
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kinwall import async_remove_config_entry_device
from custom_components.kinwall.const import DOMAIN

BASE_URL = "http://kinwall.local:8080"
ALEX = {"id": "alex", "name": "Alex", "kind": "person", "grownUp": True, "pointsToday": 1, "pointsWeek": 2}
SAM = {"id": "sam", "name": "Sam", "kind": "person", "grownUp": True, "pointsToday": 3, "pointsWeek": 4}
SAM_ENTITIES = ("sensor.sam_points_today", "sensor.sam_points_this_week", "sensor.sam_chores_remaining_today", "todo.sam", "calendar.sam")


def _mock(aioclient_mock, rev, members, members_status=200):
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE_URL}/api/rev", json={"rev": rev})
    aioclient_mock.get(f"{BASE_URL}/api/settings", json={})
    aioclient_mock.get(f"{BASE_URL}/api/members", json=members, status=members_status)
    for path in ("calendars", "events", "chores", "chores/day", "lists"):
        aioclient_mock.get(f"{BASE_URL}/api/{path}", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/displays/night-screen", status=404)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", json={"id": "wh1"})


async def _setup(hass, aioclient_mock):
    _mock(aioclient_mock, 1, [ALEX, SAM])
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "key"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, hass.data[DOMAIN][entry.entry_id]


def _device(hass, entry, key):
    return dr.async_get(hass).async_get_device(identifiers={(DOMAIN, f"{entry.entry_id}_{key}")})


async def test_a_removed_members_entities_are_unavailable_not_unknown(hass, aioclient_mock):
    entry, coordinator = await _setup(hass, aioclient_mock)
    assert hass.states.get("sensor.sam_points_today").state == "3"
    _mock(aioclient_mock, 2, [ALEX])
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    for entity_id in SAM_ENTITIES:
        assert hass.states.get(entity_id).state == STATE_UNAVAILABLE, entity_id
    assert hass.states.get("sensor.alex_points_today").state == "1"
    assert hass.states.get("todo.family").state != STATE_UNAVAILABLE  # Anyone's chores aren't a member's


async def test_only_a_removed_members_device_can_be_removed(hass, aioclient_mock):
    entry, coordinator = await _setup(hass, aioclient_mock)
    sam, alex, family = _device(hass, entry, "sam"), _device(hass, entry, "alex"), _device(hass, entry, "family")
    assert not await async_remove_config_entry_device(hass, entry, sam)  # Sam is still in Kinwall
    _mock(aioclient_mock, 2, [ALEX])
    await coordinator.async_refresh()
    assert await async_remove_config_entry_device(hass, entry, sam)
    assert not await async_remove_config_entry_device(hass, entry, alex)
    assert not await async_remove_config_entry_device(hass, entry, family)


async def test_no_device_is_removable_while_kinwall_cannot_be_read(hass, aioclient_mock):
    entry, coordinator = await _setup(hass, aioclient_mock)
    _mock(aioclient_mock, 2, [ALEX])
    await coordinator.async_refresh()
    _mock(aioclient_mock, 3, [], members_status=500)
    await coordinator.async_refresh()
    assert not coordinator.last_update_success
    assert not await async_remove_config_entry_device(hass, entry, _device(hass, entry, "sam"))
