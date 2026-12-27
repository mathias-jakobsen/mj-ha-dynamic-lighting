"""The Dynamic Lighting integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PLATFORMS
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
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(
    hass: HomeAssistant, entry: DynamicLightingConfigEntry
) -> None:
    """Apply updated options or reconfigured settings live."""
    new_config = DynamicLightingConfig.from_mappings(entry.data, entry.options)
    entry.runtime_data.update_config(new_config)


async def async_unload_entry(
    hass: HomeAssistant, entry: DynamicLightingConfigEntry
) -> bool:
    """Unload an Dynamic Lighting config entry cleanly."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.async_shutdown()
    return unload_ok
