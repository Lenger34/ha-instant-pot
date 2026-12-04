from datetime import timedelta
import time

from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.event import async_track_time_interval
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
    """Remaining cook time.

    The device_state_event payload nests progress at
    capability.state.progress with `started_at` (epoch), `duration`,
    `offset` and a point-in-time `time_remaining` (all seconds). Events
    are only pushed on connect and on state transitions — nothing ticks
    between them — so this sensor stores the timing anchors from the
    last event and recomputes locally every 30 s:

        remaining = (started_at + duration) - now
    """
    _attr_has_entity_name = True
    _attr_name = "Time Remaining"
    _attr_icon = "mdi:timer-outline"

    def __init__(self, hub, device):
        self.hub = hub
        self.device = device
        self.device_id = device["device_id"]
        self._attr_unique_id = f"{self.device_id}_timer"
        self._attr_native_value = "00:00"
        self._started_at = None
        self._duration = None
        self._offset = 0
        self._remove_tick = None

    @property
    def device_info(self):
        return DeviceInfo(identifiers={(DOMAIN, self.device_id)})

    async def async_added_to_hass(self):
        self.remove_callback = self.hub.register_callback(self._handle_update)
        # Local tick so the countdown moves between (sparse) cloud events.
        self._remove_tick = async_track_time_interval(
            self.hass, self._tick, timedelta(seconds=30)
        )
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self):
        self.remove_callback()
        if self._remove_tick:
            self._remove_tick()

    @staticmethod
    def _find_progress(data):
        """Locate the progress dict across known payload shapes."""
        # Shape observed live 2026-08-29: capability.state.progress
        prog = (
            data.get("capability", {}).get("state", {}).get("progress")
            if isinstance(data.get("capability"), dict)
            else None
        )
        if isinstance(prog, dict):
            return prog
        # Older/other shapes the original code handled
        prog = data.get("progress")
        if isinstance(prog, dict):
            return prog
        if isinstance(prog, (int, float)):
            return {"time_remaining": prog}
        if "time_remaining" in data:
            return {"time_remaining": data["time_remaining"]}
        return None

    @staticmethod
    def _format(seconds):
        seconds = max(0, int(seconds))
        hours, rem = divmod(seconds, 3600)
        mins, secs = divmod(rem, 60)
        if hours:
            return f"{hours:d}:{mins:02d}:{secs:02d}"
        return f"{mins:02d}:{secs:02d}"

    def _compute_remaining(self):
        """Remaining seconds from stored anchors, or None."""
        if self._started_at and self._duration:
            end = self._started_at + self._offset + self._duration
            return end - time.time()
        return None

    @callback
    def _tick(self, _now=None):
        remaining = self._compute_remaining()
        if remaining is None:
            return
        if remaining <= 0:
            # Program elapsed; clear anchors so we stop rewriting state.
            self._started_at = None
            self._duration = None
            self._attr_native_value = "00:00"
        else:
            self._attr_native_value = self._format(remaining)
        self.async_write_ha_state()

    @callback
    def _handle_update(self, data):
        if data.get("device_id") != self.device_id:
            return

        prog = self._find_progress(data)
        if prog:
            self._started_at = prog.get("started_at")
            self._duration = prog.get("duration")
            self._offset = prog.get("offset") or 0
            remaining = self._compute_remaining()
            if remaining is None:
                # No anchors — fall back to the point-in-time value.
                remaining = prog.get("time_remaining") or prog.get("remaining")
            if remaining is not None:
                self._attr_native_value = self._format(remaining)

        # If the pot goes back to Ready/Offline, reset the timer
        state = data.get("state", "")
        if "Ready" in state or "Offline" in state:
            self._started_at = None
            self._duration = None
            self._attr_native_value = "00:00"

        self.async_write_ha_state()
