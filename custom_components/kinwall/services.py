"""Actions: import a recipe (e.g. a meal kit's), plan a meal, sync events into a Kinwall calendar, add
items to a Kinwall list, and start or end the Night screen on wall screens."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .api import KinwallApiError, KinwallAuthError, KinwallClient
from .const import DOMAIN
from .coordinator import KinwallCoordinator

ATTR_CONFIG_ENTRY = "config_entry"
SLOTS = ["breakfast", "lunch", "dinner", "snack"]

_INGREDIENT = vol.Any(
    cv.string,
    vol.Schema({vol.Required("text"): cv.string, vol.Optional("pantry"): cv.boolean, vol.Optional("category"): vol.Any(None, cv.string)}),
)

_TIMER = vol.Schema({vol.Optional("name"): vol.Any(None, cv.string), vol.Required("minutes"): vol.All(vol.Coerce(float), vol.Range(min=0, min_included=False, max=1440))})

# A step: text (several lines become bullets in Kinwall), or its text, bullets, photo, title
# (caption is the same thing, as HelloFresh calls it) and timers.
_STEP = vol.Any(
    cv.string,
    vol.Schema({
        vol.Optional("text"): vol.Any(None, cv.string), vol.Optional("bullets"): vol.Any(None, [cv.string]), vol.Optional("image_url"): vol.Any(None, cv.url),
        vol.Optional("title"): vol.Any(None, cv.string), vol.Optional("caption"): vol.Any(None, cv.string), vol.Optional("timers"): vol.Any(None, [_TIMER]),
    }),
)

def _whole(what: str, maximum: int) -> Any:
    """Whole numbers only; don't silently round a fractional one down."""
    def validate(value: Any) -> int:
        number = cv.positive_int(value)
        if isinstance(value, bool) or float(value) != number:
            raise vol.Invalid(f"{what} must be a whole number")
        return vol.Range(min=1, max=maximum)(number)
    return validate


IMPORT_RECIPE_SCHEMA = vol.Schema({
    vol.Optional(ATTR_CONFIG_ENTRY): cv.string,
    vol.Optional("source", default="hellofresh"): cv.string,
    vol.Required("external_id"): cv.string,
    vol.Required("name"): cv.string,
    vol.Optional("description"): vol.Any(None, cv.string),
    vol.Optional("source_url"): vol.Any(None, cv.url),
    vol.Optional("image_url"): vol.Any(None, cv.url),
    vol.Optional("servings"): vol.Any(None, vol.Coerce(float)),
    vol.Optional("prep_minutes"): vol.Any(None, vol.Coerce(int)),
    vol.Optional("total_minutes"): vol.Any(None, vol.Coerce(int)),
    vol.Optional("ingredients", default=list): [_INGREDIENT],
    vol.Optional("steps"): vol.Any(None, [_STEP]),
    vol.Optional("kit_received"): vol.Any(None, cv.date),
    vol.Optional("kit_quantity"): _whole("Meal kit quantity", 20),
    vol.Optional("kit_servings"): vol.Any(None, _whole("Meal kit servings", 100)),
    vol.Optional("kit_provider"): vol.All(cv.string, vol.Length(max=50)),
    vol.Optional("plan_date"): vol.Any(None, cv.date),
    vol.Optional("plan_slot", default="dinner"): vol.In(SLOTS),
    vol.Optional("plan_servings"): vol.Any(None, vol.Coerce(float)),
    vol.Optional("plan_calendar_id"): vol.Any(None, cv.string),
})

def _when(value: Any) -> date | datetime:
    """A date ("2026-10-07") or a date-time (naive ones are Home Assistant's local time)."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=dt_util.get_default_time_zone())
    if isinstance(value, date):
        return value
    text = cv.string(value).strip()
    parsed = dt_util.parse_datetime(text) if ":" in text else dt_util.parse_date(text)
    if parsed is None:
        raise vol.Invalid(f"not a date or date-time: {text}")
    return _when(parsed)


_EVENT = vol.Schema({
    vol.Required("external_id"): cv.string,
    vol.Required("title"): cv.string,
    vol.Required("start"): _when,
    vol.Required("end"): _when,
    vol.Optional("all_day", default=False): cv.boolean,
    vol.Optional("notes"): vol.Any(None, cv.string),
    vol.Optional("location"): vol.Any(None, cv.string),
    vol.Optional("busy"): cv.boolean,
})

SYNC_EVENTS_SCHEMA = vol.Schema({
    vol.Optional(ATTR_CONFIG_ENTRY): cv.string,
    vol.Required("calendar_id"): cv.string,
    vol.Optional("source", default="home_assistant"): cv.string,
    vol.Optional("from"): vol.Any(None, cv.date),
    vol.Optional("to"): vol.Any(None, cv.date),
    vol.Optional("events", default=list): [_EVENT],
})

PLAN_MEAL_SCHEMA = vol.All(
    vol.Schema({
        vol.Optional(ATTR_CONFIG_ENTRY): cv.string,
        vol.Required("date"): cv.date,
        vol.Optional("slot", default="dinner"): vol.In(SLOTS),
        vol.Optional("title"): cv.string,
        vol.Optional("recipe_id"): cv.string,
        vol.Optional("servings"): vol.Coerce(float),
        vol.Optional("notes"): cv.string,
    }),
    cv.has_at_least_one_key("title", "recipe_id"),
)


def _client(hass: HomeAssistant, call: ServiceCall) -> KinwallClient:
    return _coordinator(hass, call).client


def _coordinator(hass: HomeAssistant, call: ServiceCall) -> KinwallCoordinator:
    """The coordinator of the chosen entry, or of the only loaded one."""
    entries = [e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]
    wanted = call.data.get(ATTR_CONFIG_ENTRY)
    if wanted:
        entries = [e for e in entries if e.entry_id == wanted]
        if not entries:
            raise ServiceValidationError(f"No loaded Kinwall entry with id {wanted}")
    elif len(entries) != 1:
        raise ServiceValidationError(
            "No Kinwall entry is loaded" if not entries else "More than one Kinwall is set up: choose one with config_entry"
        )
    return hass.data[DOMAIN][entries[0].entry_id]


async def _call(what: str, request) -> Any:
    """Turn API failures into errors an automation's trace explains."""
    try:
        return await request
    except KinwallAuthError as err:
        raise HomeAssistantError(f"Kinwall rejected the API key while trying to {what}; reauthenticate the integration") from err
    except KinwallApiError as err:
        if err.status == 403:
            raise HomeAssistantError(
                f"Kinwall refused to {what}: the integration's API key is a display key. "
                "This needs an admin key (in Kinwall: Settings → Access → Advanced: connected apps, API keys and webhooks → API Keys "
                "→ New admin key); reconfigure the integration with one."
            ) from err
        raise HomeAssistantError(f"Kinwall could not {what}: {err.reason or err}") from err


def _step(step: str | dict[str, Any]) -> str | dict[str, Any]:
    """A step as Kinwall's import takes it (imageUrl, and no empty fields)."""
    if isinstance(step, str):
        return step
    out = {"text": step.get("text") or "", "bullets": step.get("bullets") or []}
    if step.get("image_url"):
        out["imageUrl"] = step["image_url"]
    if title := step.get("title") or step.get("caption"):
        out["title"] = title
    if step.get("timers"):
        out["timers"] = [{"name": t.get("name"), "minutes": t["minutes"]} for t in step["timers"]]
    return out


async def _import_recipe(call: ServiceCall) -> ServiceResponse:
    d = call.data
    payload: dict[str, Any] = {"source": d["source"], "externalId": d["external_id"], "name": d["name"], "ingredients": d["ingredients"]}
    for key, api_key in (("description", "description"), ("source_url", "sourceUrl"), ("image_url", "imageUrl"), ("servings", "servings"), ("prep_minutes", "prepMinutes"), ("total_minutes", "totalMinutes")):
        if d.get(key) is not None:
            payload[api_key] = d[key]
    if d.get("steps") is not None:
        payload["steps"] = [_step(s) for s in d["steps"]]
    if d.get("kit_received") is not None:  # older servers reject unknown fields
        payload["kit"] = {"receivedOn": d["kit_received"].isoformat()}
        for key, api_key in (("kit_quantity", "quantity"), ("kit_provider", "provider"), ("kit_servings", "servings")):
            if d.get(key) is not None:
                payload["kit"][api_key] = d[key]
    if d.get("plan_date") is not None:
        payload["plan"] = {"date": d["plan_date"].isoformat(), "slot": d["plan_slot"]}
        if d.get("plan_servings") is not None:
            payload["plan"]["servings"] = d["plan_servings"]
        if d.get("plan_calendar_id"):  # empty = no calendar event
            payload["plan"]["calendarId"] = d["plan_calendar_id"]
    coordinator = _coordinator(call.hass, call)
    coordinator.require("meals")
    return await _call("import the recipe", coordinator.client.import_recipe(payload))


async def _plan_meal(call: ServiceCall) -> ServiceResponse:
    d = call.data
    payload: dict[str, Any] = {"date": d["date"].isoformat(), "slot": d["slot"]}
    for key, api_key in (("title", "title"), ("recipe_id", "recipeId"), ("servings", "servings"), ("notes", "notes")):
        if d.get(key) is not None:
            payload[api_key] = d[key]
    if "recipe_id" not in d:
        payload["mealKind"] = "freeform"
    coordinator = _coordinator(call.hass, call)
    coordinator.require("meals")
    return await _call("plan the meal", coordinator.client.create_meal(payload))


def _iso(value: date | datetime, all_day: bool) -> str:
    """All-day events as dates; timed ones as date-times with their offset."""
    if all_day:
        return (value.date() if isinstance(value, datetime) else value).isoformat()
    if not isinstance(value, datetime):
        value = datetime.combine(value, datetime.min.time(), dt_util.get_default_time_zone())
    return value.isoformat()


async def _sync_events(call: ServiceCall) -> ServiceResponse:
    d = call.data
    payload: dict[str, Any] = {"source": d["source"]}
    for key in ("from", "to"):
        if d.get(key) is not None:
            payload[key] = d[key].isoformat()
    events = []
    for e in d["events"]:
        event = {"externalId": e["external_id"], "title": e["title"], "start": _iso(e["start"], e["all_day"]), "end": _iso(e["end"], e["all_day"]), "allDay": e["all_day"]}
        for key in ("notes", "location"):
            if e.get(key):
                event[key] = e[key]
        if "busy" in e:  # only when given: false shows it as free in Kinwall
            event["busy"] = e["busy"]
        events.append(event)
    payload["events"] = events
    return await _call("sync the events", _client(call.hass, call).sync_events(d["calendar_id"], payload))


_LIST_ITEM = vol.Schema({
    vol.Optional("external_id"): cv.string,
    vol.Required("title"): cv.string,
    vol.Optional("quantity"): vol.Any(None, vol.Coerce(str)),
    vol.Optional("notes"): vol.Any(None, cv.string),
    vol.Optional("category"): vol.Any(None, cv.string),
    vol.Optional("due_date"): vol.Any(None, cv.date),
})

ADD_LIST_ITEMS_SCHEMA = vol.Schema({
    vol.Optional(ATTR_CONFIG_ENTRY): cv.string,
    vol.Required("list"): cv.string,
    vol.Optional("items", default=list): [_LIST_ITEM],
})


def _list_id(hass: HomeAssistant, value: str) -> str:
    """A Kinwall list ID from its to-do entity, or the ID itself."""
    if not value.startswith("todo."):
        return value
    reg = er.async_get(hass).async_get(value)
    if not reg or reg.platform != DOMAIN or "_list_" not in reg.unique_id:
        raise ServiceValidationError(f"{value} is not a Kinwall list")
    return reg.unique_id.split("_list_", 1)[1]


async def _add_list_items(call: ServiceCall) -> ServiceResponse:
    coordinator = _coordinator(call.hass, call)
    coordinator.require("lists")
    list_id = _list_id(call.hass, call.data["list"])
    items = []
    for i in call.data["items"]:
        item: dict[str, Any] = {"title": i["title"]}
        # The same external_id on a list always makes the same item ID, so Kinwall adds it only once.
        if i.get("external_id"):
            item["id"] = str(uuid5(NAMESPACE_URL, f"kinwall:{list_id}:{i['external_id']}"))
        for key, api_key in (("quantity", "quantity"), ("notes", "notes"), ("category", "category"), ("due_date", "dueDate")):
            if i.get(key):
                item[api_key] = i[key].isoformat() if key == "due_date" else i[key]
        items.append(item)
    if not items:
        return {"items": []}
    added = await _call("add the items", coordinator.client.create_list_items(list_id, items))
    await coordinator.async_request_refresh()
    return {"items": added}


NIGHT_SCREEN_SCHEMA = vol.Schema({
    vol.Optional(ATTR_CONFIG_ENTRY): cv.string,
    vol.Required("on"): cv.boolean,
    vol.Optional("displays", default=list): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("hours"): vol.All(vol.Coerce(float), vol.Range(min=0, min_included=False, max=168)),
})


async def set_night_screen(coordinator: KinwallCoordinator, on: bool, displays: list[str] | None, hours: float | None = None) -> dict[str, Any]:
    """Start or end it (displays None = every wall screen) and show the new state right away."""
    what = f"{'start' if on else 'end'} the Night screen"
    state = await _call(what, coordinator.client.set_night_screen(on, displays, hours))
    coordinator.data.night_screen = state
    coordinator.async_set_updated_data(coordinator.data)
    return state


def _display_ids(hass: HomeAssistant, coordinator: KinwallCoordinator, values: list[str]) -> list[str] | None:
    """Kinwall display IDs from switch entities, display names or IDs. None = every wall screen."""
    known = (coordinator.data.night_screen or {}).get("displays", [])
    registry = er.async_get(hass)
    ids: list[str] = []
    for value in values:
        if value.startswith("switch."):
            reg = registry.async_get(value)
            if not reg or reg.platform != DOMAIN or "_night_screen_" not in reg.unique_id:
                raise ServiceValidationError(f"{value} is not a Kinwall Night screen switch")
            ids.append(reg.unique_id.split("_night_screen_", 1)[1])
            continue
        found = next((d["id"] for d in known if d["id"] == value or d["name"].lower() == value.strip().lower()), None)
        if found is None and known:
            raise ServiceValidationError(f"Kinwall has no paired display called {value}")
        ids.append(found or value)
    if "all" in ids:
        return None
    return list(dict.fromkeys(ids)) or None


async def _night_screen(call: ServiceCall) -> ServiceResponse:
    coordinator = _coordinator(call.hass, call)
    d = call.data
    return await set_night_screen(coordinator, d["on"], _display_ids(call.hass, coordinator, d["displays"]), d.get("hours"))


def async_setup_services(hass: HomeAssistant) -> None:
    hass.services.async_register(DOMAIN, "import_recipe", _import_recipe, schema=IMPORT_RECIPE_SCHEMA, supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "sync_events", _sync_events, schema=SYNC_EVENTS_SCHEMA, supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "add_list_items", _add_list_items, schema=ADD_LIST_ITEMS_SCHEMA, supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "plan_meal", _plan_meal, schema=PLAN_MEAL_SCHEMA, supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "night_screen", _night_screen, schema=NIGHT_SCREEN_SCHEMA, supports_response=SupportsResponse.OPTIONAL)
