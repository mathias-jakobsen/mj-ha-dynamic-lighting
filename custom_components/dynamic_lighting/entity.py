"""Base entity class for Dynamic Lighting."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, INTEGRATION_NAME
from .dynamic_scenes import DynamicSceneController
from .manager import DynamicLightingManager


class DynamicLightingEntity(Entity):
    """Base entity attached to an Dynamic Lighting profile device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: DynamicLightingManager, key: str) -> None:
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


class DynamicSceneEntity(Entity):
    """Base entity attached to a Dynamic Scene subentry device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, controller: DynamicSceneController, key: str) -> None:
        """Initialize the Dynamic Scene subentry entity."""
        self._controller = controller
        self._manager = controller.manager
        self._attr_unique_id = (
            f"{controller.manager.entry_id}_{controller.subentry_id}_{key}"
        )
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={
                (DOMAIN, f"{controller.manager.entry_id}_{controller.subentry_id}")
            },
            name=controller.name,
            manufacturer="matjak",
            model="Dynamic Scene",
            entry_type=DeviceEntryType.SERVICE,
            **(
                {"via_device_id": controller.manager.profile_device_id}
                if controller.manager.profile_device_id
                else {}
            ),
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to Dynamic Scene controller state updates."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._controller.async_add_listener(self._handle_controller_update)
        )

    @callback
    def _handle_controller_update(self) -> None:
        """Push updated state to Home Assistant."""
        self.async_write_ha_state()
