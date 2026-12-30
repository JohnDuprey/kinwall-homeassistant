"""Kinwall 1.x school-days-only chores: on a day with no school /api/chores/day marks them `optional: true`.

An optional chore can still be ticked for points, but it is never left to do, so it must not count in
the remaining sensor or the to-do list's open items (that count is the to-do entity's state).
"""
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kinwall.const import DOMAIN

BASE_URL = "http://kinwall.local:8080"
MEMBERS = [{"id": "avery", "name": "Avery", "kind": "person", "grownUp": False, "pointsToday": 0, "pointsWeek": 0}]


def _chore(cid, completed, **extra):
    return {"id": cid, "title": cid, "memberId": "avery", "points": 5, "completed": completed, **extra}


DAY = [
    _chore("required", False, optional=False),
    _chore("no_field", False),  # an older server sends no `optional` at all
    _chore("optional", False, optional=True),
    _chore("optional_ticked", True, optional=True),
]


async def _setup(hass, aioclient_mock, day):
    aioclient_mock.get(f"{BASE_URL}/api/rev", json={"rev": 1})
    aioclient_mock.get(f"{BASE_URL}/api/settings", json={})
    aioclient_mock.get(f"{BASE_URL}/api/members", json=MEMBERS)
    aioclient_mock.get(f"{BASE_URL}/api/routine-mode/avery", status=404)
    aioclient_mock.get(f"{BASE_URL}/api/chores/day", json=day)
    aioclient_mock.get(f"{BASE_URL}/api/chores", json=[{k: v for k, v in c.items() if k not in ("completed", "optional")} for c in day])
    for path in ("calendars", "events", "lists"):
        aioclient_mock.get(f"{BASE_URL}/api/{path}", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/displays/night-screen", status=404)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", json={"id": "wh1"})
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "key"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    return lambda domain, uid: hass.states.get(registry.async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{uid}"))


async def test_optional_chores_are_not_left_to_do(hass, aioclient_mock):
    state = await _setup(hass, aioclient_mock, DAY)

    # required and no_field are left; the optional ones are not, ticked or not
    assert state("sensor", "sensor_avery_chores_remaining_today").state == "2"
    assert state("todo", "todo_avery").state == "2"

    items = await hass.services.async_call(
        "todo", "get_items", {"entity_id": state("todo", "todo_avery").entity_id}, blocking=True, return_response=True
    )
    uids = sorted(i["uid"] for i in items[state("todo", "todo_avery").entity_id]["items"])
    assert uids == ["no_field", "optional_ticked", "required"]  # unticked optional is left out, ticked stays as done

    assert state("binary_sensor", "chore_optional").attributes["optional"] is True
    assert state("binary_sensor", "chore_optional_ticked").state == "on"
    assert state("binary_sensor", "chore_required").attributes["optional"] is False
    assert state("binary_sensor", "chore_no_field").attributes["optional"] is False


async def test_without_the_field_every_open_chore_is_left(hass, aioclient_mock):
    state = await _setup(hass, aioclient_mock, [_chore("a", False), _chore("b", False), _chore("c", True)])
    assert state("sensor", "sensor_avery_chores_remaining_today").state == "2"
    assert state("todo", "todo_avery").state == "2"
