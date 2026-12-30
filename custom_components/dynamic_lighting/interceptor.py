"""Domain-level hub, overlap ownership, and zero-flash light service interception."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
import time
from typing import TYPE_CHECKING, Any

from homeassistant.const import (
    ATTR_ENTITY_ID,
    EVENT_HOMEASSISTANT_STOP,
    SERVICE_TOGGLE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.core import Context, Event, HomeAssistant, ServiceCall

from .const import DOMAIN, MAX_OWN_CONTEXTS, OWN_CONTEXT_TTL_SECONDS
from .targets import (
    TARGET_KEYS,
    expand_software_light_groups,
    resolve_service_call_lights,
)

if TYPE_CHECKING:
    from .manager import DynamicLightingManager

_LOGGER = logging.getLogger(__name__)

LIGHT_DOMAIN = "light"


class DynamicLightingHub:
    """Domain-level coordinator managing profiles, ownership, and service interception."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the domain hub."""
        self.hass = hass
        self._managers: dict[str, DynamicLightingManager] = {}
        self._load_order: list[str] = []
        self._ownership: dict[str, str] = {}
        self._overlaps: dict[str, list[str]] = {}
        self._member_to_owner_group: dict[str, tuple[str, str]] = {}
        self._warned_overlaps: set[tuple[str, tuple[str, ...]]] = set()
        self._own_contexts: dict[str, float] = {}
        self._scene_owned_lights: dict[str, set[str]] = {}

        self._intercept_installed = False
        self._intercept_fallback_warned = False
        self._original_turn_on: Any | None = None
        self._original_toggle: Any | None = None
        self._stop_unsub: Callable[[], None] | None = None

    @property
    def managers(self) -> dict[str, DynamicLightingManager]:
        """Return loaded managers keyed by config entry ID."""
        return dict(self._managers)

    @property
    def overlaps(self) -> dict[str, list[str]]:
        """Return currently overlapping light entity IDs mapped to matching entry IDs."""
        return {eid: list(entries) for eid, entries in self._overlaps.items()}

    @property
    def interceptor_active(self) -> bool:
        """Return True if the light.turn_on / light.toggle service wrapper is installed."""
        return self._intercept_installed

    def register_manager(self, manager: DynamicLightingManager) -> None:
        """Register a loaded profile manager and reconcile interception and ownership."""
        entry_id = manager.entry_id
        self._managers[entry_id] = manager
        if entry_id not in self._load_order:
            self._load_order.append(entry_id)
        self.recompute_ownership()
        self.reconcile_interceptor()

    def unregister_manager(self, entry_id: str) -> None:
        """Unregister a profile manager and restore interception if no longer needed."""
        self._managers.pop(entry_id, None)
        if entry_id in self._load_order:
            self._load_order.remove(entry_id)
        self.recompute_ownership()
        self.reconcile_interceptor()

    def get_owner_entry_id(self, entity_id: str) -> str | None:
        """Return the config entry ID owning entity_id, or None if unmanaged."""
        return self._ownership.get(entity_id)

    def get_owner_manager(self, entity_id: str) -> DynamicLightingManager | None:
        """Return the owning manager for entity_id, or None if unmanaged."""
        owner_id = self._ownership.get(entity_id)
        return self._managers.get(owner_id) if owner_id else None

    def get_member_parent(
        self, entity_id: str
    ) -> tuple[DynamicLightingManager, str] | None:
        """Return (owner_manager, parent_group_id) if entity_id is a hardware-group child."""
        mapping = self._member_to_owner_group.get(entity_id)
        if mapping is None:
            return None
        entry_id, group_id = mapping
        manager = self._managers.get(entry_id)
        return (manager, group_id) if manager is not None else None

    def claim_scene_lights(
        self, session_key: str, entity_ids: list[str] | set[str] | tuple[str, ...]
    ) -> None:
        """Mark light entities as actively animated by a Dynamic Scene session."""
        claimed: set[str] = set(entity_ids)
        for manager in self._managers.values():
            for group_id, members in manager.resolved_targets.group_to_members.items():
                if group_id in claimed:
                    claimed.update(members)
                elif claimed & members:
                    claimed.add(group_id)
        if claimed:
            self._scene_owned_lights[session_key] = claimed
        else:
            self._scene_owned_lights.pop(session_key, None)

    def release_scene_lights(self, session_key: str) -> set[str]:
        """Release lights previously claimed by a Dynamic Scene session."""
        return self._scene_owned_lights.pop(session_key, set())

    def is_light_owned_by_dynamic_scene(self, entity_id: str) -> bool:
        """Return True while entity_id is actively animated by any Dynamic Scene."""
        return any(
            entity_id in light_set for light_set in self._scene_owned_lights.values()
        )

    def get_scene_owned_lights(self) -> frozenset[str]:
        """Return all light entity IDs currently owned by active Dynamic Scenes."""
        combined: set[str] = set()
        for light_set in self._scene_owned_lights.values():
            combined.update(light_set)
        return frozenset(combined)

    def recompute_ownership(self) -> None:
        """Recompute deterministic per-light ownership, member maps, and overlap warnings."""
        candidates: dict[str, list[tuple[int, int, str]]] = {}
        for order_idx, entry_id in enumerate(self._load_order):
            manager = self._managers.get(entry_id)
            if manager is None:
                continue
            resolved = manager.resolved_targets
            for entity_id in resolved.managed_lights:
                rank = resolved.specificity.get(entity_id, 0)
                candidates.setdefault(entity_id, []).append(
                    (rank, -order_idx, entry_id)
                )

        new_ownership: dict[str, str] = {}
        new_overlaps: dict[str, list[str]] = {}
        for entity_id, entries in candidates.items():
            entries.sort(reverse=True)
            winner_entry_id = entries[0][2]
            new_ownership[entity_id] = winner_entry_id
            if len(entries) > 1:
                entry_ids = [item[2] for item in entries]
                new_overlaps[entity_id] = entry_ids
                sig = (entity_id, tuple(entry_ids))
                if sig not in self._warned_overlaps:
                    self._warned_overlaps.add(sig)
                    winner_name = self._managers[winner_entry_id].profile_name
                    all_names = [self._managers[eid].profile_name for eid in entry_ids]
                    _LOGGER.warning(
                        "Light %s matches multiple Dynamic Lighting profiles (%s); "
                        "profile '%s' claims ownership to prevent conflicts",
                        entity_id,
                        ", ".join(all_names),
                        winner_name,
                    )

        # Build reverse map from hardware-group child entities to (owner_entry_id, group_id)
        new_member_map: dict[str, tuple[str, str]] = {}
        for entity_id, owner_entry_id in new_ownership.items():
            manager = self._managers.get(owner_entry_id)
            if manager is None:
                continue
            members = manager.resolved_targets.group_to_members.get(entity_id)
            if not members:
                continue
            for member_id in members:
                if member_id not in new_ownership:
                    new_member_map[member_id] = (owner_entry_id, entity_id)

        self._ownership = new_ownership
        self._overlaps = new_overlaps
        self._member_to_owner_group = new_member_map

    def register_own_context(self, context_id: str | None) -> None:
        """Record a context ID generated by Dynamic Lighting."""
        if not context_id:
            return
        now = time.monotonic()
        self._own_contexts[context_id] = now + OWN_CONTEXT_TTL_SECONDS
        if len(self._own_contexts) > MAX_OWN_CONTEXTS:
            expired = [cid for cid, exp in self._own_contexts.items() if exp <= now]
            for cid in expired:
                self._own_contexts.pop(cid, None)
            if len(self._own_contexts) > MAX_OWN_CONTEXTS:
                overflow = len(self._own_contexts) - MAX_OWN_CONTEXTS
                for cid in list(self._own_contexts.keys())[:overflow]:
                    self._own_contexts.pop(cid, None)

    def is_own_context(self, context: Context | None) -> bool:
        """Return True if context (or its parent_id) originated from Dynamic Lighting."""
        if context is None:
            return False
        now = time.monotonic()
        for candidate in (context.id, context.parent_id):
            if not candidate:
                continue
            expiry = self._own_contexts.get(candidate)
            if expiry is not None:
                if expiry > now:
                    return True
                self._own_contexts.pop(candidate, None)
        return False

    def reconcile_interceptor(self) -> None:
        """Install or restore the light service interceptor based on active profiles."""
        should_intercept = any(
            manager.config.intercept_turn_on for manager in self._managers.values()
        )
        if should_intercept and not self._intercept_installed:
            self._install_interceptor()
        elif not should_intercept and self._intercept_installed:
            self._uninstall_interceptor()

    def _install_interceptor(self) -> None:
        """Wrap light.turn_on and light.toggle safely with fallback protection."""
        try:
            services_map = getattr(self.hass.services, "_services", None)
            if not isinstance(services_map, dict):
                raise RuntimeError("ServiceRegistry._services is unavailable")
            light_services = services_map.get(LIGHT_DOMAIN)
            if not isinstance(light_services, dict):
                raise RuntimeError("Light domain services are not registered yet")
            turn_on_svc = light_services.get(SERVICE_TURN_ON)
            toggle_svc = light_services.get(SERVICE_TOGGLE)
            if turn_on_svc is None or toggle_svc is None:
                raise RuntimeError("light.turn_on or light.toggle service missing")

            self._original_turn_on = turn_on_svc
            self._original_toggle = toggle_svc

            self.hass.services.async_register(
                LIGHT_DOMAIN,
                SERVICE_TURN_ON,
                self._async_intercept_turn_on,
                schema=getattr(turn_on_svc, "schema", None),
                supports_response=getattr(turn_on_svc, "supports_response", None),
            )
            self.hass.services.async_register(
                LIGHT_DOMAIN,
                SERVICE_TOGGLE,
                self._async_intercept_toggle,
                schema=getattr(toggle_svc, "schema", None),
                supports_response=getattr(toggle_svc, "supports_response", None),
            )
            self._intercept_installed = True
            self._stop_unsub = self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STOP, self._handle_ha_stop
            )
            _LOGGER.debug(
                "Installed Dynamic Lighting zero-flash service interceptor"
            )
        except Exception as err:  # noqa: BLE001
            self._original_turn_on = None
            self._original_toggle = None
            self._intercept_installed = False
            if not self._intercept_fallback_warned:
                self._intercept_fallback_warned = True
                _LOGGER.warning(
                    "Unable to install light service interceptor (%s); "
                    "falling back to reactive state_changed adaptation",
                    err,
                )

    def _handle_ha_stop(self, _event: Event) -> None:
        """Restore original light services cleanly during Home Assistant shutdown."""
        self._stop_unsub = None
        self._uninstall_interceptor()

    def _uninstall_interceptor(self) -> None:
        """Restore the original light.turn_on and light.toggle Service objects."""
        if self._stop_unsub is not None:
            self._stop_unsub()
            self._stop_unsub = None

        if not self._intercept_installed:
            return

        try:
            services_map = getattr(self.hass.services, "_services", None)
            if isinstance(services_map, dict) and isinstance(
                services_map.get(LIGHT_DOMAIN), dict
            ):
                if self._original_turn_on is not None:
                    services_map[LIGHT_DOMAIN][SERVICE_TURN_ON] = self._original_turn_on
                if self._original_toggle is not None:
                    services_map[LIGHT_DOMAIN][SERVICE_TOGGLE] = self._original_toggle
        finally:
            self._original_turn_on = None
            self._original_toggle = None
            self._intercept_installed = False
            _LOGGER.debug("Restored original Home Assistant light services")

    async def async_invoke_original_service(
        self,
        original_service: Any,
        service_name: str,
        service_data: dict[str, Any],
        context: Context,
        *,
        already_validated: bool = False,
    ) -> Any:
        """Invoke a wrapped Home Assistant light service directly without recursion."""
        if original_service is None:
            return await self.hass.services.async_call(
                LIGHT_DOMAIN,
                service_name,
                service_data,
                blocking=True,
                context=context,
            )

        validated_data = dict(service_data)
        if not already_validated:
            orig_schema = getattr(original_service, "schema", None)
            if callable(orig_schema):
                validated_data = orig_schema(validated_data)

        new_call = ServiceCall(
            self.hass,
            LIGHT_DOMAIN,
            service_name,
            validated_data,
            context=context,
        )
        job = getattr(original_service, "job", None)
        if job is not None and hasattr(self.hass, "async_run_hass_job"):
            result = self.hass.async_run_hass_job(job, new_call)
            if asyncio.isfuture(result) or asyncio.iscoroutine(result):
                return await result
            return result
        target = getattr(job, "target", None) if job is not None else original_service
        if callable(target):
            result = target(new_call)
            if asyncio.iscoroutine(result) or asyncio.isfuture(result):
                return await result
            return result
        return None

    async def async_call_light_turn_on(
        self,
        entity_ids: list[str],
        service_data: dict[str, Any],
        *,
        context: Context | None = None,
    ) -> None:
        """Execute a light.turn_on command tagged with an integration context."""
        if not entity_ids:
            return
        ctx = context if context is not None else Context()
        self.register_own_context(ctx.id)

        payload = {
            key: value
            for key, value in service_data.items()
            if key not in TARGET_KEYS and key not in ("target", "params")
        }
        payload[ATTR_ENTITY_ID] = list(entity_ids)

        if self._intercept_installed and self._original_turn_on is not None:
            await self.async_invoke_original_service(
                self._original_turn_on,
                SERVICE_TURN_ON,
                payload,
                ctx,
                already_validated=False,
            )
        else:
            await self.hass.services.async_call(
                LIGHT_DOMAIN,
                SERVICE_TURN_ON,
                payload,
                blocking=True,
                context=ctx,
            )

    def _extract_call_lights(self, call: ServiceCall) -> list[str]:
        """Extract targeted light entity IDs, expanding software groups and suppressing redundant children."""
        lights = resolve_service_call_lights(self.hass, call.data)
        if not lights:
            try:
                from homeassistant.helpers import service as service_helpers

                extracted = service_helpers.async_extract_referenced_entity_ids(
                    self.hass, call, expand_group=False
                )
                combined = sorted(
                    eid
                    for eid in (extracted.referenced | extracted.indirectly_referenced)
                    if eid.startswith("light.")
                )
                lights, _ = expand_software_light_groups(
                    self.hass, combined, expand_dynamic_areas=False
                )
            except Exception:  # noqa: BLE001
                return []

        if not lights:
            return []

        # Suppress child lights whenever their owning managed hardware group is already in the same call
        targeted_set = set(lights)
        filtered: list[str] = []
        for entity_id in lights:
            parent_info = self.get_member_parent(entity_id)
            if parent_info is not None and parent_info[1] in targeted_set:
                continue
            filtered.append(entity_id)
        return filtered

    def _resolve_call_owner(
        self, entity_id: str
    ) -> DynamicLightingManager | None:
        """Return owning manager for a managed light or a single member of a managed hardware group."""
        owner = self.get_owner_manager(entity_id)
        if owner is not None:
            return owner
        parent_info = self.get_member_parent(entity_id)
        return parent_info[0] if parent_info is not None else None

    async def _async_intercept_turn_on(self, call: ServiceCall) -> Any:
        """Intercept incoming light.turn_on calls for zero-flash adaptation."""
        if self.is_own_context(call.context):
            return await self.async_invoke_original_service(
                self._original_turn_on,
                SERVICE_TURN_ON,
                dict(call.data),
                call.context,
                already_validated=True,
            )

        target_lights = self._extract_call_lights(call)
        _LOGGER.debug(
            "Intercepted light.turn_on: data=%s resolved_lights=%s",
            dict(call.data),
            target_lights,
        )
        if not target_lights:
            return await self.async_invoke_original_service(
                self._original_turn_on,
                SERVICE_TURN_ON,
                dict(call.data),
                call.context,
                already_validated=True,
            )

        passthrough: list[str] = []
        grouped: dict[str, list[str]] = {}
        for entity_id in target_lights:
            manager = self._resolve_call_owner(entity_id)
            if (
                manager is None
                or self.is_light_owned_by_dynamic_scene(entity_id)
                or not manager.config.intercept_turn_on
                or not manager.should_adapt_on_turn_on()
            ):
                passthrough.append(entity_id)
            else:
                grouped.setdefault(manager.entry_id, []).append(entity_id)

        if not grouped:
            return await self.async_invoke_original_service(
                self._original_turn_on,
                SERVICE_TURN_ON,
                dict(call.data),
                call.context,
                already_validated=True,
            )

        tasks: list[Any] = []
        if passthrough:
            passthrough_data = {
                key: value
                for key, value in call.data.items()
                if key not in TARGET_KEYS and key != "target"
            }
            passthrough_data[ATTR_ENTITY_ID] = passthrough
            tasks.append(
                self.async_invoke_original_service(
                    self._original_turn_on,
                    SERVICE_TURN_ON,
                    passthrough_data,
                    call.context,
                    already_validated=True,
                )
            )

        for entry_id, lights in grouped.items():
            manager = self._managers.get(entry_id)
            if manager is not None:
                tasks.append(
                    manager.async_handle_intercepted_turn_on(lights, call)
                )

        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for result in results:
                if isinstance(result, Exception):
                    _LOGGER.warning(
                        "Error during intercepted light.turn_on execution: %s",
                        result,
                    )
        return None

    async def _async_intercept_toggle(self, call: ServiceCall) -> Any:
        """Intercept incoming light.toggle calls cleanly without turn-on/off races."""
        if self.is_own_context(call.context):
            return await self.async_invoke_original_service(
                self._original_toggle,
                SERVICE_TOGGLE,
                dict(call.data),
                call.context,
                already_validated=True,
            )

        target_lights = self._extract_call_lights(call)
        _LOGGER.debug(
            "Intercepted light.toggle: data=%s resolved_lights=%s",
            dict(call.data),
            target_lights,
        )
        if not target_lights:
            return await self.async_invoke_original_service(
                self._original_toggle,
                SERVICE_TOGGLE,
                dict(call.data),
                call.context,
                already_validated=True,
            )

        passthrough_toggle: list[str] = []
        managed_turn_off: list[str] = []
        grouped_turn_on: dict[str, list[str]] = {}

        for entity_id in target_lights:
            manager = self._resolve_call_owner(entity_id)
            if (
                manager is None
                or self.is_light_owned_by_dynamic_scene(entity_id)
                or not manager.config.intercept_turn_on
                or not manager.should_adapt_on_turn_on()
            ):
                passthrough_toggle.append(entity_id)
                continue
            state = self.hass.states.get(entity_id)
            if state is not None and state.state == "on":
                managed_turn_off.append(entity_id)
            else:
                grouped_turn_on.setdefault(manager.entry_id, []).append(entity_id)

        if not grouped_turn_on and not managed_turn_off:
            return await self.async_invoke_original_service(
                self._original_toggle,
                SERVICE_TOGGLE,
                dict(call.data),
                call.context,
                already_validated=True,
            )

        tasks: list[Any] = []
        if passthrough_toggle:
            passthrough_data = {
                key: value
                for key, value in call.data.items()
                if key not in TARGET_KEYS and key != "target"
            }
            passthrough_data[ATTR_ENTITY_ID] = passthrough_toggle
            tasks.append(
                self.async_invoke_original_service(
                    self._original_toggle,
                    SERVICE_TOGGLE,
                    passthrough_data,
                    call.context,
                    already_validated=True,
                )
            )

        if managed_turn_off:
            off_data: dict[str, Any] = {ATTR_ENTITY_ID: managed_turn_off}
            nested_params = call.data.get("params")
            transition_val = (
                nested_params.get("transition")
                if isinstance(nested_params, dict) and "transition" in nested_params
                else call.data.get("transition")
            )
            if transition_val is not None:
                off_data["transition"] = transition_val
            tasks.append(
                self.hass.services.async_call(
                    LIGHT_DOMAIN,
                    SERVICE_TURN_OFF,
                    off_data,
                    blocking=True,
                    context=call.context,
                )
            )

        for entry_id, lights in grouped_turn_on.items():
            manager = self._managers.get(entry_id)
            if manager is not None:
                tasks.append(
                    manager.async_handle_intercepted_turn_on(lights, call)
                )

        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for result in results:
                if isinstance(result, Exception):
                    _LOGGER.warning(
                        "Error during intercepted light.toggle execution: %s",
                        result,
                    )
        return None


def get_hub(hass: HomeAssistant) -> DynamicLightingHub:
    """Get or create the singleton DynamicLightingHub stored on hass.data."""
    hub: DynamicLightingHub | None = hass.data.get(DOMAIN)
    if hub is None:
        hub = DynamicLightingHub(hass)
        hass.data[DOMAIN] = hub
    return hub
