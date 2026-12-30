"""The Dynamic Lighting integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, INTEGRATION_NAME, PLATFORMS, SUBENTRY_TYPE_DYNAMIC_SCENE
from .interceptor import get_hub
from .manager import DynamicLightingConfig, DynamicLightingManager
from .services import async_register_services

type DynamicLightingConfigEntry = ConfigEntry[DynamicLightingManager]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Dynamic Lighting domain and register service actions."""
    get_hub(hass)
    async_register_services(hass)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: DynamicLightingConfigEntry
) -> bool:
    """Set up an Dynamic Lighting profile from a config entry."""
    hub = get_hub(hass)
    profile_config = DynamicLightingConfig.from_mappings(entry.data, entry.options)
    manager = DynamicLightingManager(
        hass=hass,
        entry_id=entry.entry_id,
        config=profile_config,
        hub=hub,
        entry=entry,
    )
    entry.runtime_data = manager

    await manager.async_start()
    device_registry = dr.async_get(hass)
    profile_device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=manager.profile_name,
        manufacturer="matjak",
        model=INTEGRATION_NAME,
        entry_type=dr.DeviceEntryType.SERVICE,
    )
    manager.profile_device_id = profile_device.id
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(
    hass: HomeAssistant, entry: DynamicLightingConfigEntry
) -> None:
    """Apply updated options live or reload when Dynamic Scene subentries change structurally."""
    manager = entry.runtime_data
    if manager.is_internal_option_update:
        return

    current_subentry_ids = {
        subentry_id
        for subentry_id, subentry in (getattr(entry, "subentries", None) or {}).items()
        if getattr(subentry, "subentry_type", None) == SUBENTRY_TYPE_DYNAMIC_SCENE
    }
    if current_subentry_ids != set(manager.scene_controllers.keys()):
        await hass.config_entries.async_reload(entry.entry_id)
        return

    manager.sync_scene_subentries_from_entry()
    new_config = DynamicLightingConfig.from_mappings(entry.data, entry.options)
    manager.update_config(new_config)


async def async_unload_entry(
    hass: HomeAssistant, entry: DynamicLightingConfigEntry
) -> bool:
    """Unload an Dynamic Lighting config entry cleanly."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.async_shutdown()
    return unload_ok


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    config_entry: DynamicLightingConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """Allow removing stale Dynamic Scene devices no longer backed by a subentry."""
    if (DOMAIN, config_entry.entry_id) in device_entry.identifiers:
        return False
    active_identifiers = {
        (DOMAIN, f"{config_entry.entry_id}_{subentry_id}")
        for subentry_id in config_entry.runtime_data.scene_controllers
    }
    return not bool(device_entry.identifiers & active_identifiers)
