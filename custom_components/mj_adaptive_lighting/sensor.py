"""Sensor platform for MJ Adaptive Lighting."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, PERCENTAGE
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
    """Set up MJ Adaptive Lighting sensor entities for a profile."""
    manager = entry.runtime_data
    async_add_entities(
        [
            AdaptiveLightingColorTempSensor(manager),
            AdaptiveLightingBrightnessSensor(manager),
            AdaptiveLightingProgressSensor(manager),
            AdaptiveLightingManualOverridesSensor(manager),
        ]
    )


class AdaptiveLightingColorTempSensor(AdaptiveLightingEntity, SensorEntity):
    """Current circadian target color temperature in Kelvin."""

    _attr_icon = "mdi:thermometer-lines"
    _attr_native_unit_of_measurement = "K"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, manager: AdaptiveLightingManager) -> None:
        """Initialize the color temperature sensor."""
        super().__init__(manager, "color_temperature")

    @property
    def native_value(self) -> int:
        """Return target color temperature in Kelvin."""
        return self._manager.snapshot.color_temp_kelvin

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return sleep RGB target details alongside Kelvin."""
        snap = self._manager.snapshot
        return {
            "sleep_mode": snap.is_sleep_active,
            "sleep_rgb_active": snap.is_sleep_rgb_active,
            "rgb_color": list(snap.rgb_color),
        }


class AdaptiveLightingBrightnessSensor(AdaptiveLightingEntity, SensorEntity):
    """Current circadian target brightness percentage."""

    _attr_icon = "mdi:brightness-6"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, manager: AdaptiveLightingManager) -> None:
        """Initialize the target brightness sensor."""
        super().__init__(manager, "brightness")

    @property
    def native_value(self) -> int:
        """Return target brightness percentage."""
        return self._manager.snapshot.brightness_pct

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return 8-bit brightness value for downstream templates."""
        return {"brightness_255": self._manager.snapshot.brightness_255}


class AdaptiveLightingProgressSensor(AdaptiveLightingEntity, SensorEntity):
    """Current circadian curve progress percentage (0..100%)."""

    _attr_icon = "mdi:chart-bell-curve"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: AdaptiveLightingManager) -> None:
        """Initialize the circadian progress sensor."""
        super().__init__(manager, "circadian_progress")

    @property
    def native_value(self) -> float:
        """Return curve progress as a rounded percentage."""
        return round(self._manager.snapshot.progress_factor * 100.0, 1)


class AdaptiveLightingManualOverridesSensor(AdaptiveLightingEntity, SensorEntity):
    """Count and per-light map of currently overridden lights."""

    _attr_icon = "mdi:hand-back-right-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: AdaptiveLightingManager) -> None:
        """Initialize the manual overrides diagnostic sensor."""
        super().__init__(manager, "manual_overrides")

    @property
    def native_value(self) -> int:
        """Return number of managed lights currently locked by manual overrides."""
        return len(self._manager.get_overrides_map())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose detailed override map, managed lights, and quirk sets."""
        resolved = self._manager.resolved_targets
        return {
            "overrides": self._manager.get_overrides_map(),
            "managed_lights": list(resolved.managed_lights),
            "split_lights": sorted(resolved.split_lights),
            "no_transition_lights": sorted(resolved.no_transition_lights),
            "sleep_excluded_lights": sorted(resolved.sleep_excluded_lights),
            "interceptor_active": self._manager.hub.interceptor_active,
        }
