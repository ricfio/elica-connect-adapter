"""Tests for Elica button entities."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import Platform

from custom_components.elica_connect_adapter.api.domain.hood_filter import HoodFilter
from custom_components.elica_connect_adapter.const import DOMAIN

from .conftest import DEVICE_ID, DEVICE_NAME, create_mock_device, setup_platform

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def test_filter_reset_button_only_created_for_resettable_filter(hass):
    """Expose reset buttons only for filters that can be reset."""
    device = create_mock_device(id=DEVICE_ID, name=DEVICE_NAME)
    device.filters = [
        HoodFilter(id=101, type="grease", is_resettable=True),
        HoodFilter(id=102, type="charcoal", is_resettable=False),
        HoodFilter(id=None, type="grease", is_resettable=True),
    ]

    with patch(
        "custom_components.elica_connect_adapter.coordinator.ElicaConnectCoordinator._async_update_data",
        return_value={"devices": {DEVICE_ID: device}, "mqtt_stats": {}},
    ):
        await setup_platform(hass, DOMAIN, Platform.BUTTON)
        await hass.async_block_till_done()

    assert hass.states.get("button.test_elica_hood_reset_grease_filter") is not None
    assert hass.states.get("button.test_elica_hood_reset_charcoal_filter") is None


async def test_filter_reset_button_sends_command_and_refreshes(hass):
    """Reset the selected filter and refresh coordinator data."""
    device = create_mock_device(id=DEVICE_ID, name=DEVICE_NAME)
    device.filters = [HoodFilter(id=101, type="grease", is_resettable=True)]

    with patch(
        "custom_components.elica_connect_adapter.coordinator.ElicaConnectCoordinator._async_update_data",
        return_value={"devices": {DEVICE_ID: device}, "mqtt_stats": {}},
    ):
        entry = await setup_platform(hass, DOMAIN, Platform.BUTTON)
        await hass.async_block_till_done()

    entry_data = hass.data[DOMAIN][entry.entry_id]
    controller = entry_data["controller"]
    controller.reset_filter = AsyncMock()
    coordinator = entry_data["coordinator"]
    coordinator.async_request_refresh = AsyncMock()

    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.test_elica_hood_reset_grease_filter"},
        blocking=True,
    )

    controller.reset_filter.assert_awaited_once_with(device, 101)
    coordinator.async_request_refresh.assert_awaited_once()
