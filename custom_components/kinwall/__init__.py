"""The Kinwall integration."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets

from aiohttp import ClientError
from aiohttp.web import Request, Response
from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, CONF_URL, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.network import get_url
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .api import KinwallApiError, KinwallAuthError, KinwallClient, describe, is_private_host
from .const import (
    ALL_WEBHOOK_EVENTS,
    CONF_KINWALL_WEBHOOK_EVENTS,
    CONF_KINWALL_WEBHOOK_ID,
    CONF_KINWALL_WEBHOOK_SECRET,
    CONF_KINWALL_WEBHOOK_URL,
    CONF_WEBHOOK_ID,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    EVENT_PREFIX,
    OPT_POLL_INTERVAL,
    SIGNATURE_HEADER,
)
from .coordinator import KinwallCoordinator
from .entity import FAMILY_DEVICE_KEY, feature_of
from .services import async_setup_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.CALENDAR, Platform.TODO, Platform.SENSOR, Platform.BINARY_SENSOR, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    session = async_get_clientsession(hass)
    client = KinwallClient(session, entry.data[CONF_URL], entry.data[CONF_API_KEY])
    poll_interval = entry.options.get(OPT_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
    coordinator = KinwallCoordinator(hass, client, poll_interval)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    # Create the "Family" device up front so member devices (set up by the entity platforms
    # below, in undefined order) can hang off it by id.
    family_device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, f"{entry.entry_id}_{FAMILY_DEVICE_KEY}")},
        name="Family",
        manufacturer="Kinwall",
    )
    coordinator.family_device_id = family_device.id

    await _async_register_webhook(hass, entry, client)

    _async_remove_switched_off(hass, entry, coordinator)
    _async_remove_pet_leftovers(hass, entry, coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    _async_reload_on_feature_change(hass, entry, coordinator)
    return True


@callback
def _async_remove_switched_off(hass: HomeAssistant, entry: ConfigEntry, coordinator: KinwallCoordinator) -> None:
    """Drop entities of features the family turned off in Kinwall; turning one back on recreates them."""
    registry = er.async_get(hass)
    for reg in er.async_entries_for_config_entry(registry, entry.entry_id):
        if not coordinator.feature_on(feature_of(entry, reg.unique_id)):
            registry.async_remove(reg.entity_id)


# What integration versions before pets were left out (1.14.0 and older) made for every member, pets
# too, by unique ID after "<entry_id>_". Pets keep only their calendar.
PET_LEFTOVERS = (
    (Platform.SENSOR, "sensor_{}_points_today"), (Platform.SENSOR, "sensor_{}_points_week"),
    (Platform.SENSOR, "sensor_{}_chores_remaining_today"), (Platform.TODO, "todo_{}"), (Platform.BINARY_SENSOR, "routine_{}"),
)


@callback
def _async_remove_pet_leftovers(hass: HomeAssistant, entry: ConfigEntry, coordinator: KinwallCoordinator) -> None:
    """Remove a pet's points, chores and Free time entities left from an older version.

    Only exact unique IDs of members Kinwall says are pets, so a person's entities (and their history)
    are never touched. It runs after the first refresh, which fails setup when the members can't be
    read, so a server problem removes nothing.
    """
    registry = er.async_get(hass)
    for member in coordinator.data.members:
        if member.get("kind") != "pet":
            continue
        for platform, pattern in PET_LEFTOVERS:
            entity_id = registry.async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{pattern.format(member['id'])}")
            if entity_id:
                registry.async_remove(entity_id)


@callback
def _async_reload_on_feature_change(hass: HomeAssistant, entry: ConfigEntry, coordinator: KinwallCoordinator) -> None:
    """One reload when Chores or Lists is turned off or on in Kinwall, to remove or add their entities."""
    gated = lambda: (coordinator.feature_on("chores"), coordinator.feature_on("lists"))  # noqa: E731
    at_setup = gated()
    scheduled = False

    @callback
    def _changed() -> None:
        nonlocal scheduled
        if not scheduled and gated() != at_setup:
            scheduled = True  # once: further updates before the reload don't queue another
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(coordinator.async_add_listener(_changed))


async def async_remove_config_entry_device(hass: HomeAssistant, entry: ConfigEntry, device: dr.DeviceEntry) -> bool:
    """Let a device be deleted only once Kinwall, read just now, no longer has its member or wall screen.

    Entities aren't removed on their own when a member is missing (a server hiccup mustn't cost a
    person's history); they show unavailable until someone deletes the device here.
    """
    coordinator: KinwallCoordinator | None = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is None or not coordinator.last_update_success:
        return False
    prefix = f"{entry.entry_id}_"
    keys = [ident.removeprefix(prefix) for domain, ident in device.identifiers if domain == DOMAIN and ident.startswith(prefix)]
    if len(keys) != 1 or keys[0] == FAMILY_DEVICE_KEY:
        return False
    key = keys[0]
    if key.startswith("display_"):
        night = coordinator.data.night_screen
        return night is not None and all(f"display_{d['id']}" != key for d in night.get("displays", []))
    return all(m["id"] != key for m in coordinator.data.members)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        webhook_id = entry.data.get(CONF_WEBHOOK_ID)
        if webhook_id:
            webhook.async_unregister(hass, webhook_id)
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Delete Kinwall's webhook only when the entry goes: a reload keeps it, and setup reuses it."""
    kinwall_webhook_id = entry.data.get(CONF_KINWALL_WEBHOOK_ID)
    if kinwall_webhook_id:
        session = async_get_clientsession(hass)
        client = KinwallClient(session, entry.data[CONF_URL], entry.data[CONF_API_KEY])
        try:
            await client.delete_webhook(kinwall_webhook_id)
        except Exception as err:  # noqa: BLE001 - best effort cleanup
            _LOGGER.debug("Kinwall: could not delete server-side webhook: %s", err)


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


_is_private_host = is_private_host  # shared with the config flow, so both agree on "your network"


WEBHOOK_WARNED = f"{DOMAIN}_webhook_warned"  # entry IDs already told why live updates are off, this run


def _log_webhook_refused(hass: HomeAssistant, entry: ConfigEntry, callback_url: str, err: KinwallApiError) -> None:
    """Say once per Home Assistant run why Kinwall won't push, not on every reload."""
    warned: set[str] = hass.data.setdefault(WEBHOOK_WARNED, set())
    hint = (
        " A Kinwall you run yourself on your network needs ALLOW_PRIVATE_WEBHOOK_URLS=1 to reach Home "
        "Assistant (the Kinwall app sets it)." if is_private_host(entry.data[CONF_URL]) else ""
    )
    level = logging.DEBUG if entry.entry_id in warned else logging.WARNING
    warned.add(entry.entry_id)
    _LOGGER.log(
        level, "Kinwall refused Home Assistant's address for live updates (%s): %s. Until that's fixed, Home "
        "Assistant checks Kinwall every %s seconds instead.%s", callback_url, err.reason or err,
        entry.options.get(OPT_POLL_INTERVAL, DEFAULT_POLL_INTERVAL), hint,
    )


async def _async_register_webhook(hass: HomeAssistant, entry: ConfigEntry, client: KinwallClient) -> None:
    """Register an HA webhook and point a new Kinwall webhook at it."""
    webhook_id = entry.data.get(CONF_WEBHOOK_ID)
    kinwall_webhook_id = entry.data.get(CONF_KINWALL_WEBHOOK_ID)
    secret = entry.data.get(CONF_KINWALL_WEBHOOK_SECRET)

    new_data = dict(entry.data)
    if not webhook_id:
        webhook_id = webhook.async_generate_id()
        new_data[CONF_WEBHOOK_ID] = webhook_id
    # The secret comes before the HA webhook exists: _handle_webhook refuses everything without
    # one. An older entry that has none gets one now, and any Kinwall webhook it registered
    # without it is replaced below with one that signs.
    unsigned = not secret
    if unsigned:
        secret = secrets.token_hex(32)
        new_data[CONF_KINWALL_WEBHOOK_SECRET] = secret

    remote = not _is_private_host(entry.data[CONF_URL])
    try:
        # A Kinwall on the LAN (the add-on, a NAS) can reach HA's internal URL. A hosted or
        # otherwise remote Kinwall can only reach a public one, so that case insists on HA's
        # external URL (Settings → System → Network) rather than silently falling back to a LAN
        # address the server would refuse.
        if remote:
            base_url = get_url(hass, allow_internal=False, allow_ip=False, prefer_external=True)
        else:
            base_url = get_url(hass, prefer_external=False, allow_internal=True)
        ir.async_delete_issue(hass, DOMAIN, f"external_url_{entry.entry_id}")
    except Exception:  # noqa: BLE001 - NoURLAvailableError: nothing configured/derivable
        if remote:
            _LOGGER.warning(
                "Kinwall at %s is not on your network, so it needs Home Assistant's external URL to push updates; "
                "set it under Settings → System → Network. Falling back to polling.", entry.data[CONF_URL],
            )
            ir.async_create_issue(
                hass, DOMAIN, f"external_url_{entry.entry_id}", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                translation_key="external_url_required", translation_placeholders={"url": entry.data[CONF_URL]},
            )
        else:
            _LOGGER.warning("Kinwall: no HA base URL available; skipping push webhook registration")
        webhook.async_register(hass, DOMAIN, "Kinwall", webhook_id, _handle_webhook)
        if new_data != entry.data:
            hass.config_entries.async_update_entry(entry, data=new_data)
        return

    callback_url = f"{base_url}{webhook.async_generate_path(webhook_id)}"

    # HA's URL changed since we registered (external URL set or corrected), that webhook had no
    # secret, or it predates events added to ALL_WEBHOOK_EVENTS: replace it.
    stale = (
        unsigned
        or entry.data.get(CONF_KINWALL_WEBHOOK_URL) not in (None, callback_url)
        or entry.data.get(CONF_KINWALL_WEBHOOK_EVENTS) != ALL_WEBHOOK_EVENTS
    )
    # Like the first refresh: a rejected key asks to reauthenticate, an unreachable Kinwall retries setup.
    try:
        if kinwall_webhook_id and stale:
            try:
                await client.delete_webhook(kinwall_webhook_id)
            except KinwallApiError as err:
                _LOGGER.debug("Kinwall: old webhook %s not removed: %s", kinwall_webhook_id, err)
            kinwall_webhook_id = None

        if not kinwall_webhook_id:
            try:
                created = await client.create_webhook(callback_url, secret, ALL_WEBHOOK_EVENTS)
                kinwall_webhook_id = created["id"]
            except KinwallApiError as err:
                _log_webhook_refused(hass, entry, callback_url, err)
                kinwall_webhook_id = None
            else:
                hass.data.get(WEBHOOK_WARNED, set()).discard(entry.entry_id)
            new_data[CONF_KINWALL_WEBHOOK_ID] = kinwall_webhook_id
            new_data[CONF_KINWALL_WEBHOOK_URL] = callback_url if kinwall_webhook_id else None
            new_data[CONF_KINWALL_WEBHOOK_EVENTS] = list(ALL_WEBHOOK_EVENTS) if kinwall_webhook_id else None
    except KinwallAuthError as err:
        raise ConfigEntryAuthFailed("Kinwall API key rejected") from err
    except (ClientError, TimeoutError) as err:
        raise ConfigEntryNotReady(f"Kinwall unreachable while registering its webhook: {describe(err)}") from err

    if new_data != entry.data:
        hass.config_entries.async_update_entry(entry, data=new_data)

    webhook.async_register(hass, DOMAIN, "Kinwall", webhook_id, _handle_webhook)


async def _handle_webhook(hass: HomeAssistant, webhook_id: str, request: Request) -> Response:
    """Verify HMAC, fire an HA bus event, and trigger a coordinator refresh."""
    body = await request.read()

    entry = next(
        (e for e in hass.config_entries.async_entries(DOMAIN) if e.data.get(CONF_WEBHOOK_ID) == webhook_id),
        None,
    )
    if entry is None:
        return Response(status=404)

    # Fail closed: no secret means nothing can be verified, so nothing is accepted.
    secret = entry.data.get(CONF_KINWALL_WEBHOOK_SECRET)
    signature = request.headers.get(SIGNATURE_HEADER, "")
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest() if secret else ""
    if not secret or not hmac.compare_digest(expected, signature):
        _LOGGER.warning("Kinwall: rejected webhook with a missing or invalid signature")
        return Response(status=401)

    try:
        payload = json.loads(body)
    except ValueError:
        return Response(status=400)

    event_type = payload.get("type", "unknown")
    hass.bus.async_fire(f"{EVENT_PREFIX}{event_type.replace('.', '_')}", payload.get("data", {}))

    coordinator: KinwallCoordinator | None = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is not None:
        # Debounced, so a burst of webhooks is one or two refreshes of what changed.
        await coordinator.async_request_refresh()

    return Response(status=200)
