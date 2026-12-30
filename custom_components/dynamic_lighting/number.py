"""Number configuration platform for Dynamic Lighting."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory, PERCENTAGE, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DynamicLightingConfigEntry
from .const import (
    CONF_ADAPTATION_TRANSITION_SECONDS,
    CONF_MAX_BRIGHTNESS_PCT,
    CONF_MAX_KELVIN,
    CONF_MIN_BRIGHTNESS_PCT,
    CONF_MIN_KELVIN,
    CONF_SCENE_BRIGHTNESS_VARIATION,
    CONF_SCENE_HUE_VARIATION,
    CONF_SCENE_KELVIN_VARIATION,
    CONF_SCENE_SATURATION_VARIATION,
    CONF_SCENE_STEP_INTERVAL_SECONDS,
    CONF_SCENE_TRANSITION_SECONDS,
    CONF_SLEEP_BRIGHTNESS_PCT,
    CONF_SLEEP_KELVIN,
    CONF_TURN_ON_TRANSITION_SECONDS,
    DOMAIN,
)
from .dynamic_scenes import DynamicSceneController
from .entity import DynamicLightingEntity, DynamicSceneEntity
from .manager import DynamicLightingManager

PARALLEL_UPDATES = 0


@dataclass(frozen=True, slots=True)
class _NumberSpec:
    """Declarative specification for a profile configuration number entity."""

    key: str
    option_key: str
    config_attr: str
    icon: str
    min_value: float
    max_value: float
    step: float
    unit: str
    is_int: bool = True
    apply_on_change: bool = True


NUMBER_SPECS: tuple[_NumberSpec, ...] = (
    _NumberSpec(
        key="min_kelvin",
        option_key=CONF_MIN_KELVIN,
        config_attr="min_kelvin",
        icon="mdi:thermometer-low",
        min_value=1500,
        max_value=4000,
        step=50,
        unit="K",
    ),
    _NumberSpec(
        key="max_kelvin",
        option_key=CONF_MAX_KELVIN,
        config_attr="max_kelvin",
        icon="mdi:thermometer-high",
        min_value=3000,
        max_value=6500,
        step=50,
        unit="K",
    ),
    _NumberSpec(
        key="min_brightness_pct",
        option_key=CONF_MIN_BRIGHTNESS_PCT,
        config_attr="min_brightness_pct",
        icon="mdi:brightness-5",
        min_value=1,
        max_value=100,
        step=1,
        unit=PERCENTAGE,
    ),
    _NumberSpec(
        key="max_brightness_pct",
        option_key=CONF_MAX_BRIGHTNESS_PCT,
        config_attr="max_brightness_pct",
        icon="mdi:brightness-7",
        min_value=1,
        max_value=100,
        step=1,
        unit=PERCENTAGE,
    ),
    _NumberSpec(
        key="sleep_kelvin",
        option_key=CONF_SLEEP_KELVIN,
        config_attr="sleep_kelvin",
        icon="mdi:weather-night",
        min_value=1500,
        max_value=2700,
        step=50,
        unit="K",
    ),
    _NumberSpec(
        key="sleep_brightness_pct",
        option_key=CONF_SLEEP_BRIGHTNESS_PCT,
        config_attr="sleep_brightness_pct",
        icon="mdi:brightness-3",
        min_value=1,
        max_value=30,
        step=1,
        unit=PERCENTAGE,
    ),
    _NumberSpec(
        key="turn_on_transition_seconds",
        option_key=CONF_TURN_ON_TRANSITION_SECONDS,
        config_attr="turn_on_transition_seconds",
        icon="mdi:timer-outline",
        min_value=0.0,
        max_value=10.0,
        step=0.2,
        unit=UnitOfTime.SECONDS,
        is_int=False,
        apply_on_change=False,
    ),
    _NumberSpec(
        key="adaptation_transition_seconds",
        option_key=CONF_ADAPTATION_TRANSITION_SECONDS,
        config_attr="adaptation_transition_seconds",
        icon="mdi:timer-sand",
        min_value=0.0,
        max_value=300.0,
        step=5.0,
        unit=UnitOfTime.SECONDS,
        is_int=False,
        apply_on_change=False,
    ),
)


SCENE_NUMBER_SPECS: tuple[_NumberSpec, ...] = (
    _NumberSpec(
        key="step_interval_seconds",
        option_key=CONF_SCENE_STEP_INTERVAL_SECONDS,
        config_attr="step_interval_seconds",
        icon="mdi:timer-refresh-outline",
        min_value=1.0,
        max_value=300.0,
        step=1.0,
        unit=UnitOfTime.SECONDS,
        is_int=False,
        apply_on_change=False,
    ),
    _NumberSpec(
        key="transition_seconds",
        option_key=CONF_SCENE_TRANSITION_SECONDS,
        config_attr="transition_seconds",
        icon="mdi:timer-sand",
        min_value=0.0,
        max_value=60.0,
        step=0.5,
        unit=UnitOfTime.SECONDS,
        is_int=False,
        apply_on_change=False,
    ),
    _NumberSpec(
        key="brightness_variation",
        option_key=CONF_SCENE_BRIGHTNESS_VARIATION,
        config_attr="brightness_variation",
        icon="mdi:brightness-6",
        min_value=0,
        max_value=50,
        step=1,
        unit=PERCENTAGE,
    ),
    _NumberSpec(
        key="hue_variation",
        option_key=CONF_SCENE_HUE_VARIATION,
        config_attr="hue_variation",
        icon="mdi:palette",
        min_value=0,
        max_value=180,
        step=1,
        unit="°",
    ),
    _NumberSpec(
        key="saturation_variation",
        option_key=CONF_SCENE_SATURATION_VARIATION,
        config_attr="saturation_variation",
        icon="mdi:invert-colors",
        min_value=0,
        max_value=50,
        step=1,
        unit=PERCENTAGE,
    ),
    _NumberSpec(
        key="kelvin_variation",
        option_key=CONF_SCENE_KELVIN_VARIATION,
        config_attr="kelvin_variation",
        icon="mdi:thermometer",
        min_value=0,
        max_value=1500,
        step=25,
        unit="K",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DynamicLightingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Dynamic Lighting and Dynamic Scene configuration number entities."""
    manager = entry.runtime_data
    async_add_entities(
        [DynamicLightingConfigNumber(manager, spec) for spec in NUMBER_SPECS]
    )
    for subentry_id, controller in manager.scene_controllers.items():
        async_add_entities(
            [DynamicSceneConfigNumber(controller, spec) for spec in SCENE_NUMBER_SPECS],
            config_subentry_id=subentry_id,
        )


class DynamicLightingConfigNumber(DynamicLightingEntity, NumberEntity):
    """Live-editable circadian configuration number entity."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.SLIDER

    def __init__(self, manager: DynamicLightingManager, spec: _NumberSpec) -> None:
        """Initialize the configuration number entity."""
        super().__init__(manager, spec.key)
        self._spec = spec
        self._attr_icon = spec.icon
        self._attr_native_min_value = spec.min_value
        self._attr_native_max_value = spec.max_value
        self._attr_native_step = spec.step
        self._attr_native_unit_of_measurement = spec.unit

    @property
    def native_value(self) -> float:
        """Return current configured value."""
        return float(getattr(self._manager.config, self._spec.config_attr))

    async def async_set_native_value(self, value: float) -> None:
        """Validate bounds, persist to ConfigEntry.options, and apply live."""
        coerced: int | float = round(value) if self._spec.is_int else round(float(value), 2)
        cfg = self._manager.config

        if self._spec.option_key == CONF_MIN_KELVIN and int(coerced) >= cfg.max_kelvin:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="kelvin_range_invalid",
            )
        if self._spec.option_key == CONF_MAX_KELVIN and int(coerced) <= cfg.min_kelvin:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="kelvin_range_invalid",
            )
        if (
            self._spec.option_key == CONF_MIN_BRIGHTNESS_PCT
            and int(coerced) > cfg.max_brightness_pct
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="brightness_range_invalid",
            )
        if (
            self._spec.option_key == CONF_MAX_BRIGHTNESS_PCT
            and int(coerced) < cfg.min_brightness_pct
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="brightness_range_invalid",
            )

        await self._manager.async_update_option(
            self._spec.option_key,
            coerced,
            apply_now=self._spec.apply_on_change,
        )


class DynamicSceneConfigNumber(DynamicSceneEntity, NumberEntity):
    """Live-editable Dynamic Scene timing and variation number entity."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.SLIDER

    def __init__(
        self, controller: DynamicSceneController, spec: _NumberSpec
    ) -> None:
        """Initialize the Dynamic Scene number entity."""
        super().__init__(controller, spec.key)
        self._spec = spec
        self._attr_icon = spec.icon
        self._attr_native_min_value = spec.min_value
        self._attr_native_max_value = spec.max_value
        self._attr_native_step = spec.step
        self._attr_native_unit_of_measurement = spec.unit

    @property
    def native_value(self) -> float:
        """Return currently configured numeric value."""
        return float(getattr(self._controller.config, self._spec.config_attr))

    async def async_set_native_value(self, value: float) -> None:
        """Persist updated numeric value to ConfigSubentry.data live."""
        coerced: int | float = (
            round(value) if self._spec.is_int else round(float(value), 2)
        )
        await self._controller.async_update_option(self._spec.option_key, coerced)
