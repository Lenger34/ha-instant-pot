"""What the pot is running now, and when it ends, from its live feed.

The selects are what the next Start sends, not what the pot is doing. Active Program
and Cook End Time read the feed's capability block instead, in the shape csreades
captured live on a Pro Max (2026-08-29), so automations can act on the real program
and on the moment it finishes.
"""

from datetime import datetime, timezone

from custom_components.instant_connect.sensor import (
    FrescoActiveProgramSensor,
    FrescoEndTimeSensor,
)

DEVICE = {"device_id": "pot-1"}
STARTED = 1796400000
RUNNING = {
    "device_id": "pot-1",
    "state": "kitchenos:DeviceState:Running",
    "capability": {
        "reference_capability_id": "kitchenos:InstantBrands:PressureCook",
        "state": {
            "name": "Cooking",
            "text": "Pressure Cook",
            "progress": {"type": "timed", "started_at": STARTED, "duration": 600, "offset": 0},
        },
        "settings": [
            {
                "reference_setting_id": "kitchenos:InstantBrands:CookTimeSetting",
                "value": {"type": "numeric", "value": 600, "reference_unit_id": "cckg:Second"},
            },
            {
                "reference_setting_id": "kitchenos:InstantBrands:VentingSetting",
                "value": {"type": "nominal", "reference_value_id": "kitchenos:InstantBrands:VentingNatural"},
            },
            {
                "reference_setting_id": "kitchenos:InstantBrands:KeepWarmSetting",
                "value": {"type": "boolean", "value": True},
            },
        ],
    },
}
READY = {"device_id": "pot-1", "state": "kitchenos:DeviceState:Ready"}


class Hub:
    def __init__(self):
        self.callbacks = []

    def register_callback(self, cb):
        self.callbacks.append(cb)
        return lambda: self.callbacks.remove(cb)


def sensor(cls):
    s = cls(Hub(), DEVICE)
    s.async_write_ha_state = lambda: None
    return s


def test_active_program_names_the_running_program_and_its_settings():
    s = sensor(FrescoActiveProgramSensor)

    s._handle_update(RUNNING)

    assert s.native_value == "Pressure Cook"
    attrs = s.extra_state_attributes
    assert attrs["capability_id"] == "kitchenos:InstantBrands:PressureCook"
    assert attrs["phase"] == "Cooking"
    assert attrs["CookTimeSetting"] == 600
    assert attrs["VentingSetting"] == "VentingNatural"
    assert attrs["KeepWarmSetting"] is True


def test_active_program_is_idle_once_the_pot_is_ready():
    s = sensor(FrescoActiveProgramSensor)
    s._handle_update(RUNNING)

    s._handle_update(READY)

    assert s.native_value == "Idle"
    assert s.extra_state_attributes == {}


def test_another_pots_news_changes_nothing():
    s = sensor(FrescoActiveProgramSensor)

    s._handle_update({**RUNNING, "device_id": "pot-2"})

    assert s.native_value == "Idle"


def test_cook_end_time_is_when_the_running_program_finishes():
    s = sensor(FrescoEndTimeSensor)

    s._handle_update(RUNNING)

    assert s.native_value == datetime.fromtimestamp(STARTED + 600, tz=timezone.utc)


def test_cook_end_time_clears_once_the_pot_is_ready():
    s = sensor(FrescoEndTimeSensor)
    s._handle_update(RUNNING)

    s._handle_update(READY)

    assert s.native_value is None
