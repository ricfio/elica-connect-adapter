"""Diagnostics support for Elica Connect."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN

MQTT_DIAGNOSTIC_FIELDS = (
    "connected",
    "last_connection",
    "last_disconnection",
    "last_message_timestamp",
    "total_messages",
    "retained_messages",
    "last_message_retained",
)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return a privacy-conscious diagnostic snapshot for a config entry."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    mqtt_stats = coordinator.data.get("mqtt_stats", {})
    devices = coordinator.data.get("devices", {})
    update_interval = coordinator.update_interval

    return {
        "options": dict(entry.options),
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "update_interval_seconds": (
                update_interval.total_seconds() if update_interval else None
            ),
        },
        "mqtt": {
            field: mqtt_stats[field]
            for field in MQTT_DIAGNOSTIC_FIELDS
            if field in mqtt_stats
        },
        "devices": [
            {
                "device": f"device_{index}",
                "model": device.model,
                "device_type": device.device_type,
                "software_version": device.sw_version,
                "state": asdict(device.state),
                "capabilities": dict(device.data_model),
                "filters": [
                    {
                        "type": hood_filter.type,
                        "status": hood_filter.status,
                        "efficiency": hood_filter.efficiency,
                        "is_resettable": hood_filter.is_resettable,
                    }
                    for hood_filter in device.filters
                ],
            }
            for index, device in enumerate(
                sorted(devices.values(), key=lambda item: item.uid), start=1
            )
        ],
    }
