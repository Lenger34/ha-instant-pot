from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.core import callback
from .const import DOMAIN
import logging

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, entry, async_add_entities):
    hub = hass.data[DOMAIN][entry.entry_id]
    
    entities = []
    for device in hub.devices:
        entities.append(FrescoStatusSensor(hub, device))
        entities.append(FrescoWarningSensor(hub, device))
        entities.append(FrescoTimerSensor(hub, device))
        
    async_add_entities(entities)

class FrescoStatusSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Status"
    _attr_icon = "mdi:pot-steam"

    def __init__(self, hub, device):
        self.hub = hub
        self.device = device  # <-- THE FIX IS HERE
        self.device_id = device["device_id"]
        self._attr_unique_id = f"{self.device_id}_status"
        self._attr_native_value = "Offline"
        self._attr_extra_state_attributes = {}

    @property
    def device_info(self):
        return DeviceInfo(
            identifiers={(DOMAIN, self.device_id)},
            name=self.device.get("appliance", {}).get("name", "Instant Pot"),
            manufacturer="Instant Brands",
            model="Pro Max WiFi"
        )

    async def async_added_to_hass(self):
        self.remove_callback = self.hub.register_callback(self._handle_update)
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self):
        self.remove_callback()

    @callback
    def _handle_update(self, data):
        if data.get("device_id") == self.device_id:
            raw_state = data.get("state", "")
            if raw_state:
                self._attr_native_value = raw_state.split(":")[-1] if ":" in raw_state else raw_state
                
            # Secretly dump the raw payload into attributes so we can debug it if the timer fails!
            self._attr_extra_state_attributes["last_raw_payload"] = str(data)
            self.async_write_ha_state()

class FrescoWarningSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_name = "Warning"
    _attr_icon = "mdi:alert-circle"

    def __init__(self, hub, device):
        self.hub = hub
        self.device = device
        self.device_id = device["device_id"]
        self._attr_unique_id = f"{self.device_id}_warning"
        self._attr_native_value = "Clear"
        self._attr_extra_state_attributes = {}

    @property
    def device_info(self):
        return DeviceInfo(identifiers={(DOMAIN, self.device_id)})

    async def async_added_to_hass(self):
        self.remove_callback = self.hub.register_callback(self._handle_update)
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self):
        self.remove_callback()

    @callback
    def _handle_update(self, data):
        if data.get("device_id") == self.device_id:
            contexts = data.get("context", [])
            if contexts:
                warning_msg = contexts[0].get("message", "Unknown Warning")
                warning_code = contexts[0].get("code", "")
                self._attr_native_value = warning_msg
                
                schema = self.device.get("schema", {})
                modules = schema.get("appliance_modules", [])
                self._attr_extra_state_attributes["video_url"] = None
                
                if modules:
                    for cap in modules[0].get("capabilities", []):
                        for tip in cap.get("tips", []):
                            if warning_code in tip.get("context_codes", []):
                                self._attr_extra_state_attributes["video_url"] = tip.get("url")
                                break
            else:
                self._attr_native_value = "Clear"
                self._attr_extra_state_attributes.pop("video_url", None)
            self.async_write_ha_state()

class FrescoTimerSensor(SensorEntity):
    """Parses the WebSocket for remaining cook time."""
    _attr_has_entity_name = True
    _attr_name = "Time Remaining"
    _attr_icon = "mdi:timer-outline"

    def __init__(self, hub, device):
        self.hub = hub
        self.device = device  # <-- ALSO FIXED HERE
        self.device_id = device["device_id"]
        self._attr_unique_id = f"{self.device_id}_timer"
        self._attr_native_value = "00:00"

    @property
    def device_info(self):
        return DeviceInfo(identifiers={(DOMAIN, self.device_id)})

    async def async_added_to_hass(self):
        self.remove_callback = self.hub.register_callback(self._handle_update)
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self):
        self.remove_callback()

    @callback
    def _handle_update(self, data):
        if data.get("device_id") == self.device_id:
            # Attempt to extract time from various possible KitchenOS schema paths
            seconds = None
            
            if "progress" in data:
                prog = data["progress"]
                if isinstance(prog, dict):
                    seconds = prog.get("time_remaining") or prog.get("remaining") or prog.get("elapsed")
                elif isinstance(prog, (int, float)):
                    seconds = prog
            elif "time_remaining" in data:
                seconds = data["time_remaining"]
                
            if seconds is not None:
                # Format integer seconds into MM:SS
                try:
                    sec_int = int(seconds)
                    mins, secs = divmod(sec_int, 60)
                    self._attr_native_value = f"{mins:02d}:{secs:02d}"
                except ValueError:
                    self._attr_native_value = str(seconds)
            
            # If the pot goes back to Ready/Offline, reset the timer
            state = data.get("state", "")
            if "Ready" in state or "Offline" in state:
                self._attr_native_value = "00:00"

            self.async_write_ha_state()
