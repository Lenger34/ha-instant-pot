import asyncio
import aiohttp
import time
import json
import logging
from typing import Optional, List, Dict, Any, Callable, Awaitable

_LOGGER = logging.getLogger(__name__)


class FrescoCommandError(Exception):
    """Instant's cloud refused a command."""


class FrescoClient:
    COGNITO_URL = "https://cognito-idp.us-east-2.amazonaws.com/"
    CLIENT_ID = "12h9ohdq2ue95nsrqthm9s9d0l"
    API_BASE = "https://api.fresco-kitchenos.com"
    WS_BASE = "wss://notifications.fresco-kitchenos.com"

    def __init__(self, email: str, password: str, session: aiohttp.ClientSession):
        self.email = email
        self.password = password
        self.session = session
        self.id_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.token_expires_at: float = 0

    async def _ensure_auth(self):
        if self.id_token and time.time() < self.token_expires_at:
            return
        if self.refresh_token:
            if await self._refresh_auth():
                return
        await self.login()

    async def login(self) -> bool:
        headers = {"X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth", "Content-Type": "application/x-amz-json-1.1", "User-Agent": "ktor-client"}
        payload = {"ClientId": self.CLIENT_ID, "AuthFlow": "USER_PASSWORD_AUTH", "AuthParameters": {"USERNAME": self.email, "PASSWORD": self.password}}
        async with self.session.post(self.COGNITO_URL, headers=headers, json=payload) as resp:
            data = await resp.json(content_type=None)
            if "AuthenticationResult" in data:
                auth = data["AuthenticationResult"]
                self.id_token = auth["IdToken"]
                self.refresh_token = auth["RefreshToken"]
                self.token_expires_at = time.time() + auth["ExpiresIn"] - 60
                return True
            raise Exception(f"Login failed: {data}")

    async def _refresh_auth(self) -> bool:
        headers = {"X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth", "Content-Type": "application/x-amz-json-1.1", "User-Agent": "ktor-client"}
        payload = {"ClientId": self.CLIENT_ID, "AuthFlow": "REFRESH_TOKEN_AUTH", "AuthParameters": {"REFRESH_TOKEN": self.refresh_token}}
        async with self.session.post(self.COGNITO_URL, headers=headers, json=payload) as resp:
            data = await resp.json(content_type=None)
            if "AuthenticationResult" in data:
                auth = data["AuthenticationResult"]
                self.id_token = auth["IdToken"]
                self.token_expires_at = time.time() + auth["ExpiresIn"] - 60
                return True
            return False

    async def get_devices(self) -> List[Dict[str, Any]]:
        await self._ensure_auth()
        headers = {
            "Authorization": f"Bearer {self.id_token}", 
            "Accept": "application/x.default+json;version=2", 
            "Accept-Language": "en-GB", # This forces the API to return Preset Names!
            "Content-Type": "application/json",
            "User-Agent": "ktor-client"
        }
        async with self.session.get(f"{self.API_BASE}/user/", headers=headers) as resp:
            data = await resp.json()
            devices = data.get("devices", [])
            
        for dev in devices:
            app_id = dev.get("appliance", {}).get("id")
            if app_id:
                async with self.session.get(f"{self.API_BASE}/appliances/{app_id}", headers=headers) as r:
                    if r.status == 200:
                        dev["schema"] = await r.json()
        return devices

    async def send_command(self, device_id: str, command: str, capability_id: str = None, settings: List[Dict[str, Any]] = None, composites: List[Dict[str, Any]] = None) -> bool:
        """Send a command; raises FrescoCommandError if Instant's cloud refuses it."""
        await self._ensure_auth()
        headers = {"Authorization": f"Bearer {self.id_token}", "Content-Type": "application/json", "User-Agent": "ktor-client"}
        payload = {"command": command, "device_id": device_id, "appliance_module_idx": 0}
        if capability_id:
            payload["capability"] = {"reference_capability_id": capability_id, "settings": settings or []}
            payload["composite_capabilities"] = composites or []
        async with self.session.post(f"{self.API_BASE}/cooking/execute-capability", headers=headers, json=payload) as resp:
            await self._raise_if_refused(resp, command)
        return True

    async def send_preset_command(self, device_id: str, command: str, preset_id: str, configurations: List[Dict[str, Any]] = None) -> bool:
        """Start an ingredient preset; raises FrescoCommandError if Instant's cloud refuses it."""
        await self._ensure_auth()
        headers = {"Authorization": f"Bearer {self.id_token}", "Content-Type": "application/json", "User-Agent": "ktor-client"}
        payload = {
            "command": command,
            "device_id": device_id,
            "ingredient_preset": {"ingredient_preset_id": preset_id, "configurations": configurations or []}
        }
        async with self.session.post(f"{self.API_BASE}/cooking/execute", headers=headers, json=payload) as resp:
            await self._raise_if_refused(resp, command)
        return True

    async def update_cooking(self, device_id: str, capability_id: str, settings: List[Dict[str, Any]]) -> bool:
        """Change settings of the cook that's running; raises FrescoCommandError if Instant's cloud refuses.

        The shape seanlaidlaw's and cchip201's forks send: only the settings that change.
        """
        await self._ensure_auth()
        command = "kitchenos:Command:Update"
        headers = {"Authorization": f"Bearer {self.id_token}", "Content-Type": "application/json", "User-Agent": "ktor-client"}
        payload = {
            "appliance_module_idx": 0,
            "device_id": device_id,
            "command": command,
            "composite_capabilities": [],
            "capability": {"reference_capability_id": capability_id, "settings": settings},
        }
        async with self.session.post(f"{self.API_BASE}/cooking/execute", headers=headers, json=payload) as resp:
            await self._raise_if_refused(resp, command)
        return True

    @staticmethod
    async def _raise_if_refused(resp, command: str):
        if resp.status in (200, 202):
            return
        text = (await resp.text()).strip()
        _LOGGER.error("Instant's cloud refused %s: HTTP %s %s", command, resp.status, text)
        raise FrescoCommandError(f"Instant's cloud refused {command.split(':')[-1]} (HTTP {resp.status}): {text[:200]}")

    async def listen_for_updates(self, callback: Callable[[Dict[str, Any]], Awaitable[None]]):
        backoff = 5
        while True:
            try:
                # Re-auth and rebuild the URL on EVERY (re)connect — Cognito id
                # tokens expire (~1 h), so a URL built once before the loop
                # would make every reconnect after expiry fail forever.
                await self._ensure_auth()
                ws_url = f"{self.WS_BASE}/?idToken={self.id_token}"
                async with self.session.ws_connect(ws_url, heartbeat=30.0) as ws:
                    _LOGGER.debug("WebSocket connected to %s", self.WS_BASE)
                    backoff = 5  # reset after a successful connect
                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            await callback(json.loads(msg.data))
                        elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            _LOGGER.debug("WebSocket closed/error: %s", msg.type)
                            break
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Don't fail silently — a permanently-broken socket looks
                # identical to "no news" otherwise.
                _LOGGER.warning(
                    "WebSocket connection failed (%s: %s); retrying in %ss",
                    type(exc).__name__, exc, backoff,
                )
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 300)
