from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .fresco_api import FrescoClient

class FrescoHub:
    def __init__(self, hass, email, password):
        self.hass = hass
        self.email = email
        self.password = password
        self.client = None
        self.devices = []
        self._callbacks = set()
        self._ws_task = None
        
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
        for cb in self._callbacks:
            cb(data)

    async def start_listening(self):
        self._ws_task = self.hass.loop.create_task(
            self.client.listen_for_updates(self._on_ws_message)
        )

    async def stop_listening(self):
        if self._ws_task:
            self._ws_task.cancel()
