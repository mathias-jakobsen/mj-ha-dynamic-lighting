"""Binary sensor platform for Dynamic Lighting."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DynamicLightingConfigEntry
from .dynamic_scenes import DynamicSceneController
from .entity import DynamicLightingEntity, DynamicSceneEntity
from .manager import DynamicLightingManager

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DynamicLightingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Dynamic Lighting binary sensor entities for a profile and Dynamic Scene subentries."""
    manager = entry.runtime_data
    async_add_entities([DynamicLightingPausedBinarySensor(manager)])
    for subentry_id, controller in manager.scene_controllers.items():
        async_add_entities(
            [DynamicSceneActiveBinarySensor(controller)],
            config_subentry_id=subentry_id,
        )


class DynamicLightingPausedBinarySensor(DynamicLightingEntity, BinarySensorEntity):
    """Indicates whether this profile is currently paused by its bound pause entity."""

    _attr_icon = "mdi:pause-circle-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: DynamicLightingManager) -> None:
        """Initialize the paused binary sensor."""
        super().__init__(manager, "paused")

    @property
    def is_on(self) -> bool:
        """Return True if the profile is currently paused."""
        return self._manager.is_paused

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the configured pause entity and active pause state reason."""
        return {
            "pause_entity": self._manager.config.pause_entity,
            "pause_reason": self._manager.pause_reason,
        }


class DynamicSceneActiveBinarySensor(DynamicSceneEntity, BinarySensorEntity):
    """Indicates whether this Dynamic Scene subentry is actively animating a scene."""

    _attr_icon = "mdi:palette-advanced"

    def __init__(self, controller: DynamicSceneController) -> None:
        """Initialize the active Dynamic Scene binary sensor."""
        super().__init__(controller, "scene_active")

    @property
    def is_on(self) -> bool:
        """Return True while at least one scene animation loop is running."""
        return self._controller.is_active

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose active scenes, animated light list, animation mode, and step count."""
        return {
            "active_scenes": self._controller.active_scenes,
            "active_lights": self._controller.active_lights,
            "animation_mode": self._controller.config.animation_mode,
            "direction": self._controller.config.direction,
            "step_index": self._controller.max_step_index,
        }
