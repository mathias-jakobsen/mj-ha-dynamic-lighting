"""Select configuration platform for MJ Adaptive Lighting."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AdaptiveLightingConfigEntry
from .const import (
    CALCULATION_MODES,
    CONF_CALCULATION_MODE,
    CONF_CURVE_SHAPE,
    CURVE_SHAPES,
)
from .entity import AdaptiveLightingEntity
from .manager import AdaptiveLightingManager

PARALLEL_UPDATES = 0


@dataclass(frozen=True, slots=True)
class _SelectSpec:
    """Declarative specification for a profile configuration select entity."""

    key: str
    option_key: str
    config_attr: str
    icon: str
    options: tuple[str, ...]


SELECT_SPECS: tuple[_SelectSpec, ...] = (
    _SelectSpec(
        key="calculation_mode",
        option_key=CONF_CALCULATION_MODE,
        config_attr="calculation_mode",
        icon="mdi:white-balance-sunny",
        options=tuple(CALCULATION_MODES),
    ),
    _SelectSpec(
        key="curve_shape",
        option_key=CONF_CURVE_SHAPE,
        config_attr="curve_shape",
        icon="mdi:chart-bell-curve-cumulative",
        options=tuple(CURVE_SHAPES),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdaptiveLightingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up MJ Adaptive Lighting configuration select entities."""
    manager = entry.runtime_data
    async_add_entities(
        [AdaptiveLightingConfigSelect(manager, spec) for spec in SELECT_SPECS]
    )


class AdaptiveLightingConfigSelect(AdaptiveLightingEntity, SelectEntity):
    """Live-editable circadian mode or curve shape selector entity."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, manager: AdaptiveLightingManager, spec: _SelectSpec) -> None:
        """Initialize the configuration select entity."""
        super().__init__(manager, spec.key)
        self._spec = spec
        self._attr_icon = spec.icon
        self._attr_options = list(spec.options)

    @property
    def current_option(self) -> str:
        """Return currently active option value."""
        return str(getattr(self._manager.config, self._spec.config_attr))

    async def async_select_option(self, option: str) -> None:
        """Persist selected option to ConfigEntry.options and apply live."""
        await self._manager.async_update_option(
            self._spec.option_key,
            option,
            apply_now=True,
        )
