from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .fresco_api import FrescoClient, FrescoCommandError

SECOND = "cckg:Second"


def _is_cook_time(setting):
    """The running program's cook time: a time setting that isn't the venting or delay one."""
    name = (setting.get("reference_setting_id") or "").split(":")[-1]
    value = setting.get("value") or {}
    return value.get("type") == "numeric" and "Time" in name and "Venting" not in name and "Delay" not in name


class FrescoHub:
    def __init__(self, hass, email, password):
        self.hass = hass
        self.email = email
        self.password = password
        self.client = None
        self.devices = []
        self._callbacks = set()
        self._ws_task = None
        # Each pot's last news from the live feed: what it's running now.
        self.live = {}

        # Now these hold data per-device!
        self.staged_mode = {}
        self.staged_preset = {}
        self.staged_settings = {}
        self.staged_composites = {}

    async def authenticate(self):
        session = async_get_clientsession(self.hass)
        self.client = FrescoClient(self.email, self.password, session)
        await self.client.login()
        self.devices = await self.client.get_devices()

    def register_callback(self, callback):
        self._callbacks.add(callback)
        def remove_callback():
            self._callbacks.discard(callback)
        return remove_callback

    async def _on_ws_message(self, data):
        if data.get("device_id"):
            self.live[data["device_id"]] = data
        for cb in self._callbacks:
            cb(data)

    async def add_cook_time(self, device_id, minutes):
        """Add minutes to the cook the pot is running now."""
        live = self.live.get(device_id) or {}
        cap = live.get("capability") or {}
        state = live.get("state", "")
        if not cap or "Ready" in state or "Offline" in state:
            raise HomeAssistantError("Nothing is cooking on the Instant Pot")
        program = (cap.get("state") or {}).get("text") or cap.get("reference_capability_id", "").split(":")[-1]
        setting = next((s for s in cap.get("settings") or [] if _is_cook_time(s)), None)
        if setting is None:
            raise HomeAssistantError(f"{program} has no cook time to add minutes to")
        value = setting["value"]
        unit = value.get("reference_unit_id") or SECOND
        if unit != SECOND:
            raise HomeAssistantError(f"{program}'s cook time is in {unit}, not seconds: no minutes added")
        key = "value" if "value" in value else "amount"
        seconds = int(value[key]) + minutes * 60
        try:
            await self.client.update_cooking(
                device_id,
                cap["reference_capability_id"],
                [
                    {
                        "reference_setting_id": setting["reference_setting_id"],
                        "value": {"type": "numeric", "value": seconds, "reference_unit_id": SECOND, "reference_value_id": None},
                    }
                ],
            )
        except FrescoCommandError as err:
            raise HomeAssistantError(str(err)) from err
        # A second tap before the feed reports the change adds to this one.
        value[key] = seconds

    async def start_listening(self):
        self._ws_task = self.hass.loop.create_task(
            self.client.listen_for_updates(self._on_ws_message)
        )

    async def stop_listening(self):
        if self._ws_task:
            self._ws_task.cancel()
