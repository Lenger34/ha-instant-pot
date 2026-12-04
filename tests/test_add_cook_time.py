"""Minutes added to a cook that's already running.

Instant's cloud takes kitchenos:Command:Update on /cooking/execute with only the settings
that change, the way seanlaidlaw's and cchip201's forks send it; the pot's manual says
settings can be changed at any time while it cooks. The cook time comes from the pot's
live feed, so the new time is what it's running now plus the minutes asked for.
"""

from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.instant_connect.const import DOMAIN
from custom_components.instant_connect.fresco_api import FrescoClient
from custom_components.instant_connect.hub import FrescoHub

POT = "pot-1"
PRESSURE_COOK = "kitchenos:InstantBrands:PressureCook"
TIME = "kitchenos:InstantBrands:TimeSetting"
UPDATE = f"{FrescoClient.API_BASE}/cooking/execute"


def running(seconds=600, unit="cckg:Second", device_id=POT):
    return {
        "device_id": device_id,
        "state": "kitchenos:DeviceState:Running",
        "capability": {
            "reference_capability_id": PRESSURE_COOK,
            "state": {"name": "Cooking", "text": "Pressure Cook"},
            "settings": [
                {
                    "reference_setting_id": "kitchenos:InstantBrands:VentingTimeSetting",
                    "value": {"type": "numeric", "value": 300, "reference_unit_id": "cckg:Second"},
                },
                {
                    "reference_setting_id": TIME,
                    "value": {"type": "numeric", "value": seconds, "reference_unit_id": unit},
                },
            ],
        },
    }


@pytest.fixture
async def pot(hass, aioclient_mock):
    """The integration set up for one pot, signed in an hour ago."""

    async def signed_in(self):
        self.client = FrescoClient("cook@example.com", "secret", aioclient_mock.create_session(hass.loop))
        self.client.id_token, self.client.refresh_token, self.client.token_expires_at = "stale", "refresh", 0
        self.devices = [{"device_id": POT, "appliance": {"name": "Instant Pot"}, "schema": {}}]

    aioclient_mock.post(
        FrescoClient.COGNITO_URL,
        json={"AuthenticationResult": {"IdToken": "fresh", "ExpiresIn": 3600}},
    )
    entry = MockConfigEntry(domain=DOMAIN, data={"email": "cook@example.com", "password": "secret"})
    entry.add_to_hass(hass)
    with (
        patch.object(FrescoHub, "authenticate", signed_in),
        patch.object(FrescoHub, "start_listening", AsyncMock()),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return hass.data[DOMAIN][entry.entry_id]


def updates(aioclient_mock):
    return [c for c in aioclient_mock.mock_calls if str(c[1]) == UPDATE]


async def add(hass, minutes, **data):
    await hass.services.async_call(DOMAIN, "add_cook_time", {"minutes": minutes, **data}, blocking=True)


async def test_adds_minutes_to_the_running_cook(hass, pot, aioclient_mock):
    aioclient_mock.post(UPDATE, status=202, text="")
    await pot._on_ws_message(running(600))

    await add(hass, 5)

    (_method, _url, body, headers), = updates(aioclient_mock)
    assert headers["Authorization"] == "Bearer fresh"
    assert body == {
        "appliance_module_idx": 0,
        "device_id": POT,
        "command": "kitchenos:Command:Update",
        "composite_capabilities": [],
        "capability": {
            "reference_capability_id": PRESSURE_COOK,
            "settings": [
                {
                    "reference_setting_id": TIME,
                    "value": {"type": "numeric", "value": 900, "reference_unit_id": "cckg:Second", "reference_value_id": None},
                }
            ],
        },
    }


async def test_two_taps_before_the_feed_catches_up_add_both(hass, pot, aioclient_mock):
    aioclient_mock.post(UPDATE, status=202, text="")
    await pot._on_ws_message(running(600))

    await add(hass, 1)
    await add(hass, 1)

    assert [c[2]["capability"]["settings"][0]["value"]["value"] for c in updates(aioclient_mock)] == [660, 720]


async def test_names_the_pot_by_its_home_assistant_device(hass, pot, aioclient_mock):
    aioclient_mock.post(UPDATE, status=202, text="")
    await pot._on_ws_message(running(600))
    (device,) = dr.async_get(hass).async_get_devices(identifiers={(DOMAIN, POT)})

    await add(hass, 2, device_id=device.id)

    assert updates(aioclient_mock)[0][2]["device_id"] == POT


async def test_says_so_when_nothing_is_cooking(hass, pot, aioclient_mock):
    await pot._on_ws_message({"device_id": POT, "state": "kitchenos:DeviceState:Ready"})

    with pytest.raises(HomeAssistantError, match="Nothing is cooking"):
        await add(hass, 5)

    assert updates(aioclient_mock) == []


async def test_says_so_before_the_pot_has_reported(hass, pot, aioclient_mock):
    with pytest.raises(HomeAssistantError, match="Nothing is cooking"):
        await add(hass, 5)

    assert updates(aioclient_mock) == []


async def test_refuses_a_cook_time_in_a_unit_it_cannot_add_minutes_to(hass, pot, aioclient_mock):
    await pot._on_ws_message(running(10, unit="cckg:Minute"))

    with pytest.raises(HomeAssistantError, match="cckg:Minute"):
        await add(hass, 5)

    assert updates(aioclient_mock) == []


async def test_says_when_instant_refuses(hass, pot, aioclient_mock):
    aioclient_mock.post(UPDATE, status=400, text="program can't be updated")
    await pot._on_ws_message(running(600))

    with pytest.raises(HomeAssistantError, match="program can't be updated"):
        await add(hass, 5)


async def test_minutes_stay_within_two_hours(hass, pot):
    with pytest.raises(Exception):
        await add(hass, 0)
    with pytest.raises(Exception):
        await add(hass, 121)
