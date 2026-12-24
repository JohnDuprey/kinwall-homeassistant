"""kinwall.import_recipe and kinwall.plan_meal call the meal planner API and explain failures."""
from datetime import date

import pytest
import voluptuous as vol
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kinwall.const import DOMAIN

from .test_setup import BASE_URL, _mock_full_refresh


async def _setup(hass, aioclient_mock):
    _mock_full_refresh(aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", json={"id": "wh1"})
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "key"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _last_json(aioclient_mock, path):
    return next(call[2] for call in reversed(aioclient_mock.mock_calls) if str(call[1]).endswith(path))


async def test_import_recipe_posts_the_recipe_and_returns_the_result(hass, aioclient_mock):
    await _setup(hass, aioclient_mock)
    result = {"recipeId": "r1", "created": True, "planned": False, "reason": "dinner on 2026-10-05 already has Tacos"}
    aioclient_mock.post(f"{BASE_URL}/api/recipes/import", json=result)
    response = await hass.services.async_call(DOMAIN, "import_recipe", {
        "external_id": "abc", "name": "Creamy Chicken", "servings": 2, "source_url": "https://example.com/card.pdf", "prep_minutes": 10, "total_minutes": 35,
        "ingredients": ["Salt", {"text": "1.5 tablespoon Sour Cream", "pantry": False}], "steps": ["Cook."],
        "plan_date": "2026-10-05", "plan_calendar_id": "cal-1",
    }, blocking=True, return_response=True)
    assert response == result
    assert _last_json(aioclient_mock, "/api/recipes/import") == {
        "source": "hellofresh", "externalId": "abc", "name": "Creamy Chicken", "servings": 2.0, "sourceUrl": "https://example.com/card.pdf", "prepMinutes": 10, "totalMinutes": 35,
        "ingredients": ["Salt", {"text": "1.5 tablespoon Sour Cream", "pantry": False}], "steps": ["Cook."],
        "plan": {"date": "2026-10-05", "slot": "dinner", "calendarId": "cal-1"},
    }
    # Empty (the blueprint's default) means no calendar event.
    aioclient_mock.post(f"{BASE_URL}/api/recipes/import", json=result)
    await hass.services.async_call(DOMAIN, "import_recipe", {"external_id": "abc", "name": "X", "plan_date": "2026-10-05", "plan_calendar_id": ""}, blocking=True, return_response=True)
    assert _last_json(aioclient_mock, "/api/recipes/import")["plan"] == {"date": "2026-10-05", "slot": "dinner"}


@pytest.mark.parametrize("received", ["2026-10-05", date(2026, 10, 5)])
@pytest.mark.parametrize("extra, expected", [
    ({}, {}),
    ({"kit_quantity": 2, "kit_provider": "Meal box"}, {"quantity": 2, "provider": "Meal box"}),
    ({"kit_quantity": 1}, {"quantity": 1}),
    ({"kit_quantity": 20, "kit_provider": "x" * 50}, {"quantity": 20, "provider": "x" * 50}),
    ({"kit_quantity": 2, "kit_servings": 2}, {"quantity": 2, "servings": 2}),
    ({"kit_servings": 100}, {"servings": 100}),
    ({"kit_servings": None}, {}),  # the blueprint's "none" when it doesn't know the servings
])
async def test_import_recipe_sends_kit_delivery(hass, aioclient_mock, received, extra, expected):
    await _setup(hass, aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/recipes/import", json={"recipeId": "r1", "created": True, "planned": False})
    await hass.services.async_call(DOMAIN, "import_recipe", {
        "source": "meal_box", "external_id": "abc", "name": "Soup", "kit_received": received, **extra,
    }, blocking=True, return_response=True)
    assert _last_json(aioclient_mock, "/api/recipes/import") == {
        "source": "meal_box", "externalId": "abc", "name": "Soup", "ingredients": [],
        "kit": {"receivedOn": "2026-10-05", **expected},
    }


@pytest.mark.parametrize("extra", [{}, {"kit_received": None}, {"kit_quantity": 2, "kit_provider": "Meal box", "kit_servings": 2}])
async def test_import_recipe_omits_kit_without_delivery_date(hass, aioclient_mock, extra):
    await _setup(hass, aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/recipes/import", json={"recipeId": "r1", "created": True, "planned": False})
    await hass.services.async_call(DOMAIN, "import_recipe", {
        "external_id": "abc", "name": "Soup", **extra,
    }, blocking=True, return_response=True)
    assert _last_json(aioclient_mock, "/api/recipes/import") == {
        "source": "hellofresh", "externalId": "abc", "name": "Soup", "ingredients": [],
    }


@pytest.mark.parametrize("extra", [
    {"kit_received": "2026-02-30"}, {"kit_received": "tomorrow"},
    {"kit_quantity": 0}, {"kit_quantity": 21}, {"kit_quantity": 1.5},
    {"kit_quantity": True}, {"kit_provider": "x" * 51},
    {"kit_servings": 0}, {"kit_servings": 101}, {"kit_servings": 2.5}, {"kit_servings": True},
])
def test_import_recipe_rejects_invalid_kit_fields(extra):
    from custom_components.kinwall.services import IMPORT_RECIPE_SCHEMA

    with pytest.raises(vol.Invalid):
        IMPORT_RECIPE_SCHEMA({"external_id": "abc", "name": "Soup", **extra})


async def test_import_recipe_takes_structured_steps(hass, aioclient_mock):
    await _setup(hass, aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/recipes/import", json={"recipeId": "r1", "created": True, "planned": False})
    await hass.services.async_call(DOMAIN, "import_recipe", {"external_id": "abc", "name": "X", "steps": [
        "Boil water.",
        {"text": "Sear", "bullets": ["Heat oil.", "Cook 5 minutes."], "image_url": "https://example.com/s2.jpg"},
        {"bullets": ["Plate."]},
        {"text": "Serve.", "image_url": None},
    ]}, blocking=True, return_response=True)
    assert _last_json(aioclient_mock, "/api/recipes/import")["steps"] == [
        "Boil water.",
        {"text": "Sear", "bullets": ["Heat oil.", "Cook 5 minutes."], "imageUrl": "https://example.com/s2.jpg"},
        {"text": "", "bullets": ["Plate."]},
        {"text": "Serve.", "bullets": []},
    ]
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "import_recipe", {"external_id": "abc", "name": "X", "steps": [{"text": "x", "image_url": "not a url"}]}, blocking=True, return_response=True)
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "import_recipe", {"external_id": "abc", "name": "X", "steps": [{"text": "x", "photo": "https://example.com/a.jpg"}]}, blocking=True, return_response=True)


async def test_import_recipe_passes_step_titles_and_timers(hass, aioclient_mock):
    await _setup(hass, aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/recipes/import", json={"recipeId": "r1", "created": True, "planned": False})
    await hass.services.async_call(DOMAIN, "import_recipe", {"external_id": "abc", "name": "X", "steps": [
        {"text": "Roast.", "title": "Roast veggies", "timers": [{"name": "Veggies", "minutes": 20}, {"minutes": "2.5"}]},
        {"text": "Serve.", "caption": "Serve", "timers": [], "title": None},
        {"text": "Plate.", "title": None, "caption": None, "timers": None},
    ]}, blocking=True, return_response=True)
    assert _last_json(aioclient_mock, "/api/recipes/import")["steps"] == [
        {"text": "Roast.", "bullets": [], "title": "Roast veggies", "timers": [{"name": "Veggies", "minutes": 20.0}, {"name": None, "minutes": 2.5}]},
        {"text": "Serve.", "bullets": [], "title": "Serve"},
        {"text": "Plate.", "bullets": []},
    ]
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "import_recipe", {"external_id": "abc", "name": "X", "steps": [{"text": "x", "timers": [{"name": "a"}]}]}, blocking=True, return_response=True)


async def test_sync_events_puts_the_events_and_returns_the_counts(hass, aioclient_mock):
    await _setup(hass, aioclient_mock)
    await hass.config.async_set_time_zone("America/New_York")
    counts = {"created": 1, "updated": 1, "deleted": 0}
    aioclient_mock.put(f"{BASE_URL}/api/calendars/cal-1/events/sync", json=counts)
    response = await hass.services.async_call(DOMAIN, "sync_events", {
        "calendar_id": "cal-1", "source": "ha:hellofresh", "from": "2026-09-27", "to": "2026-11-08",
        "events": [
            {"external_id": "delivery-1", "title": "HelloFresh delivery", "start": "2026-10-07T08:00:00", "end": "2026-10-07T20:00:00-04:00", "notes": "Tacos", "location": "Porch"},
            {"external_id": "deadline-1", "title": "Pick meals", "start": "2026-10-02", "end": "2026-10-03", "all_day": True},
            {"external_id": "window-1", "title": "Window", "start": "2026-10-08T08:00:00", "end": "2026-10-08T20:00:00", "busy": False},
        ],
    }, blocking=True, return_response=True)
    assert response == counts
    assert _last_json(aioclient_mock, "/api/calendars/cal-1/events/sync") == {
        "source": "ha:hellofresh", "from": "2026-09-27", "to": "2026-11-08",
        "events": [
            {"externalId": "delivery-1", "title": "HelloFresh delivery", "start": "2026-10-07T08:00:00-04:00", "end": "2026-10-07T20:00:00-04:00", "allDay": False, "notes": "Tacos", "location": "Porch"},
            {"externalId": "deadline-1", "title": "Pick meals", "start": "2026-10-02", "end": "2026-10-03", "allDay": True},
            # Show as free: only sent when given, so an older Kinwall server never sees it by default.
            {"externalId": "window-1", "title": "Window", "start": "2026-10-08T08:00:00-04:00", "end": "2026-10-08T20:00:00-04:00", "allDay": False, "busy": False},
        ],
    }
    # Defaults: source "home_assistant", no window; an empty list clears that source.
    aioclient_mock.put(f"{BASE_URL}/api/calendars/cal-1/events/sync", json=counts)
    await hass.services.async_call(DOMAIN, "sync_events", {"calendar_id": "cal-1", "events": []}, blocking=True, return_response=True)
    assert _last_json(aioclient_mock, "/api/calendars/cal-1/events/sync") == {"source": "home_assistant", "events": []}
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "sync_events", {"calendar_id": "cal-1", "events": [{"external_id": "x", "title": "X", "start": "soon", "end": "later"}]}, blocking=True)


async def test_sync_events_explains_a_calendar_that_is_not_local(hass, aioclient_mock):
    await _setup(hass, aioclient_mock)
    aioclient_mock.put(f"{BASE_URL}/api/calendars/g1/events/sync", status=400, json={"error": "only local calendars take synced events"})
    with pytest.raises(HomeAssistantError, match="only local calendars"):
        await hass.services.async_call(DOMAIN, "sync_events", {"calendar_id": "g1", "events": []}, blocking=True)


async def test_plan_meal_posts_a_meal(hass, aioclient_mock):
    await _setup(hass, aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/meals", json={"id": "m1", "title": "Soup"})
    response = await hass.services.async_call(DOMAIN, "plan_meal", {"date": "2026-10-06", "title": "Soup", "servings": 3}, blocking=True, return_response=True)
    assert response["id"] == "m1"
    assert _last_json(aioclient_mock, "/api/meals") == {"date": "2026-10-06", "slot": "dinner", "title": "Soup", "servings": 3.0, "mealKind": "freeform"}
    aioclient_mock.clear_requests()
    _mock_full_refresh(aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/meals", json={"id": "m2"})
    await hass.services.async_call(DOMAIN, "plan_meal", {"date": "2026-10-07", "slot": "lunch", "recipe_id": "r1"}, blocking=True, return_response=True)
    assert _last_json(aioclient_mock, "/api/meals") == {"date": "2026-10-07", "slot": "lunch", "recipeId": "r1"}
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "plan_meal", {"date": "2026-10-07"}, blocking=True, return_response=True)


async def test_display_key_gets_a_clear_error(hass, aioclient_mock):
    await _setup(hass, aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/recipes/import", status=403, json={"error": "display key cannot access this route"})
    with pytest.raises(HomeAssistantError, match="admin key"):
        await hass.services.async_call(DOMAIN, "import_recipe", {"external_id": "abc", "name": "X"}, blocking=True, return_response=True)


async def test_other_api_errors_carry_the_reason(hass, aioclient_mock):
    await _setup(hass, aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/meals", status=400, json={"error": "recipe not found or archived"})
    with pytest.raises(HomeAssistantError, match="recipe not found or archived"):
        await hass.services.async_call(DOMAIN, "plan_meal", {"date": "2026-10-06", "recipe_id": "gone"}, blocking=True, return_response=True)


async def test_unknown_entry_is_rejected(hass, aioclient_mock):
    await _setup(hass, aioclient_mock)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "plan_meal", {"config_entry": "nope", "date": "2026-10-06", "title": "Soup"}, blocking=True, return_response=True)


async def test_add_list_items_posts_the_items_with_stable_ids(hass, aioclient_mock):
    await _setup(hass, aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/lists/pantry-1/items", json=[{"id": "x", "title": "Gyoza"}])
    response = await hass.services.async_call(DOMAIN, "add_list_items", {"list": "pantry-1", "items": [
        {"external_id": "hellofresh-2026-W52-g1", "title": "Gyoza", "quantity": 2, "notes": "10 oz", "due_date": "2026-12-30"},
        {"title": "Bagels", "category": None},
    ]}, blocking=True, return_response=True)
    assert response == {"items": [{"id": "x", "title": "Gyoza"}]}
    sent = _last_json(aioclient_mock, "/api/lists/pantry-1/items")
    assert sent == [
        {"id": sent[0]["id"], "title": "Gyoza", "quantity": "2", "notes": "10 oz", "dueDate": "2026-12-30"},
        {"title": "Bagels"},
    ]
    # The same external_id on the same list always becomes the same item ID, so Kinwall adds it once.
    await hass.services.async_call(DOMAIN, "add_list_items", {"list": "pantry-1", "items": [{"external_id": "hellofresh-2026-W52-g1", "title": "Gyoza"}]}, blocking=True)
    assert _last_json(aioclient_mock, "/api/lists/pantry-1/items")[0]["id"] == sent[0]["id"]


async def test_add_list_items_takes_the_lists_todo_entity(hass, aioclient_mock):
    entry = await _setup(hass, aioclient_mock)
    er.async_get(hass).async_get_or_create("todo", DOMAIN, f"{entry.entry_id}_list_pantry-1", suggested_object_id="pantry")
    aioclient_mock.post(f"{BASE_URL}/api/lists/pantry-1/items", json=[])
    await hass.services.async_call(DOMAIN, "add_list_items", {"list": "todo.pantry", "items": [{"title": "Gyoza"}]}, blocking=True)
    assert _last_json(aioclient_mock, "/api/lists/pantry-1/items") == [{"title": "Gyoza"}]
    with pytest.raises(ServiceValidationError, match="not a Kinwall list"):
        await hass.services.async_call(DOMAIN, "add_list_items", {"list": "todo.shopping", "items": [{"title": "Gyoza"}]}, blocking=True)


async def test_a_display_key_error_names_kinwalls_real_menu():
    from custom_components.kinwall.api import KinwallApiError
    from custom_components.kinwall.services import _call

    async def refused():
        raise KinwallApiError("403", 403, '{"error":"forbidden"}')

    with pytest.raises(HomeAssistantError) as err:
        await _call("add the items", refused())
    assert "Settings → Access → Advanced: connected apps, API keys and webhooks → API Keys" in str(err.value)


def test_list_examples_use_real_list_entity_ids():
    from pathlib import Path

    import yaml

    services = yaml.safe_load((Path(__file__).parent.parent / "custom_components" / "kinwall" / "services.yaml").read_text())
    assert services["add_list_items"]["fields"]["list"]["example"].startswith("todo.family_")
