"""Todo entity: completing an item calls the right Kinwall API endpoint."""
from datetime import date

import pytest

from homeassistant.components.todo import TodoItem, TodoItemStatus

from custom_components.kinwall.coordinator import KinwallCoordinator, KinwallData
from custom_components.kinwall.todo import (
    KinwallChoreList,
    KinwallList,
    _list_item_description,
    _notes_from_description,
    _to_list_todo_item,
)


@pytest.fixture
def expected_lingering_timers() -> bool:
    """These entities run on bare coordinators (no config entry), whose refresh debouncer outlives the test."""
    return True


class _FakeEntry:
    entry_id = "entry1"
    options: dict = {}


# -- pure mapping logic: ListItem -> TodoItem, no hass needed --------------------


def test_meta_line_skips_empty_parts():
    assert _list_item_description({"store": "Aldi", "category": None, "quantity": "2"}, "shopping") == "\U0001f6d2 Aldi · 2"
    assert _list_item_description({}, "shopping") is None
    assert _list_item_description({"notes": "brand matters"}, "shopping") == "brand matters"


def test_meta_line_only_for_shopping_lists():
    assert _list_item_description({"store": "Aldi", "notes": "x"}, "todo") == "x"


def test_notes_plus_meta_combine_with_newline():
    item = {"notes": "get the big one", "store": "Aldi", "category": "Dairy", "quantity": "2"}
    desc = _list_item_description(item, "shopping")
    assert desc == "get the big one\n\U0001f6d2 Aldi · Dairy · 2"


def test_notes_from_description_strips_generated_line():
    desc = "get the big one\n\U0001f6d2 Aldi · Dairy · 2"
    assert _notes_from_description(desc) == "get the big one"
    assert _notes_from_description("\U0001f6d2 Aldi · Dairy") is None
    assert _notes_from_description(None) is None
    assert _notes_from_description("plain notes") == "plain notes"


def test_to_list_todo_item_maps_status_and_due():
    item = _to_list_todo_item(
        {"id": "i1", "title": "Milk", "done": True, "dueDate": "2026-01-05", "store": "Aldi", "category": None, "quantity": None},
        "shopping",
    )
    assert item.uid == "i1"
    assert item.summary == "Milk"
    assert item.status == TodoItemStatus.COMPLETED
    assert item.due == date(2026, 1, 5)
    assert item.description == "\U0001f6d2 Aldi"


def test_to_list_todo_item_open_no_due():
    item = _to_list_todo_item({"id": "i2", "title": "Bread", "done": False, "dueDate": None}, "todo")
    assert item.status == TodoItemStatus.NEEDS_ACTION
    assert item.due is None
    assert item.description is None


async def test_complete_calls_complete_api(hass, aioclient_mock, freezer):
    # 8 PM on March 9 in Home Assistant's timezone (US/Pacific in tests), already March 10 in UTC:
    # the tick is for the household's March 9, the day the list shows.
    freezer.move_to("2026-03-10T04:00:00Z")
    today = "2026-03-09"
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.kinwall.api import KinwallClient

    client = KinwallClient(async_get_clientsession(hass), "http://kinwall.local:8080", "fc_key")
    coordinator = KinwallCoordinator(hass, client, poll_interval=30)
    coordinator.data = KinwallData(
        rev=1,
        members=[{"id": "m1", "name": "Alice"}],
        chores_today=[{"id": "c1", "title": "Dishes", "emoji": "🍽️", "memberId": "m1", "completed": False}],
    )
    coordinator._last_rev = 1  # avoid a full members/calendars/events/chores refetch below

    entity = KinwallChoreList(coordinator, _FakeEntry(), "m1", "Alice")
    entity.hass = hass

    aioclient_mock.post(f"http://kinwall.local:8080/api/chores/c1/complete", json={"ok": True})
    aioclient_mock.get(f"http://kinwall.local:8080/api/rev", json={"rev": 1})
    aioclient_mock.get(f"http://kinwall.local:8080/api/settings", json={})  # a server without feature switches: all on

    await entity.async_update_todo_item(TodoItem(uid="c1", summary="Dishes", status=TodoItemStatus.COMPLETED))

    complete_calls = [c for c in aioclient_mock.mock_calls if c[0] == "POST" and "complete" in str(c[1])]
    assert len(complete_calls) == 1
    assert complete_calls[0][2] == {"date": today, "memberId": "m1"}


def _make_chore_entity(hass, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.kinwall.api import KinwallClient

    client = KinwallClient(async_get_clientsession(hass), "http://kinwall.local:8080", "fc_key")
    coordinator = KinwallCoordinator(hass, client, poll_interval=30)
    coordinator.data = KinwallData(rev=1, members=[{"id": "m1", "name": "Alice"}])
    coordinator._last_rev = 1
    entity = KinwallChoreList(coordinator, _FakeEntry(), "m1", "Alice")
    entity.hass = hass
    aioclient_mock.get("http://kinwall.local:8080/api/rev", json={"rev": 1})
    return entity


def test_chore_lists_cannot_delete_chores(hass):
    """Deleting would archive the chore itself (every day, every person in its group), so
    "Clear completed items" must not be offered on a chore list."""
    from homeassistant.components.todo import TodoListEntityFeature

    coordinator = KinwallCoordinator(hass, None, poll_interval=30)
    entity = KinwallChoreList(coordinator, _FakeEntry(), "m1", "Alice")
    assert not entity.supported_features & TodoListEntityFeature.DELETE_TODO_ITEM
    assert "async_delete_todo_items" not in KinwallChoreList.__dict__


async def test_new_chore_is_due_on_the_households_today(hass, aioclient_mock, freezer):
    freezer.move_to("2026-03-10T04:00:00Z")  # March 9, 8 PM in US/Pacific
    entity = _make_chore_entity(hass, aioclient_mock)
    aioclient_mock.post("http://kinwall.local:8080/api/chores", json={"id": "c9"})
    await entity.async_create_todo_item(TodoItem(summary="Feed the cat", status=TodoItemStatus.NEEDS_ACTION))
    posts = [c for c in aioclient_mock.mock_calls if c[0] == "POST"]
    assert posts[0][2]["dueDate"] == "2026-03-09"


async def test_chore_write_failures_are_home_assistant_errors(hass, aioclient_mock):
    from homeassistant.exceptions import HomeAssistantError

    entity = _make_chore_entity(hass, aioclient_mock)
    aioclient_mock.delete("http://kinwall.local:8080/api/chores/c1/complete", status=404, text='{"error":"not found"}')
    with pytest.raises(HomeAssistantError, match="not found"):
        await entity.async_update_todo_item(TodoItem(uid="c1", summary="Dishes", status=TodoItemStatus.NEEDS_ACTION))
    aioclient_mock.post("http://kinwall.local:8080/api/chores", status=400, text='{"error":"title is required"}')
    with pytest.raises(HomeAssistantError, match="title is required"):
        await entity.async_create_todo_item(TodoItem(summary="", status=TodoItemStatus.NEEDS_ACTION))


async def test_list_write_failures_are_home_assistant_errors(hass, aioclient_mock):
    from homeassistant.exceptions import HomeAssistantError

    entity = _make_list_entity(hass, aioclient_mock, items=[{"id": "a"}])
    aioclient_mock.post("http://kinwall.local:8080/api/lists/l1/items", status=400, text='{"error":"bad item"}')
    aioclient_mock.patch("http://kinwall.local:8080/api/lists/l1/items/a", status=404, text='{"error":"not found"}')
    aioclient_mock.delete("http://kinwall.local:8080/api/lists/l1/items/a", status=404, text='{"error":"not found"}')
    with pytest.raises(HomeAssistantError, match="bad item"):
        await entity.async_create_todo_item(TodoItem(summary="Milk", status=TodoItemStatus.NEEDS_ACTION))
    with pytest.raises(HomeAssistantError, match="not found"):
        await entity.async_update_todo_item(TodoItem(uid="a", summary="Milk", status=TodoItemStatus.COMPLETED))
    with pytest.raises(HomeAssistantError, match="not found"):
        await entity.async_delete_todo_items(["a"])
    with pytest.raises(HomeAssistantError):
        await entity.async_move_todo_item("a", previous_uid="gone")  # an item another device removed


# -- KinwallList: create/update/delete/move call the right Kinwall list endpoints --------


def _make_list_entity(hass, aioclient_mock, kind="shopping", items=None):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.kinwall.api import KinwallClient

    client = KinwallClient(async_get_clientsession(hass), "http://kinwall.local:8080", "fc_key")
    coordinator = KinwallCoordinator(hass, client, poll_interval=30)
    coordinator.data = KinwallData(
        rev=1,
        lists=[{"id": "l1", "name": "Groceries", "kind": kind, "emoji": None}],
        list_items={"l1": items or []},
    )
    coordinator._last_rev = 1

    entity = KinwallList(coordinator, _FakeEntry(), "l1", "Groceries", kind, None)
    entity.hass = hass
    aioclient_mock.get("http://kinwall.local:8080/api/rev", json={"rev": 1})
    aioclient_mock.get(f"http://kinwall.local:8080/api/settings", json={})  # a server without feature switches: all on
    return entity


async def test_create_sends_only_given_fields(hass, aioclient_mock):
    entity = _make_list_entity(hass, aioclient_mock)
    aioclient_mock.post("http://kinwall.local:8080/api/lists/l1/items", json=[{"id": "i1"}])

    await entity.async_create_todo_item(TodoItem(summary="Milk", status=TodoItemStatus.NEEDS_ACTION))

    calls = [c for c in aioclient_mock.mock_calls if c[0] == "POST" and "items" in str(c[1])]
    assert len(calls) == 1
    assert calls[0][2] == {"title": "Milk"}


async def test_update_maps_fields_and_strips_generated_notes_line(hass, aioclient_mock):
    entity = _make_list_entity(hass, aioclient_mock)
    aioclient_mock.patch("http://kinwall.local:8080/api/lists/l1/items/i1", json={"id": "i1"})

    item = TodoItem(
        uid="i1",
        summary="Milk",
        status=TodoItemStatus.COMPLETED,
        due=date(2026, 1, 5),
        description="get the 2%\n\U0001f6d2 Aldi · Dairy",
    )
    await entity.async_update_todo_item(item)

    calls = [c for c in aioclient_mock.mock_calls if c[0] == "PATCH"]
    assert len(calls) == 1
    assert calls[0][2] == {"title": "Milk", "done": True, "dueDate": "2026-01-05", "notes": "get the 2%"}


async def test_delete_calls_api_for_each_uid(hass, aioclient_mock):
    entity = _make_list_entity(hass, aioclient_mock)
    aioclient_mock.delete("http://kinwall.local:8080/api/lists/l1/items/i1", json={"ok": True})
    aioclient_mock.delete("http://kinwall.local:8080/api/lists/l1/items/i2", json={"ok": True})

    await entity.async_delete_todo_items(["i1", "i2"])

    delete_calls = [c for c in aioclient_mock.mock_calls if c[0] == "DELETE"]
    assert len(delete_calls) == 2


async def test_move_posts_full_resulting_order(hass, aioclient_mock):
    items = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    entity = _make_list_entity(hass, aioclient_mock, items=items)
    aioclient_mock.post("http://kinwall.local:8080/api/lists/l1/reorder", json={"ok": True})

    # move "c" to right after "a": a, c, b
    await entity.async_move_todo_item("c", previous_uid="a")

    calls = [c for c in aioclient_mock.mock_calls if c[0] == "POST" and "reorder" in str(c[1])]
    assert len(calls) == 1
    assert calls[0][2] == {"itemIds": ["a", "c", "b"]}


async def test_move_to_start_with_no_previous(hass, aioclient_mock):
    items = [{"id": "a"}, {"id": "b"}]
    entity = _make_list_entity(hass, aioclient_mock, items=items)
    aioclient_mock.post("http://kinwall.local:8080/api/lists/l1/reorder", json={"ok": True})

    await entity.async_move_todo_item("b", previous_uid=None)

    calls = [c for c in aioclient_mock.mock_calls if c[0] == "POST" and "reorder" in str(c[1])]
    assert calls[0][2] == {"itemIds": ["b", "a"]}


def test_chore_todo_item_describes_its_checklist() -> None:
    from custom_components.kinwall.todo import _to_todo_item

    item = _to_todo_item({"id": "c1", "title": "Clean room", "emoji": None, "completed": False, "checklist": {"listId": "l1", "name": "Clean room", "total": 3, "done": 1}})
    assert item.description == "Checklist: Clean room 1/3"
    assert _to_todo_item({"id": "c2", "title": "Bins", "completed": False, "checklist": None}).description is None


def test_api_error_exposes_server_reason() -> None:
    from custom_components.kinwall.api import KinwallApiError

    err = KinwallApiError("POST /x -> 409: ...", 409, '{"error":"Checklist not finished (2 left)","remaining":2}')
    assert err.status == 409 and err.reason == "Checklist not finished (2 left)"
    assert KinwallApiError("POST /x -> 500: boom", 500, "boom").reason is None


async def test_a_chore_added_can_be_ticked_straight_away(hass, aioclient_mock):
    """An automation adding then completing a chore mustn't hit the refresh debouncer's cooldown."""
    from homeassistant.const import CONF_API_KEY, CONF_URL
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.kinwall.const import DOMAIN

    base = "http://kinwall.local:8080"

    def mock(rev, today):
        aioclient_mock.clear_requests()
        aioclient_mock.get(f"{base}/api/rev", json={"rev": rev, "revs": {"events": 1, "lists": 1, "chores": rev}})
        aioclient_mock.get(f"{base}/api/settings", json={})
        aioclient_mock.get(f"{base}/api/members", json=[{"id": "alex", "name": "Alex", "kind": "person", "grownUp": True, "pointsToday": 0, "pointsWeek": 0}])
        for path in ("calendars", "events", "chores", "lists"):
            aioclient_mock.get(f"{base}/api/{path}", json=[])
        aioclient_mock.get(f"{base}/api/chores/day", json=today)
        aioclient_mock.get(f"{base}/api/displays/night-screen", status=404)
        aioclient_mock.post(f"{base}/api/webhooks", json={"id": "wh1"})
        aioclient_mock.post(f"{base}/api/chores", json={"id": "c9"})
        aioclient_mock.post(f"{base}/api/chores/c9/complete", json={})

    mock(1, [])
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: base, CONF_API_KEY: "key"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.data[DOMAIN][entry.entry_id].async_request_refresh()  # an earlier change: the debouncer is cooling down

    mock(2, [{"id": "c9", "title": "Tidy desk", "memberId": "alex", "completed": False}])
    await hass.services.async_call("todo", "add_item", {"entity_id": "todo.alex", "item": "Tidy desk"}, blocking=True)
    await hass.services.async_call("todo", "update_item", {"entity_id": "todo.alex", "item": "Tidy desk", "status": "completed"}, blocking=True)
    assert any(m == "POST" and str(u).endswith("/api/chores/c9/complete") for m, u, *_ in aioclient_mock.mock_calls)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_items_added_together_share_one_refresh_that_starts_after_them(hass, aioclient_mock):
    """Parallel adds mustn't run overlapping refreshes (an older one could finish last and win), and
    each add still waits for a refresh that started after it, so add-then-tick works."""
    import asyncio

    from homeassistant.const import CONF_API_KEY, CONF_URL
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.kinwall.const import DOMAIN

    base = "http://kinwall.local:8080"
    titles = ("Feed fish", "Tidy desk", "Water plants")

    def mock(rev, today):
        aioclient_mock.clear_requests()
        aioclient_mock.get(f"{base}/api/rev", json={"rev": rev, "revs": {"events": 1, "lists": 1, "chores": rev}})
        aioclient_mock.get(f"{base}/api/settings", json={})
        aioclient_mock.get(f"{base}/api/members", json=[{"id": "alex", "name": "Alex", "kind": "person", "grownUp": True, "pointsToday": 0, "pointsWeek": 0}])
        for path in ("calendars", "events", "chores", "lists"):
            aioclient_mock.get(f"{base}/api/{path}", json=[])
        aioclient_mock.get(f"{base}/api/chores/day", json=today)
        aioclient_mock.get(f"{base}/api/displays/night-screen", status=404)
        aioclient_mock.post(f"{base}/api/webhooks", json={"id": "wh1"})
        aioclient_mock.post(f"{base}/api/chores", json={"id": "new"})
        for i in range(len(titles)):
            aioclient_mock.post(f"{base}/api/chores/c{i}/complete", json={})

    mock(1, [])
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: base, CONF_API_KEY: "key"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN][entry.entry_id]

    seen = {"running": 0, "most": 0, "runs": 0}
    update = coordinator._async_update_data

    async def counted():
        seen["running"] += 1
        seen["runs"] += 1
        seen["most"] = max(seen["most"], seen["running"])
        try:
            await asyncio.sleep(0.01)
            return await update()
        finally:
            seen["running"] -= 1

    coordinator._async_update_data = counted
    mock(2, [{"id": f"c{i}", "title": t, "memberId": "alex", "completed": False} for i, t in enumerate(titles)])
    await asyncio.gather(*(
        hass.services.async_call("todo", "add_item", {"entity_id": "todo.alex", "item": t}, blocking=True) for t in titles
    ))
    assert seen["most"] == 1  # never two refreshes at once
    assert seen["runs"] < len(titles)  # adds that finish together share one
    for t in titles:  # and every new item is there to tick straight away
        await hass.services.async_call("todo", "update_item", {"entity_id": "todo.alex", "item": t, "status": "completed"}, blocking=True)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
