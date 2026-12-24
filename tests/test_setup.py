"""End-to-end entry setup: registers the HA webhook and creates a Kinwall webhook."""
from homeassistant.const import CONF_API_KEY, CONF_URL
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kinwall.const import CONF_KINWALL_WEBHOOK_ID, CONF_WEBHOOK_ID, DOMAIN

BASE_URL = "http://kinwall.local:8080"


def _mock_full_refresh(aioclient_mock):
    aioclient_mock.get(f"{BASE_URL}/api/rev", json={"rev": 1})
    aioclient_mock.get(f"{BASE_URL}/api/settings", json={})  # a server without feature switches: all on
    aioclient_mock.get(f"{BASE_URL}/api/members", json=[{"id": "m1", "name": "Alice", "pointsToday": 0, "pointsWeek": 0}])
    aioclient_mock.get(f"{BASE_URL}/api/calendars", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/events", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/chores", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/chores/day", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/lists", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/displays/night-screen", status=404)  # a server older than 1.1.0


async def test_setup_entry_registers_webhook(hass, aioclient_mock):
    _mock_full_refresh(aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", json={"id": "wh_server_1"})

    hass.config.internal_url = "http://192.168.1.10:8123"

    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "fc_key"})
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.data[CONF_KINWALL_WEBHOOK_ID] == "wh_server_1"
    assert entry.data[CONF_WEBHOOK_ID]

    assert hass.states.get("sensor.alice_points_today") is not None

    aioclient_mock.delete(f"{BASE_URL}/api/webhooks/wh_server_1", json={"ok": True})
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


def test_private_host_detection() -> None:
    from custom_components.kinwall import _is_private_host

    for url in ("http://192.168.1.10:8080", "http://homeassistant.local:8080", "http://10.0.0.5", "http://localhost:8080", "http://[fd00::1]:8080", "http://100.64.0.1"):
        assert _is_private_host(url), url
    for url in ("https://duprey.kinwall.family", "http://8.8.8.8", "https://example.com:8443"):
        assert not _is_private_host(url), url


async def test_webhook_reregistered_when_ha_url_changes(hass, aioclient_mock):
    from custom_components.kinwall.const import CONF_KINWALL_WEBHOOK_SECRET, CONF_KINWALL_WEBHOOK_URL

    _mock_full_refresh(aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", json={"id": "wh_new"})
    aioclient_mock.delete(f"{BASE_URL}/api/webhooks/wh_old", json={"ok": True})
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={
        CONF_URL: BASE_URL, CONF_API_KEY: "fc_key", CONF_WEBHOOK_ID: "hook1",
        CONF_KINWALL_WEBHOOK_ID: "wh_old", CONF_KINWALL_WEBHOOK_SECRET: "s", CONF_KINWALL_WEBHOOK_URL: "http://10.0.0.1:8123/api/webhook/hook1",
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.data[CONF_KINWALL_WEBHOOK_ID] == "wh_new"
    assert entry.data[CONF_KINWALL_WEBHOOK_URL] == "http://192.168.1.10:8123/api/webhook/hook1"
    assert any(m == "DELETE" and str(u).endswith("/api/webhooks/wh_old") for m, u, *_ in aioclient_mock.mock_calls)


async def test_chore_binary_sensor_reflects_todays_completion(hass, aioclient_mock):
    aioclient_mock.get(f"{BASE_URL}/api/rev", json={"rev": 1})
    aioclient_mock.get(f"{BASE_URL}/api/settings", json={})  # a server without feature switches: all on
    aioclient_mock.get(f"{BASE_URL}/api/members", json=[{"id": "m1", "name": "Alice", "pointsToday": 0, "pointsWeek": 0}])
    aioclient_mock.get(f"{BASE_URL}/api/calendars", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/events", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/chores", json=[
        {"id": "c1", "title": "After school checklist", "memberId": "m1", "points": 5, "active": True, "listId": "l1"},
        {"id": "c2", "title": "Bins", "memberId": "m1", "points": 5, "active": True, "listId": None},
    ])
    aioclient_mock.get(f"{BASE_URL}/api/chores/day", json=[
        {"id": "c1", "title": "After school checklist", "memberId": "m1", "completed": True, "completedAt": "2026-09-28T20:00:00Z", "checklist": {"listId": "l1", "name": "After school", "total": 4, "done": 4}},
    ])
    aioclient_mock.get(f"{BASE_URL}/api/lists", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/displays/night-screen", status=404)  # a server older than 1.1.0
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", json={"id": "wh"})
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "fc_key"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    done = hass.states.get("binary_sensor.alice_after_school_checklist")
    assert done is not None and done.state == "on"
    assert done.attributes["checklist_done"] == 4 and done.attributes["due_today"] is True
    bins = hass.states.get("binary_sensor.alice_bins")
    assert bins is not None and bins.state == "off" and bins.attributes["due_today"] is False


async def test_secret_made_before_the_webhook_even_without_a_url(hass, aioclient_mock):
    """No HA URL for Kinwall to call: the HA webhook is still registered, so it needs a secret first."""
    from custom_components.kinwall.const import CONF_KINWALL_WEBHOOK_SECRET

    _mock_full_refresh(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "fc_key"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert len(entry.data[CONF_KINWALL_WEBHOOK_SECRET]) == 64


async def test_entry_without_a_secret_gets_one_and_a_new_kinwall_webhook(hass, aioclient_mock):
    """Older entries with a Kinwall webhook but no secret: replace that webhook with a signed one."""
    from custom_components.kinwall.const import CONF_KINWALL_WEBHOOK_SECRET, CONF_KINWALL_WEBHOOK_URL

    _mock_full_refresh(aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", json={"id": "wh_signed"})
    aioclient_mock.delete(f"{BASE_URL}/api/webhooks/wh_unsigned", json={"ok": True})
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={
        CONF_URL: BASE_URL, CONF_API_KEY: "fc_key", CONF_WEBHOOK_ID: "hook1",
        CONF_KINWALL_WEBHOOK_ID: "wh_unsigned", CONF_KINWALL_WEBHOOK_URL: "http://192.168.1.10:8123/api/webhook/hook1",
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.data[CONF_KINWALL_WEBHOOK_ID] == "wh_signed"
    secret = entry.data[CONF_KINWALL_WEBHOOK_SECRET]
    assert len(secret) == 64
    assert any(m == "DELETE" and str(u).endswith("/api/webhooks/wh_unsigned") for m, u, *_ in aioclient_mock.mock_calls)
    posts = [d for m, u, d, *_ in aioclient_mock.mock_calls if m == "POST" and str(u).endswith("/api/webhooks")]
    assert posts[-1]["secret"] == secret


async def test_diagnostics_redact_the_webhook_ids_and_url(hass, aioclient_mock):
    """Anyone with the HA webhook id (or Kinwall's copy of its URL) could post to it."""
    from custom_components.kinwall.diagnostics import async_get_config_entry_diagnostics

    _mock_full_refresh(aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", json={"id": "wh_server_1"})
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "fc_key"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    data = (await async_get_config_entry_diagnostics(hass, entry))["entry_data"]
    for key in ("api_key", "webhook_id", "kinwall_webhook_secret", "kinwall_webhook_url"):
        assert data[key] == "**REDACTED**", key


async def test_kinwall_webhook_replaced_when_the_events_list_grows(hass, aioclient_mock):
    """A webhook registered before the reward events were added is replaced once, with them."""
    from custom_components.kinwall.const import ALL_WEBHOOK_EVENTS, CONF_KINWALL_WEBHOOK_SECRET, CONF_KINWALL_WEBHOOK_URL

    _mock_full_refresh(aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", json={"id": "wh_new"})
    aioclient_mock.delete(f"{BASE_URL}/api/webhooks/wh_old", json={"ok": True})
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={
        CONF_URL: BASE_URL, CONF_API_KEY: "fc_key", CONF_WEBHOOK_ID: "hook1",
        CONF_KINWALL_WEBHOOK_ID: "wh_old", CONF_KINWALL_WEBHOOK_SECRET: "s", CONF_KINWALL_WEBHOOK_URL: "http://192.168.1.10:8123/api/webhook/hook1",
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.data[CONF_KINWALL_WEBHOOK_ID] == "wh_new"
    posts = [d for m, u, d, *_ in aioclient_mock.mock_calls if m == "POST" and str(u).endswith("/api/webhooks")]
    assert {"reward.given", "reward.approved", "reward.redeemed"} <= set(posts[-1]["events"])
    assert posts[-1]["events"] == ALL_WEBHOOK_EVENTS


async def test_reload_keeps_the_kinwall_webhook_and_removal_deletes_it(hass, aioclient_mock):
    """A reload (options, a feature switch) must not drop Kinwall's pushes; removing the entry does."""
    _mock_full_refresh(aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", json={"id": "wh_server_1"})
    aioclient_mock.delete(f"{BASE_URL}/api/webhooks/wh_server_1", json={"ok": True})
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "fc_key"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    calls = [(m, str(u)) for m, u, *_ in aioclient_mock.mock_calls]
    assert ("DELETE", f"{BASE_URL}/api/webhooks/wh_server_1") not in calls
    assert entry.data[CONF_KINWALL_WEBHOOK_ID] == "wh_server_1"

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert any(m == "DELETE" and str(u).endswith("/api/webhooks/wh_server_1") for m, u, *_ in aioclient_mock.mock_calls)


async def test_unreachable_kinwall_while_registering_the_webhook_retries_setup(hass, aioclient_mock):
    from homeassistant.config_entries import ConfigEntryState

    _mock_full_refresh(aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", exc=TimeoutError())
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "fc_key"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_rejected_key_while_registering_the_webhook_asks_to_reauthenticate(hass, aioclient_mock):
    from homeassistant.config_entries import ConfigEntryState

    _mock_full_refresh(aioclient_mock)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", status=401)
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "fc_key"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress_by_handler(DOMAIN))


async def test_a_refused_webhook_is_explained_once_not_on_every_reload(hass, aioclient_mock, caplog):
    _mock_full_refresh(aioclient_mock)
    refused = "Webhook URL must be a public https/http address (self-hosted: set ALLOW_PRIVATE_WEBHOOK_URLS=1 to reach a LAN receiver such as Home Assistant)"
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", status=400, json={"error": refused})
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "fc_key"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for _ in range(2):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    warnings = [r for r in caplog.records if r.levelname == "WARNING" and "webhook" in r.getMessage().lower()]
    assert len(warnings) == 1, [r.getMessage() for r in warnings]
    assert "ALLOW_PRIVATE_WEBHOOK_URLS=1" in warnings[0].getMessage()
    assert "checks Kinwall every 60 seconds" in warnings[0].getMessage()
