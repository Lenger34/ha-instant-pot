"""A button press that Instant's cloud doesn't carry out must say so.

Home Assistant shows a HomeAssistantError raised by a button as an error where the
button was pressed; a press that returns quietly looks like it worked.
"""

from types import SimpleNamespace

import pytest

from homeassistant.exceptions import HomeAssistantError

from custom_components.instant_connect.button import (
    FrescoCancelButton,
    FrescoStartButton,
)
from custom_components.instant_connect.fresco_api import FrescoClient

DEVICE_ID = "pot-1"
PRESSURE_COOK = "kitchenos:InstantBrands:PressureCook"
DEVICE = {
    "device_id": DEVICE_ID,
    "schema": {
        "appliance_modules": [
            {
                "capabilities": [
                    {
                        "id": PRESSURE_COOK,
                        "settings": [
                            {
                                "id": "kitchenos:InstantBrands:CookTimeSetting",
                                "default_value": {
                                    "type": "numeric",
                                    "value": {"amount": 600, "reference_unit_id": "cckg:Second"},
                                },
                            }
                        ],
                    }
                ]
            }
        ],
        "ingredient_presets": [],
    },
}
EXECUTE = f"{FrescoClient.API_BASE}/cooking/execute-capability"
PRESET = f"{FrescoClient.API_BASE}/cooking/execute"


@pytest.fixture
def hub(hass, aioclient_mock):
    client = FrescoClient("cook@example.com", "secret", aioclient_mock.create_session(hass.loop))
    # Signed in over an hour ago: the id token has ended, the refresh token still works.
    client.id_token, client.refresh_token, client.token_expires_at = "stale", "refresh", 0
    aioclient_mock.post(
        FrescoClient.COGNITO_URL,
        json={"AuthenticationResult": {"IdToken": "fresh", "ExpiresIn": 3600}},
    )
    return SimpleNamespace(
        client=client,
        staged_mode={DEVICE_ID: PRESSURE_COOK},
        staged_preset={},
        staged_settings={},
        staged_composites={},
    )


def last_call(aioclient_mock, url):
    calls = [c for c in aioclient_mock.mock_calls if str(c[1]) == url]
    assert calls, f"nothing was sent to {url}"
    return calls[-1]


async def test_start_signs_in_again_and_says_when_instant_refuses(hub, aioclient_mock):
    aioclient_mock.post(EXECUTE, status=400, text="appliance is offline")

    with pytest.raises(HomeAssistantError, match="appliance is offline"):
        await FrescoStartButton(hub, DEVICE).async_press()

    _method, _url, body, headers = last_call(aioclient_mock, EXECUTE)
    assert headers["Authorization"] == "Bearer fresh"
    assert body["capability"]["reference_capability_id"] == PRESSURE_COOK


async def test_start_that_instant_accepts_sends_the_staged_settings(hub, aioclient_mock):
    aioclient_mock.post(EXECUTE, status=202, json={})
    hub.staged_settings[DEVICE_ID] = {"kitchenos:InstantBrands:CookTimeSetting_numeric": 60}

    await FrescoStartButton(hub, DEVICE).async_press()

    _method, _url, body, _headers = last_call(aioclient_mock, EXECUTE)
    (cook_time,) = body["capability"]["settings"]
    assert cook_time["value"] == {"type": "numeric", "value": 60.0, "reference_unit_id": "cckg:Second"}


async def test_start_with_no_program_chosen_says_so(hub, aioclient_mock):
    hub.staged_mode = {}

    with pytest.raises(HomeAssistantError, match="Cooking Mode"):
        await FrescoStartButton(hub, DEVICE).async_press()

    assert not [c for c in aioclient_mock.mock_calls if str(c[1]) == EXECUTE]


async def test_preset_start_says_when_instant_refuses(hub, aioclient_mock):
    aioclient_mock.post(PRESET, status=500, text="preset unavailable")
    hub.staged_preset[DEVICE_ID] = "kitchenos:InstantBrands:IngredientPreset:WhiteRice"

    with pytest.raises(HomeAssistantError, match="preset unavailable"):
        await FrescoStartButton(hub, DEVICE).async_press()


async def test_cancel_says_when_instant_refuses(hub, aioclient_mock):
    aioclient_mock.post(EXECUTE, status=409, text="nothing to cancel")

    with pytest.raises(HomeAssistantError, match="nothing to cancel"):
        await FrescoCancelButton(hub, DEVICE).async_press()
