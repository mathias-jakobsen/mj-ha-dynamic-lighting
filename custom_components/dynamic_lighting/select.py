"""Select configuration platform for Dynamic Lighting."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DynamicLightingConfigEntry
from .const import (
    CALCULATION_MODES,
    CONF_CALCULATION_MODE,
    CONF_CURVE_SHAPE,
    CONF_SCENE_ANIMATION_MODE,
    CONF_SCENE_DIRECTION,
    CURVE_SHAPES,
    SCENE_DIRECTIONS,
    SCENE_MODES,
)
from .dynamic_scenes import DynamicSceneController
from .entity import DynamicLightingEntity, DynamicSceneEntity
from .manager import DynamicLightingManager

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


SCENE_SELECT_SPECS: tuple[_SelectSpec, ...] = (
    _SelectSpec(
        key="animation_mode",
        option_key=CONF_SCENE_ANIMATION_MODE,
        config_attr="animation_mode",
        icon="mdi:auto-fix",
        options=tuple(SCENE_MODES),
    ),
    _SelectSpec(
        key="direction",
        option_key=CONF_SCENE_DIRECTION,
        config_attr="direction",
        icon="mdi:swap-horizontal",
        options=tuple(SCENE_DIRECTIONS),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DynamicLightingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Dynamic Lighting and Dynamic Scene configuration select entities."""
    manager = entry.runtime_data
    async_add_entities(
        [DynamicLightingConfigSelect(manager, spec) for spec in SELECT_SPECS]
    )
    for subentry_id, controller in manager.scene_controllers.items():
        async_add_entities(
            [DynamicSceneConfigSelect(controller, spec) for spec in SCENE_SELECT_SPECS],
            config_subentry_id=subentry_id,
        )


class DynamicLightingConfigSelect(DynamicLightingEntity, SelectEntity):
    """Live-editable circadian mode or curve shape selector entity."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, manager: DynamicLightingManager, spec: _SelectSpec) -> None:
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


class DynamicSceneConfigSelect(DynamicSceneEntity, SelectEntity):
    """Live-editable Dynamic Scene animation mode or direction selector entity."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self, controller: DynamicSceneController, spec: _SelectSpec
    ) -> None:
        """Initialize the Dynamic Scene select entity."""
        super().__init__(controller, spec.key)
        self._spec = spec
        self._attr_icon = spec.icon
        self._attr_options = list(spec.options)

    @property
    def current_option(self) -> str:
        """Return currently configured animation mode or direction."""
        return str(getattr(self._controller.config, self._spec.config_attr))

    async def async_select_option(self, option: str) -> None:
        """Persist selected option to ConfigSubentry.data live."""
        await self._controller.async_update_option(self._spec.option_key, option)
