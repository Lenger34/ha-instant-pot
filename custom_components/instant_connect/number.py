from homeassistant.components.number import NumberEntity
from homeassistant.helpers.entity import DeviceInfo
from .const import DOMAIN

async def async_setup_entry(hass, entry, async_add_entities):
    hub = hass.data[DOMAIN][entry.entry_id]
    entities = []

    for device in hub.devices:
        schema = device.get("schema", {})
        modules = schema.get("appliance_modules", [])
        caps = modules[0].get("capabilities", []) if modules else []

        unique_settings = {}
        for cap in caps:
            for setting in cap.get("settings", []):
                def_type = setting.get("default_value", {}).get("type")
                if def_type == "numeric":
                    unique_settings[f"{setting.get('id')}_{def_type}"] = setting

        for key, setting in unique_settings.items():
            num_data_list = setting.get("allowed_values", {}).get("numeric", [])
            if not num_data_list:
                continue
            entities.append(FrescoDynamicNumber(hub, device, setting, key))

    async_add_entities(entities)

class FrescoDynamicNumber(NumberEntity):
    _attr_has_entity_name = True

    def __init__(self, hub, device, setting, lookup_key):
        self.hub = hub
        self.device_id = device.get("device_id")
        self.lookup_key = lookup_key
        self._attr_unique_id = f"{self.device_id}_{lookup_key}"

        raw_name = setting.get("id", "Setting").split(":")[-1]
        if "VentingTime" in raw_name:
            self._attr_name = "Venting Delay"
        elif "Time" in raw_name:
            self._attr_name = "Cook Time"
        elif "Temperature" in raw_name:
            self._attr_name = "Target Temperature"
        else:
            self._attr_name = raw_name.replace("Setting", "")

        # "Duration" settings (e.g. DelayStartDuration) are time too — without
        # this they fell through to the temperature branch and showed raw
        # seconds labelled °C.
        self.is_time = "Time" in raw_name or "Duration" in raw_name
        self.divisor = 60.0 if self.is_time else 1.0
        self._attr_native_unit_of_measurement = "min" if self.is_time else "°C"

        num_data = setting.get("allowed_values", {}).get("numeric", [{}])[0]
        if "metric" in num_data:
            num_data = num_data["metric"]

        self._attr_native_min_value = float(num_data.get("min", 0)) / self.divisor
        self._attr_native_max_value = float(num_data.get("max", 100)) / self.divisor
        self._attr_native_step = float(num_data.get("step", 1)) / self.divisor

        # --- OVERRIDE: Force Cook Time to have a 1-minute minimum ---
        if self._attr_name == "Cook Time":
            self._attr_native_min_value = 1.0

            # Optional: Ensure the step isn't also locked to 10 minutes
            if self._attr_native_step > 1.0:
                self._attr_native_step = 1.0
        # ------------------------------------------------------------

        def_val = setting.get("default_value", {}).get("value", {})
        val = def_val.get("amount", self._attr_native_min_value * self.divisor)
        if "metric" in def_val:
            val = def_val["metric"].get("amount", val)

        self._attr_native_value = float(val) / self.divisor

        if self.device_id not in self.hub.staged_settings:
            self.hub.staged_settings[self.device_id] = {}
        self.hub.staged_settings[self.device_id][self.lookup_key] = float(val)

    @property
    def device_info(self):
        return DeviceInfo(identifiers={(DOMAIN, self.device_id)})

    async def async_set_native_value(self, value: float):
        self._attr_native_value = value
        self.hub.staged_settings[self.device_id][self.lookup_key] = value * self.divisor
        self.async_write_ha_state()
