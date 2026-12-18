"""Blueprints load and produce valid automations; the meal kit import picks the right week and nights."""
import asyncio
from pathlib import Path

import pytest
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, async_validate_config_item
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
from homeassistant.util.yaml import load_yaml
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.kinwall.services import ADD_LIST_ITEMS_SCHEMA, IMPORT_RECIPE_SCHEMA, SYNC_EVENTS_SCHEMA

@pytest.fixture
def expected_lingering_timers() -> bool:
    """Automations set up here keep their time triggers scheduled after the test."""
    return True


BLUEPRINTS = Path(__file__).parent.parent / "blueprints" / "automation" / "kinwall"
REQUIRED_INPUTS = {
    "free_time_dashcast.yaml": {"free_time_entities": ["binary_sensor.maya_free_time", "binary_sensor.leo_free_time"], "media_player": "media_player.display", "restore_actions": [{"action": "script.dashboard"}]},
    "free_time_youtube.yaml": {"free_time_entities": ["binary_sensor.maya_free_time", "binary_sensor.leo_free_time"], "media_players": ["media_player.tv"]},
    "free_time_switch.yaml": {"free_time_entity": "binary_sensor.maya_free_time", "screen_time_entity": "number.switch_time", "suspend_entity": "switch.suspend"},
    "reward_switch_bedtime.yaml": {"bedtime_entity": "time.switch_bedtime", "moved_today": "input_boolean.moved"},
    "meal_kit_import.yaml": {},
    "meal_kit_deliveries.yaml": {"calendar_id": "cal-1"},
    "night_screen_away.yaml": {},
}


@pytest.mark.parametrize("name", sorted(REQUIRED_INPUTS))
async def test_blueprint_is_a_valid_automation(hass, name):
    blueprint = Blueprint(load_yaml(BLUEPRINTS / name), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    inputs = BlueprintInputs(blueprint, {"use_blueprint": {"path": name, "input": REQUIRED_INPUTS[name]}})
    inputs.validate()
    assert await async_validate_config_item(hass, "test", inputs.async_substitute())


def _meal_kit_templates(name: str = "meal_kit_import.yaml") -> dict[str, str]:
    """Every template in a blueprint's variables steps, by variable name."""
    data = load_yaml(BLUEPRINTS / name)
    found: dict[str, str] = {}

    def walk(steps):
        for step in steps:
            found.update({k: v for k, v in step.get("variables", {}).items() if isinstance(v, str)})
            walk(step.get("repeat", {}).get("sequence", []))
            walk(step.get("then", []))
    walk(data["actions"])
    return found


def _render(hass, name: str, **variables):
    return Template(_meal_kit_templates()[name], hass).async_render(variables)


def _week(week_id, delivery, picked=(), skipped=False):
    recipes = [{"recipe_id": f"{week_id}-a", "is_selected": False, "selected_quantity": 0}]
    recipes += [{"recipe_id": rid, "is_selected": True, "selected_quantity": qty} for rid, qty in picked]
    return {"week_id": week_id, "delivery_date": delivery, "is_skipped": skipped, "recipes": recipes}


HF = {"weeks": [
    _week("2026-W38", "2026-09-22", [("old1", 1)]),
    _week("2026-W39", "2026-09-26", [("last1", 1), ("last2", 2)]),
    _week("2026-W40", "2026-09-29", skipped=True, picked=[("skipped", 1)]),
    _week("2026-W41", "2026-10-06", []),  # nothing picked yet
    _week("2026-W42", "2026-10-13", [("next1", 1), ("next2", 2)]),
    {"week_id": "2026-W43", "delivery_date": None, "recipes": []},
]}


async def test_week_selection(hass, freezer):
    freezer.move_to("2026-09-27 10:00:00")
    nxt = _render(hass, "week", hf=HF, which_week="next")
    assert nxt == {"week_id": "2026-W42", "delivery_date": "2026-10-13", "recipes": [{"id": "next1", "quantity": 1}, {"id": "next2", "quantity": 2}]}
    assert _render(hass, "week", hf=HF, which_week="latest")["week_id"] == "2026-W39"
    freezer.move_to("2026-09-26 10:00:00")  # delivery day counts as the next delivery
    assert _render(hass, "week", hf=HF, which_week="next")["week_id"] == "2026-W39"
    assert _render(hass, "week", hf={"weeks": []}, which_week="next") is None
    assert _render(hass, "week", hf=None, which_week="next") is None


async def test_household_servings(hass):
    assert _render(hass, "household_servings", servings_input=4, account={"number_of_people": 2}) == 4
    assert _render(hass, "household_servings", servings_input=0, account={"number_of_people": 2}) == 2
    assert _render(hass, "household_servings", servings_input=0, account={"number_of_people": None}) == 0


async def test_nights(hass):
    week = {"delivery_date": "2026-10-02"}  # a Friday
    assert _render(hass, "nights", week=week, first_night_offset=0, skip_weekends=False) == [
        "2026-10-02", "2026-10-03", "2026-10-04", "2026-10-05", "2026-10-06", "2026-10-07", "2026-10-08"]
    assert _render(hass, "nights", week=week, first_night_offset=1, skip_weekends=True) == [
        "2026-10-05", "2026-10-06", "2026-10-07", "2026-10-08", "2026-10-09", "2026-10-12", "2026-10-13"]


async def test_ingredient_lines(hass):
    detail = {"recipe": {"ingredients": [
        {"name": "Sour Cream", "amount": 1.5, "unit": "tablespoon", "shipped": True},
        {"name": "Garlic Clove", "amount": 2, "unit": "unit", "shipped": None},
        {"name": "Olive Oil", "amount": 2, "unit": "teaspoon", "shipped": False},
        {"name": "Salt", "amount": None, "unit": "unit", "shipped": False},
        {"name": None, "amount": 1, "unit": "cup"},
    ]}}
    assert _render(hass, "ingredients", detail=detail) == [
        {"text": "1.5 tablespoon Sour Cream", "pantry": False},
        {"text": "2 unit Garlic Clove", "pantry": False},
        {"text": "2 teaspoon Olive Oil", "pantry": True},
        {"text": "Salt", "pantry": True},
    ]


async def test_steps(hass):
    """HelloFresh's instruction lines become bullets; a step photo goes along when the detail has one."""
    detail = {"recipe": {"steps": [
        {"index": 1, "instructions": "Preheat oven to 425 degrees.\nWash produce."},
        {"index": 2, "instructions": "Cook the chicken.", "image_url": "https://img.example/2.jpg"},
        {"index": 3, "instructions": "Toss.\n  \nRoast 15 minutes.", "images": [{"link": "https://img.example/3.jpg", "caption": ""}]},
        {"index": 4, "instructions": "Plate.", "images": ["https://img.example/4.jpg"]},
        {"index": 5, "instructions": "Rest.", "image_url": "http://img.example/5.jpg", "images": []},
        {"index": 6, "instructions": "   "},
        {"index": 7},
        {"index": 8, "instructions": "Roast.", "image_url": None, "caption": " Roast veggies ", "timers": [{"name": "Veggies", "minutes": 20}, {"name": None, "minutes": 5}, {"name": "Bad", "minutes": None}]},
        {"index": 9, "instructions": "Serve.", "caption": None, "timers": []},
    ]}}
    assert _render(hass, "steps", detail=detail) == [
        {"text": "", "bullets": ["Preheat oven to 425 degrees.", "Wash produce."]},
        {"text": "Cook the chicken.", "bullets": [], "image_url": "https://img.example/2.jpg"},
        {"text": "", "bullets": ["Toss.", "Roast 15 minutes."], "image_url": "https://img.example/3.jpg"},
        {"text": "Plate.", "bullets": [], "image_url": "https://img.example/4.jpg"},
        {"text": "Rest.", "bullets": []},  # not https: left off
        {"text": "Roast.", "bullets": [], "title": "Roast veggies", "timers": [{"name": "Veggies", "minutes": 20}, {"name": None, "minutes": 5}]},
        {"text": "Serve.", "bullets": []},
    ]
    assert _render(hass, "steps", detail={"recipe": {"steps": None}}) == []


@pytest.mark.parametrize("calendar_id", [None, "cal-1"])
async def test_meal_kit_import_runs_end_to_end(hass, freezer, calendar_id):
    """Each picked meal lands on the first free night; a taken night moves it to the next.
    With "Add dinners to calendar" set, each import names that calendar."""
    freezer.move_to("2026-09-27 10:00:00")
    details = []

    def respond(result):
        async def handler(call):
            return result(call) if callable(result) else result
        return handler

    def detail(call):
        details.append(dict(call.data))
        rid = call.data["recipe_id"]
        return {"recipe": {"recipe_id": rid, "name": f"Meal {rid}", "headline": "Tasty", "card_url": f"https://example.com/{rid}.pdf",
                           "servings": call.data.get("servings"),
                           "steps": [{"index": 1, "instructions": "Cook.", "caption": "Cook", "timers": [{"name": "Rice", "minutes": 15}]}, {"index": 2, "instructions": "Plate.\nServe.", "image_url": f"https://img.example/{rid}-2.jpg"}],
                           "ingredients": [{"name": "Rice", "amount": 1, "unit": "cup", "shipped": True}]}}

    taken = {"2026-10-13"}  # delivery night already has a dinner
    planned: dict[str, str] = {}
    imports = []

    def import_recipe(call):
        imports.append(dict(call.data))
        rid, night = call.data["external_id"], call.data["plan_date"].isoformat()
        if rid in planned:
            return {"recipeId": rid, "created": False, "planned": True, "mealId": rid}
        if night in taken:
            return {"recipeId": rid, "created": True, "planned": False, "reason": "taken"}
        taken.add(night); planned[rid] = night
        return {"recipeId": rid, "created": True, "planned": True, "mealId": rid}

    only = SupportsResponse.ONLY
    hass.services.async_register("hellofresh", "get_weeks", respond(HF), supports_response=only)
    hass.services.async_register("hellofresh", "get_account_summary", respond({"number_of_people": 2}), supports_response=only)
    hass.services.async_register("hellofresh", "get_recipe_detail", respond(detail), supports_response=only)
    hass.services.async_register("kinwall", "import_recipe", respond(import_recipe), schema=IMPORT_RECIPE_SCHEMA, supports_response=SupportsResponse.OPTIONAL)

    blueprint = Blueprint(load_yaml(BLUEPRINTS / "meal_kit_import.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": {"calendar_id": calendar_id} if calendar_id else {}}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "kit", "alias": "kit"}]})
    await hass.async_block_till_done()

    async def run():
        await hass.services.async_call("automation", "trigger", {"entity_id": "automation.kit", "skip_condition": True}, blocking=True)
        await hass.async_block_till_done()

    await run()
    assert planned == {"next1": "2026-10-14", "next2": "2026-10-15"}
    assert [d.get("servings") for d in details] == [2, 4]  # the doubled meal is scaled for twice the people
    first = imports[0]
    assert first["source"] == "hellofresh" and first["source_url"] == "https://example.com/next1.pdf" and first["description"] == "Tasty"
    assert first["ingredients"] == [{"text": "1 cup Rice", "pantry": False}] and first["steps"] == [
        {"text": "Cook.", "bullets": [], "title": "Cook", "timers": [{"name": "Rice", "minutes": 15.0}]}, {"text": "", "bullets": ["Plate.", "Serve."], "image_url": "https://img.example/next1-2.jpg"}]
    assert [i["plan_date"].isoformat() for i in imports] == ["2026-10-13", "2026-10-14", "2026-10-13", "2026-10-14", "2026-10-15"]
    assert [i["kit_received"].isoformat() for i in imports] == ["2026-10-13"] * len(imports)
    assert [i["kit_quantity"] for i in imports] == [1, 1, 2, 2, 2]
    assert [i["kit_servings"] for i in imports] == [2] * len(imports)  # each kit feeds the household

    assert [i.get("plan_calendar_id") for i in imports] == [calendar_id] * len(imports)  # none unless one is chosen

    imports.clear()
    await run()  # running again finds the meals it planned
    assert [i["plan_date"].isoformat() for i in imports] == ["2026-10-13", "2026-10-13"]
    assert [i["kit_received"].isoformat() for i in imports] == ["2026-10-13", "2026-10-13"]
    assert [i["kit_quantity"] for i in imports] == [1, 2]
    assert planned == {"next1": "2026-10-14", "next2": "2026-10-15"}


def _delivery_week(week_id, delivery, **extra):
    return {"week_id": week_id, "delivery_date": delivery, "holiday_delivery_date": None, "selection_deadline": None, "slot_label": "Wednesdays: 8AM - 8PM",
            "is_skipped": False, "needs_selection": False, "meals_selected": 0, "meals_required": 3, "recipes": [], **extra}


DELIVERIES = {"weeks": [
    _delivery_week("2026-W39", "2026-09-23", meals_selected=3),  # past: left alone
    _delivery_week("2026-W41", "2026-10-07", selection_deadline="2026-10-02T23:59:59-07:00", needs_selection=True, meals_selected=2, recipes=[
        {"recipe_id": "a", "name": "Creamy Chicken", "is_selected": True}, {"recipe_id": "b", "name": "Tacos", "is_selected": True},
        {"recipe_id": "c", "name": "Not picked", "is_selected": False}, {"recipe_id": "d", "is_selected": True}]),
    _delivery_week("2026-W42", "2026-10-14", is_skipped=True),
    _delivery_week("2026-W43", "2026-10-21", holiday_delivery_date="2026-10-22", slot_label="Thursday", selection_deadline="2026-10-16T09:00:00-04:00", needs_selection=True, market_items=[
        {"item_id": "g1", "name": "Garlic Chicken Gyoza", "is_selected": True, "selected_quantity": 2}, {"item_id": "s1", "name": "Salmon", "is_selected": True, "selected_quantity": None},
        {"item_id": "n1", "name": "Not picked", "is_selected": False, "selected_quantity": 0}]),
    _delivery_week("2026-W44", "2026-10-28", slot_label="Wednesdays: 9:30 PM - 1 AM", meals_selected=3, selection_deadline="2026-10-23T12:00:00-04:00"),
    _delivery_week("2026-W50", "2026-12-09"),  # beyond the weeks ahead
    {"week_id": "2026-W51", "delivery_date": None},
]}


@pytest.mark.parametrize("timed_deliveries", [False, True])
async def test_delivery_events(hass, freezer, timed_deliveries):
    await hass.config.async_set_time_zone("America/New_York")
    freezer.move_to("2026-09-28 14:00:00+00:00")
    template = _meal_kit_templates("meal_kit_deliveries.yaml")["events"]
    render = lambda **v: Template(template, hass).async_render({"hf": DELIVERIES, "from_date": "2026-09-28", "to_date": "2026-11-09", "include_deadlines": True, "timed_deliveries": timed_deliveries, **v})
    assert render() == [
        {"external_id": "delivery-2026-W41", "title": "📦 HelloFresh delivery", "notes": "Delivery 8 AM – 8 PM\nCreamy Chicken\nTacos\n2 of 3 meals picked",
         "all_day": not timed_deliveries, "start": "2026-10-07T08:00:00" if timed_deliveries else "2026-10-07", "end": "2026-10-07T20:00:00" if timed_deliveries else "2026-10-08"},
        # 11:59 PM Pacific is 2:59 AM in New York: before 6 AM, so all day on the day before.
        {"external_id": "deadline-2026-W41", "title": "Pick HelloFresh meals", "all_day": True, "start": "2026-10-02", "end": "2026-10-03", "notes": "by 2:59 AM Saturday"},
        # The box's extras follow the meals, whether or not a pantry list is set.
        {"external_id": "delivery-2026-W43", "title": "📦 HelloFresh delivery", "notes": "0 of 3 meals picked\nExtras:\n2× Garlic Chicken Gyoza\n1× Salmon", "all_day": True, "start": "2026-10-22", "end": "2026-10-23"},
        {"external_id": "deadline-2026-W43", "title": "Pick HelloFresh meals", "all_day": False,
         "start": "2026-10-16T08:30:00-04:00", "end": "2026-10-16T09:00:00-04:00", "notes": "by 9:00 AM"},
        {"external_id": "delivery-2026-W44", "title": "📦 HelloFresh delivery", "notes": "Delivery 9:30 PM – 1 AM\n3 of 3 meals picked",
         "all_day": not timed_deliveries, "start": "2026-10-28T21:30:00" if timed_deliveries else "2026-10-28", "end": "2026-10-29T01:00:00" if timed_deliveries else "2026-10-29"},
    ]
    assert [e["external_id"] for e in render(include_deadlines=False)] == ["delivery-2026-W41", "delivery-2026-W43", "delivery-2026-W44"]


@pytest.mark.parametrize("timed_deliveries", [None, True])
async def test_meal_kit_deliveries_runs_end_to_end(hass, freezer, timed_deliveries):
    """Weeks ahead sets the window; the events go to kinwall.sync_events as the source ha:hellofresh.
    Without weeks from HelloFresh it stops instead of clearing the calendar."""
    await hass.config.async_set_time_zone("America/New_York")
    freezer.move_to("2026-09-28 14:00:00+00:00")
    weeks = {"value": DELIVERIES}
    synced = []

    async def get_weeks(call):
        return weeks["value"]

    async def sync_events(call):
        synced.append(dict(call.data))
        return {"created": 0, "updated": 0, "deleted": 0}

    hass.services.async_register("hellofresh", "get_weeks", get_weeks, supports_response=SupportsResponse.ONLY)
    hass.services.async_register("kinwall", "sync_events", sync_events, schema=SYNC_EVENTS_SCHEMA, supports_response=SupportsResponse.OPTIONAL)
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "meal_kit_deliveries.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    inputs = {"calendar_id": "cal-1", "weeks_ahead": 4}
    if timed_deliveries is not None:
        inputs["timed_deliveries"] = timed_deliveries
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": inputs}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "deliveries", "alias": "deliveries"}]})
    await hass.async_block_till_done()

    async def run():
        await hass.services.async_call("automation", "trigger", {"entity_id": "automation.deliveries"}, blocking=True)
        await hass.async_block_till_done()

    await run()
    [call] = synced
    assert (call["calendar_id"], call["source"], call["from"].isoformat(), call["to"].isoformat()) == ("cal-1", "ha:hellofresh", "2026-09-28", "2026-10-26")
    assert [e["external_id"] for e in call["events"]] == ["delivery-2026-W41", "deadline-2026-W41", "delivery-2026-W43", "deadline-2026-W43"]
    assert call["events"][0]["all_day"] is (not timed_deliveries)
    assert call["events"][0]["start"].isoformat() == ("2026-10-07T08:00:00-04:00" if timed_deliveries else "2026-10-07")
    assert call["events"][0]["notes"].splitlines()[0] == "Delivery 8 AM – 8 PM"
    # Deliveries show as free by default (a window, not an appointment); the pick-meals reminder stays busy.
    assert [e.get("busy") for e in call["events"]] == [False, None, False, None]

    weeks["value"] = {"error": "not logged in"}
    await run()
    assert len(synced) == 1


def _market(item_id, name, description=None, quantity=None, selected=None):
    return {"item_id": item_id, "name": name, "description": description, "category": "Protein", "tags": [],
            "is_selected": bool(quantity) if selected is None else selected, "selected_quantity": quantity}


EXTRAS = {"weeks": [
    _delivery_week("2026-W50", "2026-12-09", market_items=[_market("old", "Old Bagels", quantity=1)]),  # long past
    _delivery_week("2026-W51", "2026-12-16", market_items=[
        _market("g1", "Garlic Chicken Gyoza", "Sustainably sourced. | 10 oz (2 servings)", 2),
        _market("b1", "Bagelista Everything Bagels", "Fresh from New York", 1),
        _market("s1", "Atlantic Salmon Fillets", "Wild | 12 oz", None, selected=True),
        _market("n1", "Not picked", "x | 1 lb", 0), _market("n2", "Also not picked")]),
    _delivery_week("2026-W52", "2026-12-23", holiday_delivery_date="2026-12-22", market_items=[_market("c1", "Cookies", quantity=1)]),
    _delivery_week("2027-W01", "2026-12-15", is_skipped=True, market_items=[_market("k1", "Skipped", quantity=1)]),
]}


@pytest.mark.parametrize(("now", "expected"), [
    ("2026-12-16 06:00:00+00:00", ["g1", "b1", "s1"]),  # 1 AM in New York on delivery day
    ("2026-12-17 23:00:00+00:00", ["g1", "b1", "s1"]),  # the day after, in case Home Assistant was down
    ("2026-12-18 06:00:00+00:00", []),
    ("2026-12-22 15:00:00+00:00", ["c1"]),  # the holiday-shifted day
])
async def test_pantry_extras(hass, freezer, now, expected):
    await hass.config.async_set_time_zone("America/New_York")
    freezer.move_to(now)
    template = _meal_kit_templates("meal_kit_deliveries.yaml")["extras"]
    extras = Template(template, hass).async_render({"hf": EXTRAS, "use_by_days": 7})
    assert [e["external_id"].rsplit("-", 1)[1] for e in extras] == expected
    if expected == ["g1", "b1", "s1"]:
        assert extras == [
            {"external_id": "hellofresh-2026-W51-g1", "title": "Garlic Chicken Gyoza", "quantity": 2, "notes": "10 oz (2 servings)\nHelloFresh extra, Dec 16 box", "due_date": "2026-12-23"},
            # No size in the description: just where it came from.
            {"external_id": "hellofresh-2026-W51-b1", "title": "Bagelista Everything Bagels", "quantity": 1, "notes": "HelloFresh extra, Dec 16 box", "due_date": "2026-12-23"},
            {"external_id": "hellofresh-2026-W51-s1", "title": "Atlantic Salmon Fillets", "quantity": 1, "notes": "12 oz\nHelloFresh extra, Dec 16 box", "due_date": "2026-12-23"},
        ]
    if expected == ["c1"]:
        assert extras[0]["due_date"] == "2026-12-29"


async def test_meal_kit_deliveries_adds_extras_to_the_pantry_once(hass, freezer):
    """Extras go on the pantry list with stable IDs (Kinwall adds each once), skipping a name
    that's already on the list and not used up, such as ones added by hand."""
    await hass.config.async_set_time_zone("America/New_York")
    freezer.move_to("2026-12-16 15:00:00+00:00")
    added = []
    pantry = [{"summary": "garlic chicken gyoza", "status": "needs_action"}, {"summary": "Atlantic Salmon Fillets", "status": "completed"}]

    async def get_weeks(call):
        return EXTRAS

    async def sync_events(call):
        return {}

    async def get_items(call):
        assert call.data["entity_id"] == ["todo.pantry"]
        return {"todo.pantry": {"items": [i for i in pantry if i["status"] in call.data["status"]]}}

    async def add_list_items(call):
        added.append(dict(call.data))
        return {"items": []}

    hass.services.async_register("hellofresh", "get_weeks", get_weeks, supports_response=SupportsResponse.ONLY)
    hass.services.async_register("kinwall", "sync_events", sync_events, schema=SYNC_EVENTS_SCHEMA, supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register("todo", "get_items", get_items, supports_response=SupportsResponse.ONLY)
    hass.services.async_register("kinwall", "add_list_items", add_list_items, schema=ADD_LIST_ITEMS_SCHEMA, supports_response=SupportsResponse.OPTIONAL)
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "meal_kit_deliveries.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    automations = []
    for n, inputs in enumerate([{"calendar_id": "cal-1"}, {"calendar_id": "cal-1", "pantry_list": "todo.pantry", "use_by_days": 5}]):
        config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": inputs}}).async_substitute()
        automations.append({**config, "id": f"deliveries{n}", "alias": f"deliveries{n}"})
    assert await async_setup_component(hass, "automation", {"automation": automations})
    await hass.async_block_till_done()

    # Off by default.
    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.deliveries0"}, blocking=True)
    await hass.async_block_till_done()
    assert added == []

    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.deliveries1"}, blocking=True)
    await hass.async_block_till_done()
    [call] = added
    assert call["list"] == "todo.pantry"
    assert [(i["external_id"], i["title"], i["quantity"], i["due_date"].isoformat()) for i in call["items"]] == [
        ("hellofresh-2026-W51-b1", "Bagelista Everything Bagels", "1", "2026-12-21"),
        ("hellofresh-2026-W51-s1", "Atlantic Salmon Fillets", "1", "2026-12-21"),
    ]
    assert "category" not in call["items"][0]

    # Nothing new: no call at all.
    pantry.extend({"summary": i["title"], "status": "needs_action"} for i in call["items"])
    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.deliveries1"}, blocking=True)
    await hass.async_block_till_done()
    assert len(added) == 1


@pytest.mark.parametrize(("state", "away", "home"), [
    ("not_home", True, False), ("Work", True, False), ("home", False, True),  # a person or a group of people
    ("0", True, False), ("2", False, True),  # zone.home counts people
    ("unavailable", False, False), ("unknown", False, False),
])
async def test_night_screen_away_and_home(hass, state, away, home):
    triggers = load_yaml(BLUEPRINTS / "night_screen_away.yaml")["triggers"]
    hass.states.async_set("zone.home", state)
    by_id = {t["id"]: Template(t["value_template"], hass).async_render({"presence": "zone.home"}) for t in triggers}
    assert (by_id["away"], by_id["home"]) == (away, home)


@pytest.mark.parametrize(("move_when", "event", "data", "moves"), [
    ("given", "kinwall_reward_given", {"title": "Nintendo Switch time", "memberId": "m1"}, True),
    ("given", "kinwall_reward_approved", {"title": "Nintendo Switch time"}, False),
    ("given", "kinwall_reward_given", {"title": "Ice cream"}, False),
    ("approved", "kinwall_reward_approved", {"title": "Nintendo Switch"}, True),
    ("approved", "kinwall_reward_redeemed", {"title": "Nintendo Switch", "status": "approved"}, True),
    ("approved", "kinwall_reward_redeemed", {"title": "Nintendo Switch", "status": "pending"}, False),
])
async def test_switch_bedtime_follows_the_integrations_signed_events(hass, move_when, event, data, moves):
    """The trigger is the integration's bus event (from a verified webhook), not a raw webhook."""
    hass.states.async_set("time.switch_bedtime", "18:00:00")
    set_values = []
    hass.services.async_register("time", "set_value", lambda call: set_values.append(call.data["time"]))
    hass.services.async_register("input_boolean", "turn_on", lambda call: None)
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "reward_switch_bedtime.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    inputs = {**REQUIRED_INPUTS["reward_switch_bedtime.yaml"], "move_when": move_when}
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": inputs}}).async_substitute()
    assert not any(t.get("trigger") == "webhook" for t in config["triggers"])
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "sw", "alias": "sw"}]})
    await hass.async_block_till_done()

    hass.bus.async_fire(event, data)
    await hass.async_block_till_done()
    assert set_values == (["18:30:00"] if moves else [])


@pytest.mark.parametrize(("reason", "state", "current", "expected"), [
    ("ready", "on", "0", [60]), ("bonus", "on", "0", [60]), ("routine", "off", "60", [0]),
    ("scheduled", "off", "0", []), ("bedtime", "off", "60", []),
    ("off", "off", "0", []), ("ready", "unavailable", "0", []),
    ("ready", "on", "unavailable", []), ("ready", "on", "60", []),
])
async def test_free_time_switch_leaves_school_reset_and_bedtime_alone(hass, reason, state, current, expected):
    hass.states.async_set("binary_sensor.maya_free_time", state, {"reason": reason})
    hass.states.async_set("number.switch_time", current)
    hass.states.async_set("switch.suspend", "on")
    calls = []
    hass.services.async_register("number", "set_value", lambda call: calls.append(call.data["value"]))
    hass.services.async_register("switch", "turn_on", lambda call: None)
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "free_time_switch.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": REQUIRED_INPUTS["free_time_switch.yaml"]}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "free", "alias": "free"}]})
    await hass.async_block_till_done()
    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.free", "skip_condition": False}, blocking=True)
    await hass.async_block_till_done()
    assert calls == expected


@pytest.mark.parametrize(("first", "second", "app", "blocked"), [
    ("on", "on", "YouTube", False), ("off", "on", "YouTube", True),
    ("on", "off", "YouTube", True), ("unavailable", "on", "YouTube", True),
    ("on", "unknown", "YouTube", True), ("off", "off", "Netflix", False),
])
async def test_youtube_requires_every_childs_free_time(hass, first, second, app, blocked):
    hass.states.async_set("binary_sensor.maya_free_time", first)
    hass.states.async_set("binary_sensor.leo_free_time", second)
    hass.states.async_set("media_player.tv", "on", {"app_name": app})
    calls = []
    hass.services.async_register("media_player", "turn_off", lambda call: calls.append(call.data))
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "free_time_youtube.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": REQUIRED_INPUTS["free_time_youtube.yaml"]}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "youtube", "alias": "youtube"}]})
    await hass.async_block_till_done()
    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.youtube", "skip_condition": False}, blocking=True)
    await hass.async_block_till_done()
    assert bool(calls) is blocked


async def test_youtube_rechecks_when_free_time_is_lost_during_playback(hass):
    hass.states.async_set("binary_sensor.maya_free_time", "on")
    hass.states.async_set("binary_sensor.leo_free_time", "on")
    hass.states.async_set("media_player.tv", "on", {"app_name": "YouTube"})
    calls = []
    hass.services.async_register("media_player", "turn_off", lambda call: calls.append(call.data))
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "free_time_youtube.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": REQUIRED_INPUTS["free_time_youtube.yaml"]}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "youtube", "alias": "youtube"}]})
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.leo_free_time", "off")
    await hass.async_block_till_done()
    assert len(calls) == 1
    assert calls[0]["entity_id"] == ["media_player.tv"]


async def test_poll_timestamps_do_not_repeat_switch_commands(hass):
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "routine", "checkedAt": "first"})
    hass.states.async_set("number.switch_time", "0")
    calls = []
    hass.services.async_register("switch", "turn_on", lambda call: calls.append(call.data))
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "free_time_switch.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": REQUIRED_INPUTS["free_time_switch.yaml"]}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "free", "alias": "free"}]})
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "routine", "checkedAt": "second"})
    await hass.async_block_till_done()
    assert calls == []


@pytest.mark.parametrize(("first", "second", "state", "app", "restore"), [
    ("off", "off", "playing", "Netflix", True),
    ("on", "off", "playing", "YouTube", True),
    ("off", "on", "paused", "Spotify", True),
    ("on", "on", "playing", "Netflix", False),
    ("unavailable", "on", "playing", "Netflix", True),
    ("off", "off", "playing", "DashCast", False),
    ("off", "off", "idle", "DashCast", False),
    ("off", "off", "playing", "", True),
    ("off", "off", "unavailable", "", False),
    ("off", "off", "off", "", False),
])
async def test_display_allows_only_dashcast_until_every_child_has_free_time(hass, first, second, state, app, restore):
    hass.states.async_set("binary_sensor.maya_free_time", first)
    hass.states.async_set("binary_sensor.leo_free_time", second)
    hass.states.async_set("media_player.display", state, {"app_name": app})
    calls = []
    hass.services.async_register("script", "dashboard", lambda call: calls.append(call.data))
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "free_time_dashcast.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": REQUIRED_INPUTS["free_time_dashcast.yaml"]}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "dashcast", "alias": "dashcast"}]})
    await hass.async_block_till_done()
    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.dashcast", "skip_condition": False}, blocking=True)
    await hass.async_block_till_done()
    assert bool(calls) is restore


async def test_display_restores_when_either_child_loses_free_time(hass):
    hass.states.async_set("binary_sensor.maya_free_time", "on")
    hass.states.async_set("binary_sensor.leo_free_time", "on")
    hass.states.async_set("media_player.display", "playing", {"app_name": "Netflix"})
    calls = []
    hass.services.async_register("script", "dashboard", lambda call: calls.append(call.data))
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "free_time_dashcast.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": REQUIRED_INPUTS["free_time_dashcast.yaml"]}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "dashcast", "alias": "dashcast"}]})
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.leo_free_time", "off")
    await hass.async_block_till_done()
    assert len(calls) == 1
    hass.states.async_set("media_player.display", "idle", {"app_name": "DashCast"})
    await hass.async_block_till_done()
    assert len(calls) == 1


# Home Assistant's test time zone is US/Pacific (-08:00 in December).
@pytest.mark.parametrize(("now", "state", "reason", "until", "bedtime", "saved", "moved_to", "saved_after"), [
    # Saved minutes spent past bedtime (6:32 PM, bonus until 7:02 PM): bedtime moves to 7:05 PM.
    ("18:32", "on", "bonus", "19:02:30", "18:30:00", "", ["19:05:00"], "18:30:00>19:05:00"),
    ("17:50", "on", "ready", "18:37:00", "18:30:00", "", ["18:40:00"], "18:30:00>18:40:00"),  # would cross it
    ("17:00", "on", "ready", "18:00:00", "18:30:00", "", [], ""),  # ends before bedtime
    ("22:00", "on", "bonus", "23:58:00", "18:30:00", "", ["23:55:00"], "18:30:00>23:55:00"),  # at the latest 11:55 PM
    ("18:40", "on", "bonus", "19:32:00", "19:05:00", "18:30:00>19:05:00", ["19:35:00"], "18:30:00>19:35:00"),  # more bonus
    ("18:35", "on", "bonus", "19:02:00", "18:30:00", "18:30:00>19:05:00", ["19:05:00"], "18:30:00>19:05:00"),  # not reported yet
    # Free time over: put it back, and keep the helper until the Switch reports it back.
    ("19:03", "off", "bedtime", None, "19:05:00", "18:30:00>19:05:00", ["18:30:00"], "18:30:00>19:05:00"),
    ("19:04", "off", "bedtime", None, "18:30:00", "18:30:00>19:05:00", [], ""),  # it's back: forget it
    ("19:03", "off", "bedtime", None, "20:00:00", "18:30:00>19:05:00", [], ""),  # a grown-up changed it: leave it
    ("18:40", "on", "bonus", "19:02:00", "18:00:00", "18:30:00>19:05:00", [], "manual"),  # changed during Free time
    ("18:45", "on", "bonus", "19:32:00", "18:00:00", "manual", [], "manual"),  # and stays hands-off
    ("19:40", "off", "bedtime", None, "18:00:00", "manual", [], ""),
    # A helper never written (or after a restart) reads unknown: Free time from 6:30:41 PM still moves it.
    ("18:30:41", "on", "bonus", "19:00:40", "18:30:00", "unknown", ["19:05:00"], "18:30:00>19:05:00"),
    ("18:30:41", "on", "bonus", "19:00:40", "18:30:00", "", ["19:05:00"], "18:30:00>19:05:00"),
    ("18:30:41", "on", "bonus", "19:00:40", "18:30:00", "unavailable", [], "unavailable"),  # can't save it: skip
    ("18:30:41", "on", "bonus", "19:00:40", "18:30:00", None, [], None),  # no such helper: skip
    ("19:01", "off", "bedtime", None, "18:30:00", "unknown", [], ""),
])
async def test_free_time_switch_moves_bedtime_to_the_end_of_free_time(hass, freezer, now, state, reason, until, bedtime, saved, moved_to, saved_after):
    freezer.move_to(f"2026-12-15T{now}{'' if now.count(':') == 2 else ':00'}-08:00")
    until = until and f"2026-12-15T{until}-08:00"
    hass.states.async_set("binary_sensor.maya_free_time", state, {"reason": reason, "bonusUntil": until if reason == "bonus" else None, "validUntil": until})
    hass.states.async_set("number.switch_time", "-1")
    hass.states.async_set("time.switch_bedtime", bedtime)
    if saved is not None:
        hass.states.async_set("input_text.switch_bedtime", saved)
    moved = []
    hass.services.async_register("time", "set_value", lambda call: moved.append(call.data["time"]))
    hass.services.async_register("input_text", "set_value", lambda call: saved is not None and hass.states.async_set("input_text.switch_bedtime", call.data["value"]))
    hass.services.async_register("number", "set_value", lambda call: None)
    hass.services.async_register("switch", "turn_on", lambda call: None)
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "free_time_switch.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    inputs = {**REQUIRED_INPUTS["free_time_switch.yaml"], "allowance": -1, "bedtime_entity": "time.switch_bedtime", "bedtime_helper": "input_text.switch_bedtime"}
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": inputs}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "free", "alias": "free"}]})
    await hass.async_block_till_done()
    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.free", "skip_condition": False}, blocking=True)
    await hass.async_block_till_done()
    helper = hass.states.get("input_text.switch_bedtime")
    assert (moved, helper and helper.state) == (moved_to, saved_after)


async def test_free_time_switch_puts_bedtime_back_after_a_restart(hass, freezer):
    """Bedtime moved from an unknown helper goes back when Free time ends, even across a restart."""
    freezer.move_to("2026-12-15T18:30:41-08:00")
    hass.states.async_set("binary_sensor.maya_free_time", "on", {"reason": "bonus", "bonusUntil": "2026-12-15T19:00:40-08:00"})
    hass.states.async_set("number.switch_time", "-1")
    hass.states.async_set("time.switch_bedtime", "18:30:00")
    hass.states.async_set("input_text.switch_bedtime", "unknown")
    hass.services.async_register("time", "set_value", lambda call: hass.states.async_set("time.switch_bedtime", call.data["time"]))
    hass.services.async_register("input_text", "set_value", lambda call: hass.states.async_set("input_text.switch_bedtime", call.data["value"]))
    hass.services.async_register("number", "set_value", lambda call: None)
    hass.services.async_register("switch", "turn_on", lambda call: None)
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "free_time_switch.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    inputs = {**REQUIRED_INPUTS["free_time_switch.yaml"], "allowance": -1, "bedtime_entity": "time.switch_bedtime", "bedtime_helper": "input_text.switch_bedtime"}
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": inputs}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "free", "alias": "free"}]})
    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.free", "skip_condition": False}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("time.switch_bedtime").state == "19:05:00"
    # Restart: the Switch comes back after Free time ended; the helper restored "usual>moved".
    freezer.move_to("2026-12-15T19:10:00-08:00")
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "bedtime"})
    hass.states.async_set("time.switch_bedtime", "unavailable")
    await hass.async_block_till_done()
    assert hass.states.get("input_text.switch_bedtime").state == "18:30:00>19:05:00"
    hass.states.async_set("time.switch_bedtime", "19:05:00")
    await hass.async_block_till_done()
    assert (hass.states.get("time.switch_bedtime").state, hass.states.get("input_text.switch_bedtime").state) == ("18:30:00", "")


async def test_free_time_switch_needs_the_helper_to_move_bedtime(hass, freezer):
    freezer.move_to("2026-12-15T18:32:00-08:00")
    hass.states.async_set("binary_sensor.maya_free_time", "on", {"reason": "bonus", "bonusUntil": "2026-12-15T19:02:00-08:00"})
    hass.states.async_set("number.switch_time", "-1")
    hass.states.async_set("time.switch_bedtime", "18:30:00")
    moved = []
    hass.services.async_register("time", "set_value", lambda call: moved.append(call.data["time"]))
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "free_time_switch.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    inputs = {**REQUIRED_INPUTS["free_time_switch.yaml"], "allowance": -1, "bedtime_entity": "time.switch_bedtime"}
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": inputs}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "free", "alias": "free"}]})
    await hass.async_block_till_done()
    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.free", "skip_condition": False}, blocking=True)
    await hass.async_block_till_done()
    assert moved == []


async def test_free_time_switch_restores_bedtime_through_a_slow_switch(hass, freezer):
    """One state change fires three triggers; a slow Nintendo call isn't cancelled, and the helper
    keeps the usual bedtime until the Switch reports it back."""
    import asyncio
    freezer.move_to("2026-12-15T19:01:05-08:00")
    hass.states.async_set("binary_sensor.maya_free_time", "on", {"reason": "bonus", "bonusUntil": "2026-12-15T19:00:40-08:00"})
    hass.states.async_set("number.switch_time", "-1")
    hass.states.async_set("time.switch_bedtime", "19:05:00")
    hass.states.async_set("input_text.switch_bedtime", "18:30:00>19:05:00")
    gate, calls, applied = asyncio.Event(), [], []

    async def set_time(call):
        calls.append(call.data["time"])
        await gate.wait()
        applied.append(call.data["time"])

    hass.services.async_register("time", "set_value", set_time)
    hass.services.async_register("input_text", "set_value", lambda call: hass.states.async_set("input_text.switch_bedtime", call.data["value"]))
    hass.services.async_register("number", "set_value", lambda call: None)
    hass.services.async_register("switch", "turn_on", lambda call: None)
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "free_time_switch.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    inputs = {**REQUIRED_INPUTS["free_time_switch.yaml"], "allowance": -1, "bedtime_entity": "time.switch_bedtime", "bedtime_helper": "input_text.switch_bedtime"}
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": inputs}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "free", "alias": "free"}]})
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "bedtime", "bonusUntil": None})
    for _ in range(20):
        await asyncio.sleep(0)
    assert hass.states.get("input_text.switch_bedtime").state == "18:30:00>19:05:00"  # not cleared mid-call
    gate.set()
    await hass.async_block_till_done()
    assert applied == calls and set(calls) == {"18:30:00"}  # no call was cut off
    # The Switch hasn't reported it yet, so the helper still remembers.
    assert hass.states.get("input_text.switch_bedtime").state == "18:30:00>19:05:00"
    hass.states.async_set("time.switch_bedtime", "18:30:00")
    await hass.async_block_till_done()
    assert hass.states.get("input_text.switch_bedtime").state == ""


async def test_free_time_switch_retries_a_restore_that_did_not_apply(hass, freezer):
    freezer.move_to("2026-12-15T19:03:00-08:00")
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "bedtime"})
    hass.states.async_set("number.switch_time", "-1")
    hass.states.async_set("time.switch_bedtime", "19:05:00")
    hass.states.async_set("input_text.switch_bedtime", "18:30:00>19:05:00")
    calls = []
    hass.services.async_register("time", "set_value", lambda call: calls.append(call.data["time"]))  # never applies
    hass.services.async_register("input_text", "set_value", lambda call: hass.states.async_set("input_text.switch_bedtime", call.data["value"]))
    hass.services.async_register("number", "set_value", lambda call: None)
    hass.services.async_register("switch", "turn_on", lambda call: None)
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "free_time_switch.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    inputs = {**REQUIRED_INPUTS["free_time_switch.yaml"], "allowance": -1, "bedtime_entity": "time.switch_bedtime", "bedtime_helper": "input_text.switch_bedtime"}
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": inputs}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "free", "alias": "free"}]})
    await hass.async_block_till_done()
    for _ in range(2):
        await hass.services.async_call("automation", "trigger", {"entity_id": "automation.free", "skip_condition": False}, blocking=True)
        await hass.async_block_till_done()
    assert (calls, hass.states.get("input_text.switch_bedtime").state) == (["18:30:00", "18:30:00"], "18:30:00>19:05:00")


def _kinwall_routine(cutoff="18:30", checked="2026-12-15T00:01:00-08:00", enabled=True, **extra):
    return {"enabled": enabled, "effectiveCutoff": cutoff, "checkedAt": checked, **extra}


async def _switch_bedtime_automation(hass, bedtime, saved):
    """free_time_switch with a bedtime and helper whose fakes apply right away; returns the calls."""
    hass.states.async_set("number.switch_time", "-1")
    hass.states.async_set("time.switch_bedtime", bedtime)
    hass.states.async_set("input_text.switch_bedtime", saved)
    calls = []

    def set_time(call):
        calls.append(call.data["time"])
        hass.states.async_set("time.switch_bedtime", call.data["time"])

    hass.services.async_register("time", "set_value", set_time)
    hass.services.async_register("input_text", "set_value", lambda call: hass.states.async_set("input_text.switch_bedtime", call.data["value"]))
    hass.services.async_register("number", "set_value", lambda call: None)
    hass.services.async_register("switch", "turn_on", lambda call: None)
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "free_time_switch.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    inputs = {**REQUIRED_INPUTS["free_time_switch.yaml"], "allowance": -1, "bedtime_entity": "time.switch_bedtime", "bedtime_helper": "input_text.switch_bedtime"}
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": inputs}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "free", "alias": "free"}]})
    await hass.async_block_till_done()
    return calls


@pytest.mark.parametrize(("now", "state", "attrs", "bedtime", "saved", "calls", "saved_after"), [
    # Today's Kinwall bedtime, once Kinwall has checked today.
    ("08:00", "off", {"reason": "scheduled", **_kinwall_routine()}, "18:00:00", "", ["18:30:00"], "2026-12-15 18:30:00"),
    ("08:00", "off", {"reason": "scheduled", **_kinwall_routine()}, "18:30:00", "2026-12-14 18:30:00", [], "2026-12-15 18:30:00"),
    # A grown-up changed it on the Switch after it followed Kinwall today: leave it.
    ("15:00", "off", {"reason": "routine", **_kinwall_routine()}, "19:00:00", "2026-12-15 18:30:00", [], "2026-12-15 18:30:00"),
    # Changed in Kinwall's settings: follow again.
    ("15:00", "off", {"reason": "routine", **_kinwall_routine("19:15")}, "18:30:00", "2026-12-15 18:30:00", ["19:15:00"], "2026-12-15 19:15:00"),
    # Just after midnight the sensor still shows yesterday's check: wait for today's.
    ("00:00:30", "off", {"reason": "bedtime", **_kinwall_routine("19:00", "2026-12-14T23:59:00-08:00")}, "18:30:00", "2026-12-14 18:30:00", [], "2026-12-14 18:30:00"),
    ("08:00", "off", {"reason": "off", **_kinwall_routine(enabled=False)}, "18:00:00", "", [], ""),  # routine mode off
    # Changed by hand during Free time: kept for the rest of the day.
    ("19:40", "off", {"reason": "bedtime", **_kinwall_routine()}, "18:00:00", "manual", [], "2026-12-15 18:30:00"),
    # Back from a move: the day it followed Kinwall comes back too.
    ("19:04", "off", {"reason": "bedtime", **_kinwall_routine()}, "18:30:00", "18:30:00>19:05:00>2026-12-15 18:30:00", [], "2026-12-15 18:30:00"),
    ("19:03", "off", {"reason": "bedtime", **_kinwall_routine()}, "19:05:00", "18:30:00>19:05:00>2026-12-15 18:30:00", ["18:30:00"], "2026-12-15 18:30:00"),  # put back, then reported
    # Bonus Free time past Kinwall's bedtime still moves it, remembering the day.
    ("18:32", "on", {"reason": "bonus", "bonusUntil": "2026-12-15T19:02:30-08:00", **_kinwall_routine()}, "18:30:00", "2026-12-15 18:30:00", ["19:05:00"], "18:30:00>19:05:00>2026-12-15 18:30:00"),
    # Not followed yet today: the usual bedtime saved is Kinwall's, not the Switch's old one.
    ("18:32", "on", {"reason": "bonus", "bonusUntil": "2026-12-15T19:02:30-08:00", **_kinwall_routine()}, "18:00:00", "", ["19:05:00"], "18:30:00>19:05:00"),
])
async def test_free_time_switch_bedtime_follows_kinwall(hass, freezer, now, state, attrs, bedtime, saved, calls, saved_after):
    freezer.move_to(f"2026-12-15T{now}{'' if now.count(':') == 2 else ':00'}-08:00")
    hass.states.async_set("binary_sensor.maya_free_time", state, attrs)
    made = await _switch_bedtime_automation(hass, bedtime, saved)
    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.free", "skip_condition": False}, blocking=True)
    await hass.async_block_till_done()
    assert (made, hass.states.get("input_text.switch_bedtime").state) == (calls, saved_after)


async def test_free_time_switch_follows_kinwall_after_midnight_and_settings_edits(hass, freezer):
    """Wednesday's bedtime is 7:00 PM in Kinwall; Tuesday's was 6:30 PM."""
    freezer.move_to("2026-12-15T23:59:00-08:00")
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "bedtime", **_kinwall_routine(checked="2026-12-15T23:50:00-08:00")})
    calls = await _switch_bedtime_automation(hass, "18:30:00", "2026-12-15 18:30:00")
    freezer.move_to("2026-12-16T00:00:30-08:00")
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "bedtime", **_kinwall_routine(checked="2026-12-15T23:59:30-08:00")})
    await hass.async_block_till_done()
    assert calls == []  # still Tuesday's routine
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "scheduled", **_kinwall_routine("19:00", "2026-12-16T00:00:45-08:00")})
    await hass.async_block_till_done()
    assert (calls, hass.states.get("input_text.switch_bedtime").state) == (["19:00:00"], "2026-12-16 19:00:00")
    # A grown-up changes it on the Switch; later checks the same day leave it.
    hass.states.async_set("time.switch_bedtime", "20:00:00")
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "routine", **_kinwall_routine("19:00", "2026-12-16T15:00:00-08:00")})
    await hass.async_block_till_done()
    assert calls == ["19:00:00"]
    # Free time's end changes in Kinwall: bedtime follows.
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "routine", **_kinwall_routine("19:30", "2026-12-16T15:05:00-08:00")})
    await hass.async_block_till_done()
    assert (calls, hass.states.get("input_text.switch_bedtime").state) == (["19:00:00", "19:30:00"], "2026-12-16 19:30:00")


async def test_free_time_switch_retries_following_kinwall_when_nintendo_fails(hass, freezer):
    freezer.move_to("2026-12-15T08:00:00-08:00")
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "scheduled", **_kinwall_routine()})
    await _switch_bedtime_automation(hass, "18:00:00", "")

    def fail(call):
        raise HomeAssistantError("Nintendo is unavailable")

    hass.services.async_register("time", "set_value", fail)
    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.free", "skip_condition": False}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("input_text.switch_bedtime").state == ""  # not noted, so the next update tries again


@pytest.mark.parametrize(("free_time", "attrs", "expected"), [
    ("", None, "18:00:00"),  # the fixed usual bedtime
    ("binary_sensor.maya_free_time", {"reason": "scheduled", **_kinwall_routine("19:00", "2026-12-16T00:00:00-08:00")}, "19:00:00"),
    ("binary_sensor.maya_free_time", {"reason": "off", **_kinwall_routine("19:00", "2026-12-16T00:00:00-08:00", enabled=False)}, "18:00:00"),
])
async def test_switch_bedtime_goes_back_to_kinwalls_bedtime(hass, freezer, free_time, attrs, expected):
    freezer.move_to("2026-12-15T23:59:59-08:00")
    if attrs:
        hass.states.async_set(free_time, "off", attrs)
    hass.states.async_set("time.switch_bedtime", "20:00:00")
    hass.states.async_set("input_boolean.moved", "on")
    set_values = []
    hass.services.async_register("time", "set_value", lambda call: set_values.append(call.data["time"]))
    hass.services.async_register("input_boolean", "turn_off", lambda call: None)
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "reward_switch_bedtime.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    inputs = {**REQUIRED_INPUTS["reward_switch_bedtime.yaml"], "free_time_entity": free_time}
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": inputs}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "sw", "alias": "sw"}]})
    await hass.async_block_till_done()
    freezer.move_to("2026-12-16T00:00:00-08:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert set_values == [expected]


async def test_switch_bedtime_waits_for_kinwalls_check_of_the_new_day(hass, freezer):
    freezer.move_to("2026-12-15T23:59:59-08:00")
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "bedtime", **_kinwall_routine("18:30", "2026-12-15T23:59:00-08:00")})
    hass.states.async_set("time.switch_bedtime", "20:00:00")
    hass.states.async_set("input_boolean.moved", "on")
    set_values = []
    hass.services.async_register("time", "set_value", lambda call: set_values.append(call.data["time"]))
    hass.services.async_register("input_boolean", "turn_off", lambda call: None)
    blueprint = Blueprint(load_yaml(BLUEPRINTS / "reward_switch_bedtime.yaml"), expected_domain="automation", schema=AUTOMATION_BLUEPRINT_SCHEMA)
    inputs = {**REQUIRED_INPUTS["reward_switch_bedtime.yaml"], "free_time_entity": "binary_sensor.maya_free_time"}
    config = BlueprintInputs(blueprint, {"use_blueprint": {"path": "x", "input": inputs}}).async_substitute()
    assert await async_setup_component(hass, "automation", {"automation": [{**config, "id": "sw", "alias": "sw"}]})
    await hass.async_block_till_done()
    freezer.move_to("2026-12-16T00:00:00-08:00")
    async_fire_time_changed(hass)
    for _ in range(20):  # the run is waiting, so block_till_done would too
        await asyncio.sleep(0)
    assert set_values == []
    hass.states.async_set("binary_sensor.maya_free_time", "off", {"reason": "scheduled", **_kinwall_routine("19:00", "2026-12-16T00:00:50-08:00")})
    await hass.async_block_till_done()
    assert set_values == ["19:00:00"]
