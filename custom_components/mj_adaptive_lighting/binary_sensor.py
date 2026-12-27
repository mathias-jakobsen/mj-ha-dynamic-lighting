"""Binary sensor platform for MJ Adaptive Lighting."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AdaptiveLightingConfigEntry
from .entity import AdaptiveLightingEntity
from .manager import AdaptiveLightingManager

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdaptiveLightingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up MJ Adaptive Lighting binary sensor entities for a profile."""
    manager = entry.runtime_data
    async_add_entities([AdaptiveLightingPausedBinarySensor(manager)])


class AdaptiveLightingPausedBinarySensor(AdaptiveLightingEntity, BinarySensorEntity):
    """Indicates whether this profile is currently paused by its bound pause entity."""

    _attr_icon = "mdi:pause-circle-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: AdaptiveLightingManager) -> None:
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
