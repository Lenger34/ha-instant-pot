from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.entity import DeviceInfo
from .const import DOMAIN

async def async_setup_entry(hass, entry, async_add_entities):
    hub = hass.data[DOMAIN][entry.entry_id]
    entities = []
    
    for device in hub.devices:
        schema = device.get("schema", {})
        modules = schema.get("appliance_modules", [])
        caps = modules[0].get("capabilities", []) if modules else []
        
        unique_bools = {}
        unique_composites = {}
        
        for cap in caps:
            for comp in cap.get("composite_capability_ids", []):
                unique_composites[comp] = True
            for setting in cap.get("settings", []):
                def_type = setting.get("default_value", {}).get("type")
                if def_type == "boolean":
                    unique_bools[f"{setting['id']}_{def_type}"] = setting
                    
        for key, setting in unique_bools.items():
            entities.append(FrescoSettingSwitch(hub, device, setting, key))
            
        for comp_id in unique_composites.keys():
            entities.append(FrescoCompositeSwitch(hub, device, comp_id))

    async_add_entities(entities)

class FrescoSettingSwitch(SwitchEntity):
    _attr_has_entity_name = True

    def __init__(self, hub, device, setting, lookup_key):
        self.hub = hub
        self.device_id = device["device_id"]
        self.lookup_key = lookup_key
        self._attr_name = setting["id"].split(":")[-1].replace("Setting", "")
        self._attr_unique_id = f"{self.device_id}_{lookup_key}"
        
        def_val = setting.get("default_value", {}).get("value", {}).get("value", False)
        self._attr_is_on = def_val
        
        if self.device_id not in self.hub.staged_settings:
            self.hub.staged_settings[self.device_id] = {}
        self.hub.staged_settings[self.device_id][self.lookup_key] = def_val

    @property
    def device_info(self):
        return DeviceInfo(identifiers={(DOMAIN, self.device_id)})

    async def async_turn_on(self, **kwargs):
        self._attr_is_on = True
        self.hub.staged_settings[self.device_id][self.lookup_key] = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        self._attr_is_on = False
        self.hub.staged_settings[self.device_id][self.lookup_key] = False
        self.async_write_ha_state()

class FrescoCompositeSwitch(SwitchEntity):
    _attr_has_entity_name = True

    def __init__(self, hub, device, comp_id):
        self.hub = hub
        self.device_id = device["device_id"]
        self.comp_id = comp_id
        
        raw_name = comp_id.split(":")[-1]
        self._attr_name = f"Auto {raw_name.replace('Composited', '')}"
        self._attr_unique_id = f"{self.device_id}_{comp_id}"
        
        self._attr_is_on = False
        
        if self.device_id not in self.hub.staged_composites:
            self.hub.staged_composites[self.device_id] = {}
        self.hub.staged_composites[self.device_id][self.comp_id] = False

    @property
    def device_info(self):
        return DeviceInfo(identifiers={(DOMAIN, self.device_id)})

    async def async_turn_on(self, **kwargs):
        self._attr_is_on = True
        self.hub.staged_composites[self.device_id][self.comp_id] = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        self._attr_is_on = False
        self.hub.staged_composites[self.device_id][self.comp_id] = False
        self.async_write_ha_state()
