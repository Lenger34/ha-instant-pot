import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from .const import DOMAIN, CONF_EMAIL, CONF_PASSWORD
from .hub import FrescoHub

# Added "switch"
PLATFORMS = ["sensor", "select", "number", "button", "switch"]

SERVICE_ADD_COOK_TIME = "add_cook_time"
ADD_COOK_TIME_SCHEMA = vol.Schema(
    {
        vol.Required("minutes"): vol.All(vol.Coerce(int), vol.Range(min=1, max=120)),
        vol.Optional("device_id"): cv.string,
    }
)


def _pot(hass: HomeAssistant, device_id=None):
    """The hub and pot a call means: the Home Assistant device named, or the only pot."""
    hubs = list(hass.data.get(DOMAIN, {}).values())
    if device_id:
        device = dr.async_get(hass).async_get(device_id)
        pot = next((i for d, i in (device.identifiers if device else ()) if d == DOMAIN), None)
        hub = next((h for h in hubs if any(p["device_id"] == pot for p in h.devices)), None)
        if hub is None:
            raise HomeAssistantError(f"No Instant Pot is device {device_id}")
        return hub, pot
    pots = [(h, p["device_id"]) for h in hubs for p in h.devices]
    if len(pots) != 1:
        raise HomeAssistantError(f"Name the pot with device_id: there are {len(pots)}")
    return pots[0]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})
    hub = FrescoHub(hass, entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD])
    await hub.authenticate()
    
    hass.data[DOMAIN][entry.entry_id] = hub
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await hub.start_listening()

    async def add_cook_time(call: ServiceCall):
        hub, pot = _pot(hass, call.data.get("device_id"))
        await hub.add_cook_time(pot, call.data["minutes"])

    if not hass.services.has_service(DOMAIN, SERVICE_ADD_COOK_TIME):
        hass.services.async_register(DOMAIN, SERVICE_ADD_COOK_TIME, add_cook_time, schema=ADD_COOK_TIME_SCHEMA)
    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hub = hass.data[DOMAIN][entry.entry_id]
    await hub.stop_listening() 
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
        if not hass.data[DOMAIN]:
            hass.services.async_remove(DOMAIN, SERVICE_ADD_COOK_TIME)
    return unload_ok
