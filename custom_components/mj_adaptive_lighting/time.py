"""Time schedule configuration platform for MJ Adaptive Lighting."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AdaptiveLightingConfigEntry
from .circadian import parse_time_string
from .const import (
    CONF_TIME_EVENING_END,
    CONF_TIME_MORNING_START,
    CONF_TIME_PEAK_END,
    CONF_TIME_PEAK_START,
    CONF_WINTER_HOLD_UNTIL,
)
from .entity import AdaptiveLightingEntity
from .manager import AdaptiveLightingManager

PARALLEL_UPDATES = 0


@dataclass(frozen=True, slots=True)
class _TimeSpec:
    """Declarative specification for a circadian schedule time entity."""

    key: str
    option_key: str
    config_attr: str
    icon: str
    fallback: str


TIME_SPECS: tuple[_TimeSpec, ...] = (
    _TimeSpec(
        key="time_morning_start",
        option_key=CONF_TIME_MORNING_START,
        config_attr="time_morning_start",
        icon="mdi:weather-sunset-up",
        fallback="06:00:00",
    ),
    _TimeSpec(
        key="time_peak_start",
        option_key=CONF_TIME_PEAK_START,
        config_attr="time_peak_start",
        icon="mdi:weather-sunny",
        fallback="07:30:00",
    ),
    _TimeSpec(
        key="time_peak_end",
        option_key=CONF_TIME_PEAK_END,
        config_attr="time_peak_end",
        icon="mdi:weather-sunset-down",
        fallback="20:00:00",
    ),
    _TimeSpec(
        key="time_evening_end",
        option_key=CONF_TIME_EVENING_END,
        config_attr="time_evening_end",
        icon="mdi:weather-night",
        fallback="22:30:00",
    ),
    _TimeSpec(
        key="winter_hold_until",
        option_key=CONF_WINTER_HOLD_UNTIL,
        config_attr="winter_hold_until",
        icon="mdi:snowflake-clock",
        fallback="17:30:00",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdaptiveLightingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up MJ Adaptive Lighting circadian time entities."""
    manager = entry.runtime_data
    async_add_entities(
        [AdaptiveLightingConfigTime(manager, spec) for spec in TIME_SPECS]
    )


class AdaptiveLightingConfigTime(AdaptiveLightingEntity, TimeEntity):
    """Live-editable circadian schedule time entity."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, manager: AdaptiveLightingManager, spec: _TimeSpec) -> None:
        """Initialize the schedule time entity."""
        super().__init__(manager, spec.key)
        self._spec = spec
        self._attr_icon = spec.icon

    @property
    def native_value(self) -> time:
        """Return currently configured schedule time."""
        raw = str(getattr(self._manager.config, self._spec.config_attr))
        return parse_time_string(raw, self._spec.fallback)

    async def async_set_value(self, value: time) -> None:
        """Persist updated HH:MM:SS string to ConfigEntry.options and apply live."""
        formatted = value.strftime("%H:%M:%S")
        await self._manager.async_update_option(
            self._spec.option_key,
            formatted,
            apply_now=True,
        )
