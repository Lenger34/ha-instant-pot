from homeassistant.components.select import SelectEntity
from homeassistant.helpers.entity import DeviceInfo
from .const import DOMAIN
import logging

_LOGGER = logging.getLogger(__name__)

PRO_MAX_PRESETS = {
    "Manual Mode": "None",
    "Arborio": "kitchenos:InstantBrands:IngredientPreset:Arborio",
    "Beef Ribs": "kitchenos:InstantBrands:IngredientPreset:BeefRibs",
    "Beef Stew": "kitchenos:InstantBrands:IngredientPreset:BeefStew",
    "Beets, whole": "kitchenos:InstantBrands:IngredientPreset:BeetsWhole",
    "Brisket": "kitchenos:InstantBrands:IngredientPreset:Brisket",
    "Broccoli": "kitchenos:InstantBrands:IngredientPreset:Broccoli",
    "Brown Rice": "kitchenos:InstantBrands:IngredientPreset:BrownRice",
    "Carrots": "kitchenos:InstantBrands:IngredientPreset:Carrots",
    "Cauliflower": "kitchenos:InstantBrands:IngredientPreset:Cauliflower",
    "Cheesecake": "kitchenos:InstantBrands:IngredientPreset:Cheesecake",
    "Chicken Breast, boneless": "kitchenos:InstantBrands:IngredientPreset:ChickenBreast",
    "Chicken Thigh, bone-in": "kitchenos:InstantBrands:IngredientPreset:ChickenThigh",
    "Chicken Thigh, boneless": "kitchenos:InstantBrands:IngredientPreset:ChickenThighBoneless",
    "Corn on the cob": "kitchenos:InstantBrands:IngredientPreset:CornOnTheCob",
    "Couscous": "kitchenos:InstantBrands:IngredientPreset:Couscous",
    "Dried Black Beans": "kitchenos:InstantBrands:IngredientPreset:DriedBlackBeans",
    "Dried Chickpeas": "kitchenos:InstantBrands:IngredientPreset:DriedChickpeas",
    "Dried Pinto Beans": "kitchenos:InstantBrands:IngredientPreset:DriedPintoBeans",
    "Dried lentils, green or brown": "kitchenos:InstantBrands:IngredientPreset:DriedLentils",
    "Fettuccine": "kitchenos:InstantBrands:IngredientPreset:Fettuccine",
    "Fish Filet": "kitchenos:InstantBrands:IngredientPreset:FishFillet",
    "Fish Steaks": "kitchenos:InstantBrands:IngredientPreset:FishSteaks",
    "Fusilli": "kitchenos:InstantBrands:IngredientPreset:Fusilli",
    "Gnocchi": "kitchenos:InstantBrands:IngredientPreset:Gnocchi",
    "Green beans": "kitchenos:InstantBrands:IngredientPreset:GreenBeans",
    "Hard Boil": "kitchenos:InstantBrands:IngredientPreset:HardBoil",
    "Lamb Shank": "kitchenos:InstantBrands:IngredientPreset:LambShank",
    "Lamb Shoulder": "kitchenos:InstantBrands:IngredientPreset:LambShoulder",
    "Large shells": "kitchenos:InstantBrands:IngredientPreset:LargeShells",
    "Medium Boil": "kitchenos:InstantBrands:IngredientPreset:MediumBoil",
    "Oats, Quick": "kitchenos:InstantBrands:IngredientPreset:OatsQuick",
    "Oats, Steel-Cut": "kitchenos:InstantBrands:IngredientPreset:OatsSteelCut",
    "Penne": "kitchenos:InstantBrands:IngredientPreset:Penne",
    "Pork Shoulder": "kitchenos:InstantBrands:IngredientPreset:PorkShoulder",
    "Potatoes, 1 to 1.5-inch cubes": "kitchenos:InstantBrands:IngredientPreset:PotatoesCubes",
    "Potatoes, large, whole": "kitchenos:InstantBrands:IngredientPreset:PotatoesLargeWhole",
    "Potatoes, small, whole": "kitchenos:InstantBrands:IngredientPreset:PotatoesSmallWhole",
    "Rigatoni": "kitchenos:InstantBrands:IngredientPreset:Rigatoni",
    "Soft Boil": "kitchenos:InstantBrands:IngredientPreset:SoftBoil",
    "Spaghetti": "kitchenos:InstantBrands:IngredientPreset:Spaghetti",
    "Sweet potato, whole": "kitchenos:InstantBrands:IngredientPreset:SweetPotatoWhole",
    "Tortellini": "kitchenos:InstantBrands:IngredientPreset:Tortellini",
    "White Rice": "kitchenos:InstantBrands:IngredientPreset:WhiteRice",
    "Wild Rice": "kitchenos:InstantBrands:IngredientPreset:WildRice"
}

async def async_setup_entry(hass, entry, async_add_entities):
    hub = hass.data[DOMAIN][entry.entry_id]
    entities = []
    
    for device in hub.devices:
        schema = device.get("schema", {})
        modules = schema.get("appliance_modules", [])
        
        if modules and "capabilities" in modules[0]:
            entities.append(FrescoModeSelect(hub, device))
            
            unique_settings = {}
            for cap in modules[0].get("capabilities", []):
                for setting in cap.get("settings", []):
                    def_type = setting.get("default_value", {}).get("type")
                    if def_type == "nominal":
                        unique_settings[f"{setting.get('id')}_{def_type}"] = setting
                        
            for key, setting in unique_settings.items():
                entities.append(FrescoDynamicSelect(hub, device, setting, key))

        entities.append(FrescoPresetSelect(hub, device))

    async_add_entities(entities)

class FrescoPresetSelect(SelectEntity):
    _attr_has_entity_name = True
    _attr_name = "Ingredient Preset"
    _attr_icon = "mdi:food-steak"

    def __init__(self, hub, device):
        self.hub = hub
        self.device_id = device.get("device_id")
        self._attr_unique_id = f"{self.device_id}_preset"
        
        appliance_id = device.get("appliance", {}).get("id", "")
        if "InstantProMaxWiFi" in appliance_id:
            self.preset_map = PRO_MAX_PRESETS
        else:
            self.preset_map = {"Manual Mode": "None"}
            presets = device.get("schema", {}).get("ingredient_presets", [])
            valid_presets = [p for p in presets if p.get("name") and p.get("id")]
            valid_presets.sort(key=lambda x: x["name"])
            for p in valid_presets:
                self.preset_map[p["name"]] = p["id"]
                
        self._attr_options = list(self.preset_map.keys())
        self._attr_current_option = self._attr_options[0]
        self.hub.staged_preset[self.device_id] = "None"

    @property
    def device_info(self):
        return DeviceInfo(identifiers={(DOMAIN, self.device_id)})

    async def async_select_option(self, option: str):
        self._attr_current_option = option
        self.hub.staged_preset[self.device_id] = self.preset_map[option]
        self.async_write_ha_state()

class FrescoModeSelect(SelectEntity):
    _attr_has_entity_name = True
    _attr_name = "Cooking Mode"
    _attr_icon = "mdi:chef-hat"

    def __init__(self, hub, device):
        self.hub = hub
        self.device_id = device.get("device_id")
        self._attr_unique_id = f"{self.device_id}_mode"
        
        self.modes_map = {}
        modules = device.get("schema", {}).get("appliance_modules", [])
        if modules:
            for cap in modules[0].get("capabilities", []):
                if cap.get("type") in ["kitchenos:StandardCapability", "kitchenos:PresetCapability"]:
                    self.modes_map[cap.get("name", "Unknown")] = cap.get("id")
        
        if not self.modes_map:
            self.modes_map = {"Keep Warm": "kitchenos:InstantBrands:KeepWarm"}
            
        self._attr_options = list(self.modes_map.keys())
        self._attr_current_option = self._attr_options[0]
        self.hub.staged_mode[self.device_id] = self.modes_map[self._attr_current_option]

    @property
    def device_info(self):
        return DeviceInfo(identifiers={(DOMAIN, self.device_id)})

    async def async_select_option(self, option: str):
        self._attr_current_option = option
        self.hub.staged_mode[self.device_id] = self.modes_map[option]
        self.async_write_ha_state()

class FrescoDynamicSelect(SelectEntity):
    _attr_has_entity_name = True

    def __init__(self, hub, device, setting, lookup_key):
        self.hub = hub
        self.device_id = device.get("device_id")
        self.lookup_key = lookup_key
        
        raw_name = setting.get("id", "Setting").split(":")[-1]
        self._attr_name = raw_name.replace("Setting", " Level") if "Temp" in raw_name else raw_name.replace("Setting", " Strategy")
        self._attr_unique_id = f"{self.device_id}_{lookup_key}"
        
        self.options_map = {}
        for opt in setting.get("allowed_values", {}).get("nominal", []):
            self.options_map[opt.get("name", "Unknown")] = opt.get("id")
            
        self._attr_options = list(self.options_map.keys())
        def_val_id = setting.get("default_value", {}).get("value", {}).get("id")
        self._attr_current_option = next((name for name, i in self.options_map.items() if i == def_val_id), self._attr_options[0] if self._attr_options else "None")
        
        if self.device_id not in self.hub.staged_settings:
            self.hub.staged_settings[self.device_id] = {}
        self.hub.staged_settings[self.device_id][self.lookup_key] = self.options_map.get(self._attr_current_option)

    @property
    def device_info(self):
        return DeviceInfo(identifiers={(DOMAIN, self.device_id)})

    async def async_select_option(self, option: str):
        self._attr_current_option = option
        self.hub.staged_settings[self.device_id][self.lookup_key] = self.options_map.get(option)
        self.async_write_ha_state()
