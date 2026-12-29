"""Service actions for Dynamic Lighting."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import (
    ATTR_ADAPT_BRIGHTNESS,
    ATTR_ADAPT_COLOR,
    ATTR_APPLY_AFTER_RESET,
    ATTR_BRIGHTNESS,
    ATTR_COLOR,
    ATTR_CONFIG_ENTRY_ID,
    ATTR_ENTITY_ID,
    ATTR_RESET_OVERRIDES,
    ATTR_TRANSITION,
    DOMAIN,
    SERVICE_APPLY,
    SERVICE_RESET_MANUAL_CONTROL,
    SERVICE_SET_MANUAL_CONTROL,
)
from .interceptor import DynamicLightingHub, get_hub
from .manager import DynamicLightingManager
from .targets import expand_software_light_groups

APPLY_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional(ATTR_RESET_OVERRIDES, default=True): cv.boolean,
        vol.Optional(ATTR_TRANSITION): vol.All(
            vol.Coerce(float), vol.Range(min=0.0, max=600.0)
        ),
        vol.Optional(ATTR_ADAPT_BRIGHTNESS): cv.boolean,
        vol.Optional(ATTR_ADAPT_COLOR): cv.boolean,
    }
)

RESET_MANUAL_CONTROL_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional(ATTR_APPLY_AFTER_RESET, default=True): cv.boolean,
    }
)

SET_MANUAL_CONTROL_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional(ATTR_BRIGHTNESS): cv.boolean,
        vol.Optional(ATTR_COLOR): cv.boolean,
    }
)


def _resolve_target_managers(
    hass: HomeAssistant,
    hub: DynamicLightingHub,
    config_entry_id: str | None,
    entity_ids: str | list[str] | None,
) -> list[tuple[DynamicLightingManager, list[str] | None]]:
    """Resolve matching profile managers and optional scoped light entity lists."""
    normalized_entities: list[str] | None
    if isinstance(entity_ids, str):
        normalized_entities = [entity_ids]
    elif entity_ids is not None:
        normalized_entities = list(entity_ids)
    else:
        normalized_entities = None

    if normalized_entities:
        normalized_entities, _ = expand_software_light_groups(hass, normalized_entities)

    managers = hub.managers
    if not managers:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_profiles_loaded",
        )

    if config_entry_id:
        manager = managers.get(config_entry_id)
        if manager is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="profile_not_found",
                translation_placeholders={"config_entry_id": config_entry_id},
            )
        return [(manager, normalized_entities)]

    if normalized_entities:
        grouped: dict[str, list[str]] = {}
        unmanaged: list[str] = []
        for entity_id in normalized_entities:
            owner = hub.get_owner_manager(entity_id)
            if owner is None:
                parent_info = hub.get_member_parent(entity_id)
                if parent_info is not None:
                    owner = parent_info[0]
            if owner is None:
                unmanaged.append(entity_id)
            else:
                grouped.setdefault(owner.entry_id, []).append(entity_id)
        if not grouped:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="no_managed_lights",
                translation_placeholders={"entities": ", ".join(unmanaged)},
            )
        return [(managers[eid], lights) for eid, lights in grouped.items()]

    return [(manager, None) for manager in managers.values()]


def async_register_services(hass: HomeAssistant) -> None:
    """Register domain-level service actions once in async_setup."""
    if hass.services.has_service(DOMAIN, SERVICE_APPLY):
        return

    async def _async_handle_apply(call: ServiceCall) -> None:
        hub = get_hub(hass)
        config_entry_id: str | None = call.data.get(ATTR_CONFIG_ENTRY_ID)
        entity_ids: list[str] | None = call.data.get(ATTR_ENTITY_ID)
        reset_overrides: bool = bool(call.data.get(ATTR_RESET_OVERRIDES, True))
        transition: float | None = call.data.get(ATTR_TRANSITION)
        adapt_brightness: bool | None = call.data.get(ATTR_ADAPT_BRIGHTNESS)
        adapt_color: bool | None = call.data.get(ATTR_ADAPT_COLOR)

        targets = _resolve_target_managers(hass, hub, config_entry_id, entity_ids)
        for manager, scoped_entities in targets:
            await manager.async_apply(
                entity_ids=scoped_entities,
                reset_overrides=reset_overrides,
                transition=transition,
                adapt_brightness_override=adapt_brightness,
                adapt_color_override=adapt_color,
                is_mode_transition=True,
                is_reload=reset_overrides,
            )

    async def _async_handle_reset_manual_control(call: ServiceCall) -> None:
        hub = get_hub(hass)
        config_entry_id: str | None = call.data.get(ATTR_CONFIG_ENTRY_ID)
        entity_ids: list[str] | None = call.data.get(ATTR_ENTITY_ID)
        apply_after_reset: bool = bool(call.data.get(ATTR_APPLY_AFTER_RESET, True))

        targets = _resolve_target_managers(hass, hub, config_entry_id, entity_ids)
        for manager, scoped_entities in targets:
            await manager.async_reset_manual_control(
                entity_ids=scoped_entities,
                apply_after_reset=apply_after_reset,
            )

    async def _async_handle_set_manual_control(call: ServiceCall) -> None:
        hub = get_hub(hass)
        config_entry_id: str | None = call.data.get(ATTR_CONFIG_ENTRY_ID)
        entity_ids: list[str] | None = call.data.get(ATTR_ENTITY_ID)
        brightness: bool | None = call.data.get(ATTR_BRIGHTNESS)
        color: bool | None = call.data.get(ATTR_COLOR)

        if brightness is None and color is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="missing_manual_control_flag",
            )

        targets = _resolve_target_managers(hass, hub, config_entry_id, entity_ids)
        for manager, scoped_entities in targets:
            manager.set_manual_control(
                scoped_entities,
                brightness=brightness,
                color=color,
            )

    hass.services.async_register(
        DOMAIN, SERVICE_APPLY, _async_handle_apply, schema=APPLY_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RESET_MANUAL_CONTROL,
        _async_handle_reset_manual_control,
        schema=RESET_MANUAL_CONTROL_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_MANUAL_CONTROL,
        _async_handle_set_manual_control,
        schema=SET_MANUAL_CONTROL_SCHEMA,
    )
