"""Base entity class for MJ Adaptive Lighting."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, INTEGRATION_NAME
from .manager import AdaptiveLightingManager


class AdaptiveLightingEntity(Entity):
    """Base entity attached to an MJ Adaptive Lighting profile device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: AdaptiveLightingManager, key: str) -> None:
        """Initialize the profile entity."""
        self._manager = manager
        self._attr_unique_id = f"{manager.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, manager.entry_id)},
            name=manager.profile_name,
            manufacturer="matjak",
            model=INTEGRATION_NAME,
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to manager state updates."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._manager.async_add_listener(self._handle_manager_update)
        )

    @callback
    def _handle_manager_update(self) -> None:
        """Push updated state to Home Assistant."""
        self.async_write_ha_state()
