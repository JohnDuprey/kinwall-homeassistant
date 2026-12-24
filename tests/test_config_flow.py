"""Config flow tests: happy path + invalid auth."""
from aiohttp import ClientError
from homeassistant import config_entries
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.data_entry_flow import FlowResultType

from custom_components.kinwall.const import DOMAIN

BASE_URL = "http://kinwall.local:8080"


async def test_user_flow_success(hass, aioclient_mock):
    aioclient_mock.get(
        f"{BASE_URL}/api/settings",
        json={"familyName": "The Parkers", "timezone": "UTC", "weekStart": 0, "theme": "light"},
    )

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] == FlowResultType.FORM

    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: BASE_URL, CONF_API_KEY: "fc_goodkey"}
    )
    assert result2["type"] == FlowResultType.CREATE_ENTRY
    assert result2["title"] == "The Parkers"
    assert result2["data"] == {CONF_URL: BASE_URL, CONF_API_KEY: "fc_goodkey"}


async def test_user_flow_invalid_auth(hass, aioclient_mock):
    aioclient_mock.get(f"{BASE_URL}/api/settings", status=401)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: BASE_URL, CONF_API_KEY: "fc_badkey"}
    )
    assert result2["type"] == FlowResultType.FORM
    assert result2["errors"] == {"base": "invalid_auth"}


async def test_user_flow_cannot_connect(hass, aioclient_mock):
    aioclient_mock.get(f"{BASE_URL}/api/settings", exc=ClientError("boom"))

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: BASE_URL, CONF_API_KEY: "fc_key"}
    )
    assert result2["type"] == FlowResultType.FORM
    assert result2["errors"] == {"base": "cannot_connect"}



def _mock_full_refresh(aioclient_mock, rev_status: int = 200):
    aioclient_mock.get(f"{BASE_URL}/api/rev", json={"rev": 1}, status=rev_status)
    aioclient_mock.get(f"{BASE_URL}/api/settings", json={})
    aioclient_mock.get(f"{BASE_URL}/api/members", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/calendars", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/events", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/chores", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/chores/day", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/lists", json=[])
    aioclient_mock.get(f"{BASE_URL}/api/displays/night-screen", status=404)
    aioclient_mock.post(f"{BASE_URL}/api/webhooks", json={"id": "wh1"})


def _setups(aioclient_mock) -> int:
    """Each setup's first refresh reads the members once."""
    return sum(1 for m, u, *_ in aioclient_mock.mock_calls if m == "GET" and u.path == "/api/members")


async def _reauth(hass, entry):
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: "fc_newkey"})
    await hass.async_block_till_done()
    return result


async def test_reauth_of_a_loaded_entry_reloads_it_once(hass, aioclient_mock):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    _mock_full_refresh(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "fc_oldkey"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _setups(aioclient_mock) == 1

    result = await _reauth(hass, entry)
    assert result["type"] == FlowResultType.ABORT and result["reason"] == "reauth_successful"
    assert entry.data[CONF_API_KEY] == "fc_newkey"
    assert _setups(aioclient_mock) == 2  # the update listener's reload, and no second one


async def test_reauth_of_an_entry_that_failed_setup_loads_it(hass, aioclient_mock):
    from homeassistant.config_entries import ConfigEntryState
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    _mock_full_refresh(aioclient_mock, rev_status=401)
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_URL: BASE_URL, CONF_API_KEY: "fc_oldkey"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR

    aioclient_mock.clear_requests()
    _mock_full_refresh(aioclient_mock)
    await _reauth(hass, entry)
    assert entry.state is ConfigEntryState.LOADED


async def test_user_flow_unknown_error(hass, aioclient_mock):
    aioclient_mock.get(f"{BASE_URL}/api/settings", exc=Exception("boom"))

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: BASE_URL, CONF_API_KEY: "fc_key"}
    )
    assert result2["errors"] == {"base": "unknown"}


async def test_user_flow_adds_missing_scheme(hass, aioclient_mock):
    aioclient_mock.get(f"{BASE_URL}/api/settings", json={"familyName": "The Parkers"})

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "kinwall.local:8080/", CONF_API_KEY: "fc_goodkey"}
    )
    assert result2["type"] == FlowResultType.CREATE_ENTRY
    assert result2["data"][CONF_URL] == BASE_URL


async def test_user_flow_invalid_url(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "http://", CONF_API_KEY: "fc_key"}
    )
    assert result2["errors"] == {"base": "invalid_url"}


def test_missing_scheme_uses_http_only_for_hosts_on_your_network():
    from custom_components.kinwall.config_flow import normalize_url

    for raw, url in (
        ("kinwall.lan:8080", "http://kinwall.lan:8080"), ("nas:8080/", "http://nas:8080"),
        ("kinwall.home", "http://kinwall.home"), ("kinwall.internal:8080", "http://kinwall.internal:8080"),
        ("192.168.1.5:8080", "http://192.168.1.5:8080"), ("100.64.0.7", "http://100.64.0.7"),
        ("[fd00::1]:8080", "http://[fd00::1]:8080"), ("localhost:8080", "http://localhost:8080"),
        ("kinwall.local:8080", "http://kinwall.local:8080"),
        # Public hosts are never downgraded to http.
        ("family.kinwall.app", "https://family.kinwall.app"), ("8.8.8.8:8080", "https://8.8.8.8:8080"),
        ("http://example.com", "http://example.com"), ("HTTPS://kinwall.lan", "HTTPS://kinwall.lan"),
    ):
        assert normalize_url(raw) == url, raw


def test_config_flow_and_setup_agree_on_what_is_private():
    from custom_components.kinwall import _is_private_host
    from custom_components.kinwall.config_flow import normalize_url

    for raw in ("kinwall.lan:8080", "nas:8080", "10.1.2.3", "example.com", "8.8.8.8", "kinwall.local", "[fd00::1]:80"):
        assert normalize_url(raw).startswith("http://") == _is_private_host(normalize_url(raw)), raw


def test_setup_text_names_kinwalls_real_menu_for_api_keys():
    import json
    from pathlib import Path

    root = Path(__file__).parent.parent / "custom_components" / "kinwall"
    for path in (root / "strings.json", *sorted((root / "translations").glob("*.json"))):
        text = json.dumps(json.loads(path.read_text()), ensure_ascii=False)
        assert "Settings → API keys" not in text, path.name
        assert "Settings → Access → Advanced: connected apps, API keys and webhooks → API Keys" in text, path.name


def test_a_number_written_as_one_label_is_an_address_not_a_lan_name():
    """aiohttp, like browsers, reads 134744072 and 0x8080808 as 8.8.8.8: public, so never http."""
    from custom_components.kinwall import _is_private_host
    from custom_components.kinwall.config_flow import normalize_url

    for raw in ("0x8080808", "134744072:8080", "0X08080808", "0x8.0x8.0x8.0x8"):
        assert normalize_url(raw).startswith("https://"), raw
        assert not _is_private_host(normalize_url(raw)), raw
    assert normalize_url("3232235777:8080") == "http://3232235777:8080"  # 192.168.1.1
