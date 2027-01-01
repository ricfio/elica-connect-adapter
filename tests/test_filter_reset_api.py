"""Tests for the filter-reset cloud API command."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.elica_connect_adapter.api.core import Controller
from custom_components.elica_connect_adapter.api.domain import Device

from .conftest import create_mock_device


def test_device_parses_filter_resettable_flag():
    """Keep cloud reset eligibility on parsed filters."""
    device = Device.create_from_json(
        {
            "id": "test-device",
            "cuid": "test-cuid",
            "filters": [
                {"id": 101, "type": "grease", "isResettable": True},
                {"id": 102, "type": "charcoal", "isResettable": False},
            ],
        }
    )

    assert [filter.is_resettable for filter in device.filters] == [True, False]


@pytest.mark.asyncio
async def test_reset_filter_posts_filter_id_to_cloud():
    """Send a filter reset through the authenticated device endpoint."""
    auth_provider = MagicMock()
    auth_provider.ensure_authenticated = AsyncMock()
    auth_provider.get_header_for_user_auth = AsyncMock(
        return_value={"Authorization": "Bearer test-token"}
    )
    rest_client = MagicMock()
    rest_client.post = AsyncMock(return_value={})
    controller = Controller(auth_provider, rest_client, MagicMock())
    device = create_mock_device()

    await controller.reset_filter(device, 101)

    auth_provider.ensure_authenticated.assert_awaited_once()
    rest_client.post.assert_awaited_once_with(
        f"devices/{device.uid}/resetFilter?filterId=101",
        headers={"Authorization": "Bearer test-token"},
    )


@pytest.mark.asyncio
async def test_rest_post_accepts_successful_empty_response():
    """Treat an empty success body as accepted for commands with no response."""
    from custom_components.elica_connect_adapter.api.adapters.ha.rest_aiohttp import (
        AioHttpRestClient,
    )

    client = object.__new__(AioHttpRestClient)
    client.base_url = "https://example.test/api"
    client.timeout = None
    client.session = MagicMock()
    response = MagicMock()
    response.__aenter__ = AsyncMock(return_value=response)
    response.__aexit__ = AsyncMock(return_value=False)
    response.ok = True
    response.read = AsyncMock(return_value=b"")
    client.session.post.return_value = response

    assert await client.post("resetFilter") is None
