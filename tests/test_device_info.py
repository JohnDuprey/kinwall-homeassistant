"""Member devices hang off the Family device on old and new Home Assistant cores alike."""
from dataclasses import KW_ONLY, dataclass

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kinwall import entity
from custom_components.kinwall.const import DOMAIN


@dataclass(slots=True)
class DataclassDeviceInfo:
    """Home Assistant 2026.12's DeviceInfo: a dataclass; setting a key afterwards is deprecated."""

    _: KW_ONLY
    identifiers: set | None = None
    name: str | None = None
    manufacturer: str | None = None
    via_device_id: str | None = None

    def __setitem__(self, key, value):
        raise AssertionError(f"DeviceInfo['{key}'] set after creation (deprecated, removed in HA 2027.12)")


def test_member_device_on_a_core_with_dataclass_device_info(monkeypatch):
    monkeypatch.setattr(entity, "DeviceInfo", DataclassDeviceInfo)
    info = entity.member_device_info(MockConfigEntry(domain=DOMAIN, entry_id="e1"), "m1", "Avery", "family-device-id")
    assert info.via_device_id == "family-device-id"
    assert info.identifiers == {(DOMAIN, "e1_m1")}


def test_member_device_on_an_older_core():
    info = entity.member_device_info(MockConfigEntry(domain=DOMAIN, entry_id="e1"), "m1", "Avery", "family-device-id")
    if "via_device_id" in entity.DeviceInfo.__annotations__:
        assert info["via_device_id"] == "family-device-id"
    else:
        assert info["via_device"] == (DOMAIN, "e1_family")
