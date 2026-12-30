"""Button platform for Dynamic Lighting."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    """Set up Dynamic Lighting button entities for a profile and Dynamic Scene subentries."""
    manager = entry.runtime_data
    async_add_entities(
        [
            DynamicLightingApplyNowButton(manager),
            DynamicLightingResetOverridesButton(manager),
        ]
    )
    for subentry_id, controller in manager.scene_controllers.items():
        async_add_entities(
            [DynamicSceneStopButton(controller)],
            config_subentry_id=subentry_id,
        )


class DynamicLightingApplyNowButton(DynamicLightingEntity, ButtonEntity):
    """Button to immediately adapt all active managed lights in this profile."""

    _attr_icon = "mdi:lightbulb-on-outline"

    def __init__(self, manager: DynamicLightingManager) -> None:
        """Initialize the apply now button."""
        super().__init__(manager, "apply_now")

    async def async_press(self) -> None:
        """Trigger immediate adaptation of active lights with a responsive transition."""
        fast_transition = min(self._manager.config.adaptation_transition_seconds, 1.0)
        await self._manager.async_apply(
            is_mode_transition=True,
            reset_overrides=False,
            transition=fast_transition,
        )


class DynamicLightingResetOverridesButton(DynamicLightingEntity, ButtonEntity):
    """Button to clear all manual overrides and re-adapt active lights."""

    _attr_icon = "mdi:lock-reset"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, manager: DynamicLightingManager) -> None:
        """Initialize the reset manual overrides button."""
        super().__init__(manager, "reset_manual_overrides")

    async def async_press(self) -> None:
        """Clear all manual overrides for this profile and re-apply circadian values."""
        await self._manager.async_reset_manual_control(apply_after_reset=True)


class DynamicSceneStopButton(DynamicSceneEntity, ButtonEntity):
    """Button to immediately stop any active scene animations in this subentry."""

    _attr_icon = "mdi:stop-circle-outline"

    def __init__(self, controller: DynamicSceneController) -> None:
        """Initialize the stop dynamic scene button."""
        super().__init__(controller, "stop_scene")

    async def async_press(self) -> None:
        """Stop all active scene animations for this subentry."""
        await self._controller.async_stop_scene(apply_circadian=False)
