"""Tests for the Elica data update coordinator."""

import json
import logging
from unittest.mock import AsyncMock, MagicMock

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.elica_connect_adapter.const import DOMAIN
from custom_components.elica_connect_adapter.coordinator import (
    ElicaConnectCoordinator,
)

from .conftest import DEVICE_ID, create_mock_device


async def test_mqtt_payload_is_not_logged_or_retained(hass, caplog):
    """MQTT diagnostics omit raw message contents."""
    device = create_mock_device(id=DEVICE_ID)
    device.cuid = "private-cuid-sentinel"
    coordinator = ElicaConnectCoordinator(
        hass, MagicMock(), MockConfigEntry(domain=DOMAIN)
    )
    coordinator.data["devices"] = {DEVICE_ID: device}
    payload = json.dumps(
        [{"dataModel": {"64": 1}, "private_value": "mqtt-payload-sentinel"}]
    )

    with caplog.at_level(
        logging.DEBUG,
        logger="custom_components.elica_connect_adapter.coordinator",
    ):
        await coordinator._async_update_from_mqtt(f"elica/{device.cuid}/state", payload)

    assert "mqtt-payload-sentinel" not in caplog.text
    assert "private-cuid-sentinel" not in caplog.text
    assert device.uid not in caplog.text
    assert "last_message_payload" not in coordinator.data["mqtt_stats"]


async def test_rest_refresh_does_not_log_device_data_model(hass, caplog):
    """REST refresh logs a device count rather than raw capability values."""
    device = MagicMock(
        uid=DEVICE_ID,
        name="Test hood",
        dataModel={"private_value": "rest-data-model-sentinel"},
    )
    controller = MagicMock()
    controller.get_devices = AsyncMock(return_value=[device])
    entry = MockConfigEntry(domain=DOMAIN, options={"mqtt_updates": False})
    coordinator = ElicaConnectCoordinator(hass, controller, entry)

    with caplog.at_level(
        logging.DEBUG,
        logger="custom_components.elica_connect_adapter.coordinator",
    ):
        await coordinator._async_update_data()

    assert "rest-data-model-sentinel" not in caplog.text
    assert "Received devices from controller: 1" in caplog.text
