"""Support for Elica buttons."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api.core import Controller
from .api.domain import Device
from .const import DOMAIN
from .coordinator import ElicaConnectCoordinator
from .entity import ElicaDeviceEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up filter reset buttons."""
    entry_data = hass.data[DOMAIN][entry.entry_id]
    controller: Controller = entry_data["controller"]
    coordinator: ElicaConnectCoordinator = entry_data["coordinator"]
    entities: list[ButtonEntity] = []

    for device in coordinator.data["devices"].values():
        for hood_filter in device.filters:
            if hood_filter.id is None or hood_filter.is_resettable is not True:
                continue
            entities.append(
                ElicaFilterResetButton(
                    controller, coordinator, device, hood_filter.id, hood_filter.type
                )
            )

    async_add_entities(entities)


class ElicaFilterResetButton(ElicaDeviceEntity, ButtonEntity):
    """Button to reset a hood filter."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:air-filter"

    def __init__(
        self,
        controller: Controller,
        coordinator: ElicaConnectCoordinator,
        device: Device,
        filter_id: int,
        filter_type: str | None,
    ) -> None:
        super().__init__(coordinator, device.uid)
        self._controller = controller
        self._filter_id = filter_id
        normalized_filter_type = (filter_type or "").lower()
        if normalized_filter_type in {"grease", "charcoal"}:
            self._attr_translation_key = f"filter_reset_{normalized_filter_type}"
        else:
            self._attr_translation_key = "filter_reset"
            self._attr_translation_placeholders = {
                "filter_type": filter_type or "filter",
            }
        self._attr_unique_id = f"elica_{device.uid}_filter_reset_{filter_id}"

    async def async_press(self) -> None:
        """Reset the filter and refresh its state."""
        await self._controller.reset_filter(self.device, self._filter_id)
        await self.coordinator.async_request_refresh()
