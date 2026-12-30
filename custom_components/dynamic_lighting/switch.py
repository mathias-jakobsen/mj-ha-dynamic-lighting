"""Switch platform for Dynamic Lighting."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import DynamicLightingConfigEntry
from .const import UNAVAILABLE_STATES
from .dynamic_scenes import DynamicSceneController
from .entity import DynamicLightingEntity, DynamicSceneEntity
from .manager import DynamicLightingManager

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DynamicLightingConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Dynamic Lighting switch entities for a profile and its Dynamic Scene subentries."""
    manager = entry.runtime_data
    async_add_entities(
        [
            DynamicLightingEnabledSwitch(manager),
            DynamicLightingAdaptBrightnessSwitch(manager),
            DynamicLightingAdaptColorSwitch(manager),
            DynamicLightingSleepModeSwitch(manager),
        ]
    )
    for subentry_id, controller in manager.scene_controllers.items():
        async_add_entities(
            [DynamicSceneEnabledSwitch(controller)],
            config_subentry_id=subentry_id,
        )


class _DynamicLightingSwitchBase(DynamicLightingEntity, RestoreEntity, SwitchEntity):
    """Base switch entity with state restoration across restarts."""

    def __init__(self, manager: DynamicLightingManager, key: str, icon: str) -> None:
        """Initialize the switch entity."""
        super().__init__(manager, key)
        self._attr_icon = icon


class DynamicLightingEnabledSwitch(_DynamicLightingSwitchBase):
    """Master enable switch and main feature entity for an dynamic lighting profile."""

    _attr_name = None

    def __init__(self, manager: DynamicLightingManager) -> None:
        """Initialize the master enable switch as the profile's primary device entity."""
        super().__init__(manager, "enabled", "mdi:lightbulb-auto")
        self._attr_translation_key = None

    @property
    def is_on(self) -> bool:
        """Return True if this profile is enabled."""
        return self._manager.enabled

    async def async_added_to_hass(self) -> None:
        """Restore previous enabled state on startup."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in (STATE_ON, STATE_OFF):
            self._manager.enabled = last_state.state == STATE_ON
            self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable dynamic lighting for this profile."""
        await self._manager.async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable dynamic lighting for this profile."""
        await self._manager.async_set_enabled(False)


class DynamicLightingAdaptBrightnessSwitch(_DynamicLightingSwitchBase):
    """Toggle adaptive brightness control."""

    def __init__(self, manager: DynamicLightingManager) -> None:
        """Initialize the adapt brightness switch."""
        super().__init__(manager, "adapt_brightness", "mdi:brightness-auto")

    @property
    def is_on(self) -> bool:
        """Return True if brightness adaptation is enabled."""
        return self._manager.adapt_brightness

    async def async_added_to_hass(self) -> None:
        """Restore previous adapt brightness state on startup."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in (STATE_ON, STATE_OFF):
            self._manager.adapt_brightness = last_state.state == STATE_ON
            self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable brightness adaptation."""
        await self._manager.async_set_adapt_brightness(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable brightness adaptation."""
        await self._manager.async_set_adapt_brightness(False)


class DynamicLightingAdaptColorSwitch(_DynamicLightingSwitchBase):
    """Toggle adaptive color temperature and sleep RGB control."""

    def __init__(self, manager: DynamicLightingManager) -> None:
        """Initialize the adapt color switch."""
        super().__init__(manager, "adapt_color", "mdi:palette-outline")

    @property
    def is_on(self) -> bool:
        """Return True if color adaptation is enabled."""
        return self._manager.adapt_color

    async def async_added_to_hass(self) -> None:
        """Restore previous adapt color state on startup."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in (STATE_ON, STATE_OFF):
            self._manager.adapt_color = last_state.state == STATE_ON
            self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable color adaptation."""
        await self._manager.async_set_adapt_color(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable color adaptation."""
        await self._manager.async_set_adapt_color(False)


class DynamicLightingSleepModeSwitch(_DynamicLightingSwitchBase):
    """Toggle sleep lighting mode (last-writer-wins with optional bound sleep entity)."""

    def __init__(self, manager: DynamicLightingManager) -> None:
        """Initialize the sleep mode switch."""
        super().__init__(manager, "sleep_mode", "mdi:bed")

    @property
    def is_on(self) -> bool:
        """Return True if sleep mode is active."""
        return self._manager.sleep_mode

    async def async_added_to_hass(self) -> None:
        """Restore sleep mode state if no valid bound sleep entity state took precedence."""
        await super().async_added_to_hass()
        bound_entity = self._manager.config.sleep_entity
        bound_has_live_state = False
        if bound_entity:
            bound_state = self.hass.states.get(bound_entity)
            if bound_state is not None and bound_state.state not in UNAVAILABLE_STATES:
                bound_has_live_state = True
        if not bound_has_live_state:
            last_state = await self.async_get_last_state()
            if last_state is not None and last_state.state in (STATE_ON, STATE_OFF):
                await self._manager.async_set_sleep_mode(
                    last_state.state == STATE_ON, apply_now=False
                )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Activate sleep lighting mode."""
        await self._manager.async_set_sleep_mode(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Deactivate sleep lighting mode."""
        await self._manager.async_set_sleep_mode(False)


class DynamicSceneEnabledSwitch(DynamicSceneEntity, RestoreEntity, SwitchEntity):
    """Master enable switch for a Dynamic Scene subentry."""

    _attr_name = None
    _attr_icon = "mdi:auto-fix"

    def __init__(self, controller: DynamicSceneController) -> None:
        """Initialize the Dynamic Scene master enable switch."""
        super().__init__(controller, "scene_enabled")
        self._attr_translation_key = None

    @property
    def is_on(self) -> bool:
        """Return True if automatic animation is enabled for this subentry."""
        return self._controller.enabled

    async def async_added_to_hass(self) -> None:
        """Restore previous enabled state across restarts."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in (STATE_ON, STATE_OFF):
            self._controller.enabled = last_state.state == STATE_ON
            self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable automatic scene animation."""
        await self._controller.async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable automatic scene animation and stop any active session."""
        await self._controller.async_set_enabled(False)
