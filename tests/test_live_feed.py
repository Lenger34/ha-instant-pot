"""The pot's live feed (status, time left) must survive the hour a sign-in lasts.

Instant's sign-in (an Amazon Cognito id token) ends after about an hour. The feed
is a WebSocket whose address carries that token, so every reconnect must sign in
again and use the new token; a reconnect with the old one fails forever.
"""

import asyncio
import logging
import time

import aiohttp
import pytest

from custom_components.instant_connect import fresco_api
from custom_components.instant_connect.fresco_api import FrescoClient


class DroppedFeed:
    """A WebSocket that connects, then drops at once, as an hour passes."""

    def __init__(self, on_drop):
        self._on_drop = on_drop

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def __aiter__(self):
        return self

    async def __anext__(self):
        self._on_drop()
        raise StopAsyncIteration


class FakeSession:
    """Records each feed address; the third connect ends the test."""

    def __init__(self, client, fail_first=False):
        self.client = client
        self.fail_first = fail_first
        self.urls = []

    def ws_connect(self, url, **kwargs):
        self.urls.append(url)
        if len(self.urls) >= 3:
            raise asyncio.CancelledError
        if self.fail_first and len(self.urls) == 1:
            raise aiohttp.ClientConnectionError("feed refused")
        return DroppedFeed(self._expire)

    def _expire(self):
        # The feed drops after the sign-in has ended.
        self.client.token_expires_at = 0


@pytest.fixture
def client(monkeypatch):
    real_sleep = asyncio.sleep

    async def no_wait(_delay, *args, **kwargs):
        await real_sleep(0)

    monkeypatch.setattr(fresco_api.asyncio, "sleep", no_wait)
    client = FrescoClient("cook@example.com", "secret", None)
    tokens = iter(["first", "second", "third"])

    async def refresh():
        client.id_token = next(tokens)
        client.token_expires_at = time.time() + 3600
        return True

    client.refresh_token = "refresh"
    client._refresh_auth = refresh
    return client


async def test_feed_reconnects_with_a_fresh_sign_in(client):
    session = client.session = FakeSession(client)

    async def on_message(_data):
        pass

    with pytest.raises(asyncio.CancelledError):
        await client.listen_for_updates(on_message)

    assert session.urls[0].endswith("idToken=first")
    assert session.urls[1].endswith("idToken=second"), session.urls


async def test_a_failed_feed_connect_is_logged(client, caplog):
    client.session = FakeSession(client, fail_first=True)

    async def on_message(_data):
        pass

    with caplog.at_level(logging.WARNING), pytest.raises(asyncio.CancelledError):
        await client.listen_for_updates(on_message)

    assert "feed refused" in caplog.text
