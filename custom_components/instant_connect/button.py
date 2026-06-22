from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.entity import DeviceInfo
from .const import DOMAIN
import logging

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, entry, async_add_entities):
    hub = hass.data[DOMAIN][entry.entry_id]
    entities = []
    
    for device in hub.devices:
        entities.append(FrescoStartButton(hub, device))
        entities.append(FrescoCancelButton(hub, device))
        
        schema = device.get("schema", {})
        modules = schema.get("appliance_modules", [])
        if modules:
            caps = modules[0].get("capabilities", [])
            if any(c.get("id") == "kitchenos:InstantBrands:ReleasePressure" for c in caps):
                entities.append(FrescoForceVentButton(hub, device))
            
    async_add_entities(entities)

class FrescoStartButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_name = "Start Cooking"
    _attr_icon = "mdi:play-circle"

    def __init__(self, hub, device):
        self.hub = hub
        self.device = device
        self.device_id = device.get("device_id")
        self._attr_unique_id = f"{self.device_id}_start"

    @property
    def device_info(self):
        return DeviceInfo(identifiers={(DOMAIN, self.device_id)})

    async def async_press(self):
        preset_id = self.hub.staged_preset.get(self.device_id, "None")
        schema = self.device.get("schema", {})
        
        if preset_id != "None":
            _LOGGER.info("Starting Preset Cooking: %s", preset_id)
            presets = schema.get("ingredient_presets", [])
            preset_data = next((p for p in presets if p.get("id") == preset_id), None)
            
            configurations = []
            if preset_data and "configurations" in preset_data:
                for conf in preset_data["configurations"]:
                    if conf.get("values"):
                        first_val_id = conf["values"][0]["id"]
                        configurations.append({"configuration_id": conf["id"], "value_id": first_val_id})
            
            if not configurations:
                if preset_id in ["kitchenos:InstantBrands:IngredientPreset:ChickenThigh"]:
                    configurations.append({"configuration_id": "kitchenos:InstantBrands:Amount", "value_id": "kitchenos:InstantBrands:Amount:0to1kg"})
                elif preset_id in [
                    "kitchenos:InstantBrands:IngredientPreset:DriedBlackBeans", "kitchenos:InstantBrands:IngredientPreset:DriedPintoBeans", 
                    "kitchenos:InstantBrands:IngredientPreset:DriedChickpeas", "kitchenos:InstantBrands:IngredientPreset:DriedLentils", 
                    "kitchenos:InstantBrands:IngredientPreset:Spaghetti", "kitchenos:InstantBrands:IngredientPreset:Fettuccine", 
                    "kitchenos:InstantBrands:IngredientPreset:Rigatoni", "kitchenos:InstantBrands:IngredientPreset:LargeShells", 
                    "kitchenos:InstantBrands:IngredientPreset:Penne", "kitchenos:InstantBrands:IngredientPreset:Fusilli", 
                    "kitchenos:InstantBrands:IngredientPreset:Tortellini", "kitchenos:InstantBrands:IngredientPreset:Gnocchi"
                ]:
                    configurations.append({"configuration_id": "kitchenos:InstantBrands:Amount", "value_id": "kitchenos:InstantBrands:Amount:UpTo1Lb"})
                elif preset_id in [
                    "kitchenos:InstantBrands:IngredientPreset:BeefRibs", "kitchenos:InstantBrands:IngredientPreset:Brisket", 
                    "kitchenos:InstantBrands:IngredientPreset:LambShoulder", "kitchenos:InstantBrands:IngredientPreset:LambShank", 
                    "kitchenos:InstantBrands:IngredientPreset:ChickenBreast", "kitchenos:InstantBrands:IngredientPreset:ChickenThighBoneless", 
                    "kitchenos:InstantBrands:IngredientPreset:PorkShoulder"
                ]:
                    configurations.append({"configuration_id": "kitchenos:InstantBrands:Amount", "value_id": "kitchenos:InstantBrands:Amount:0to500g"})
            
            await self.hub.client.send_preset_command(self.device_id, "kitchenos:Command:Start", preset_id, configurations)
            return

        modules = schema.get("appliance_modules", [])
        if not modules:
            return

        capabilities = modules[0].get("capabilities", [])
        staged_mode = self.hub.staged_mode.get(self.device_id)
        selected_cap = next((c for c in capabilities if c.get("id") == staged_mode), None)
        if not selected_cap:
            return

        payload_settings = []
        device_settings = self.hub.staged_settings.get(self.device_id, {})
        for setting in selected_cap.get("settings", []):
            set_id = setting.get("id")
            def_val = setting.get("default_value", {})
            def_type = def_val.get("type")
            lookup_key = f"{set_id}_{def_type}"
            
            user_val = device_settings.get(lookup_key)
            new_setting = {"reference_setting_id": set_id}
            
            if def_type == "numeric":
                unit = def_val.get("value", {}).get("reference_unit_id")
                if "metric" in def_val.get("value", {}):
                    unit = def_val["value"]["metric"].get("reference_unit_id")
                val = float(user_val) if user_val is not None else float(def_val.get("value", {}).get("amount", 0))
                new_setting["value"] = {"type": "numeric", "value": val, "reference_unit_id": unit}
                
            elif def_type == "nominal":
                val = user_val if user_val is not None else def_val.get("value", {}).get("id")
                new_setting["value"] = {"type": "nominal", "reference_value_id": val}
                
            elif def_type == "boolean":
                val = user_val if user_val is not None else def_val.get("value", {}).get("value")
                new_setting["value"] = {"type": "boolean", "value": bool(val)}

            payload_settings.append(new_setting)
            
        composite_payload = []
        device_composites = self.hub.staged_composites.get(self.device_id, {})
        for comp_id in selected_cap.get("composite_capability_ids", []):
            if device_composites.get(comp_id, False):
                composite_payload.append({"reference_capability_id": comp_id, "settings": []})

        _LOGGER.info("Starting Manual Mode %s with settings: %s", staged_mode, payload_settings)
        await self._send_advanced_command("kitchenos:Command:Start", staged_mode, payload_settings, composite_payload)

    async def _send_advanced_command(self, command, cap_id, settings, composites):
        headers = {"Authorization": f"Bearer {self.hub.client.id_token}", "Content-Type": "application/json"}
        payload = {
            "command": command,
            "device_id": self.device_id,
            "appliance_module_idx": 0,
            "capability": {"reference_capability_id": cap_id, "settings": settings},
            "composite_capabilities": composites
        }
        await self.hub.client.session.post(f"{self.hub.client.API_BASE}/cooking/execute-capability", headers=headers, json=payload)

class FrescoCancelButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_name = "Cancel Cooking"
    _attr_icon = "mdi:stop-circle"

    def __init__(self, hub, device):
        self.hub = hub
        self.device_id = device.get("device_id")
        self._attr_unique_id = f"{self.device_id}_cancel"

    @property
    def device_info(self):
        return DeviceInfo(identifiers={(DOMAIN, self.device_id)})

    async def async_press(self):
        await self.hub.client.send_command(self.device_id, "kitchenos:Command:Cancel")

class FrescoForceVentButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_name = "Force Release Pressure"
    _attr_icon = "mdi:weather-windy"

    def __init__(self, hub, device):
        self.hub = hub
        self.device_id = device.get("device_id")
        self._attr_unique_id = f"{self.device_id}_vent"

    @property
    def device_info(self):
        return DeviceInfo(identifiers={(DOMAIN, self.device_id)})

    async def async_press(self):
        settings = [{"reference_setting_id": "kitchenos:InstantBrands:VentingSetting", "value": {"type": "nominal", "reference_value_id": "kitchenos:InstantBrands:VentingQuick"}}]
        await self.hub.client.send_command(self.device_id, "kitchenos:Command:Start", "kitchenos:InstantBrands:ReleasePressure", settings)
