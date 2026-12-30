"""Diagnostics support for Dynamic Lighting."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import DynamicLightingConfigEntry

TO_REDACT: set[str] = {"latitude", "longitude", "unique_id"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: DynamicLightingConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for an Dynamic Lighting profile entry."""
    manager = entry.runtime_data
    hub = manager.hub
    resolved = manager.resolved_targets
    snapshot = manager.snapshot

    payload: dict[str, Any] = {
        "entry": {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
        "runtime": {
            "enabled": manager.enabled,
            "adapt_brightness": manager.adapt_brightness,
            "adapt_color": manager.adapt_color,
            "sleep_mode": manager.sleep_mode,
            "paused": manager.is_paused,
            "pause_reason": manager.pause_reason,
            "interceptor_active": hub.interceptor_active,
        },
        "circadian_snapshot": asdict(snapshot),
        "targets": {
            "managed_lights": list(resolved.managed_lights),
            "hardware_groups": sorted(resolved.hardware_groups),
            "group_to_members": {
                gid: sorted(members)
                for gid, members in sorted(resolved.group_to_members.items())
            },
            "split_lights": sorted(resolved.split_lights),
            "no_transition_lights": sorted(resolved.no_transition_lights),
            "sleep_excluded_lights": sorted(resolved.sleep_excluded_lights),
            "overlaps": hub.overlaps,
        },
        "manual_overrides": manager.get_overrides_map(),
        "active_transitions": manager.get_active_transitions_map(),
        "dynamic_scenes": {
            "scene_owned_lights": sorted(hub.get_scene_owned_lights()),
            "subentries": {
                subentry_id: {
                    "name": controller.name,
                    "enabled": controller.enabled,
                    "is_active": controller.is_active,
                    "animation_mode": controller.config.animation_mode,
                    "direction": controller.config.direction,
                    "active_scenes": controller.active_scenes,
                    "active_lights": controller.active_lights,
                    "step_index": controller.max_step_index,
                }
                for subentry_id, controller in sorted(
                    manager.scene_controllers.items()
                )
            },
        },
    }
    return async_redact_data(payload, TO_REDACT)
