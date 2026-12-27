"""Number configuration platform for MJ Adaptive Lighting."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory, PERCENTAGE, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AdaptiveLightingConfigEntry
from .const import (
    CONF_ADAPTATION_TRANSITION_SECONDS,
    CONF_MAX_BRIGHTNESS_PCT,
    CONF_MAX_KELVIN,
    CONF_MIN_BRIGHTNESS_PCT,
    CONF_MIN_KELVIN,
    CONF_SLEEP_BRIGHTNESS_PCT,
    CONF_SLEEP_KELVIN,
    CONF_TURN_ON_TRANSITION_SECONDS,
    DOMAIN,
)
from .entity import AdaptiveLightingEntity
from .manager import AdaptiveLightingManager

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


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AdaptiveLightingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up MJ Adaptive Lighting configuration number entities."""
    manager = entry.runtime_data
    async_add_entities(
        [AdaptiveLightingConfigNumber(manager, spec) for spec in NUMBER_SPECS]
    )


class AdaptiveLightingConfigNumber(AdaptiveLightingEntity, NumberEntity):
    """Live-editable circadian configuration number entity."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.SLIDER

    def __init__(self, manager: AdaptiveLightingManager, spec: _NumberSpec) -> None:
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
