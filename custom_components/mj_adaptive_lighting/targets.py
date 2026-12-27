"""Target resolution, light group deduplication, and specificity ranking."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)

TARGET_KEYS = ("entity_id", "device_id", "area_id", "floor_id", "label_id")

# Specificity rank used when two profiles overlap on a light entity
RANK_ENTITY = 5
RANK_DEVICE = 4
RANK_AREA = 3
RANK_FLOOR = 2
RANK_LABEL = 1

GROUP_MEMBER_ATTRIBUTES = (
    "entity_id",
    "entity_ids",
    "group_entities",
    "lights",
    "members",
)


@dataclass(frozen=True, slots=True)
class ResolvedTargets:
    """Cached resolved light sets for an adaptive lighting profile."""

    managed_lights: tuple[str, ...]
    specificity: dict[str, int]
    split_lights: frozenset[str]
    no_transition_lights: frozenset[str]
    sleep_excluded_lights: frozenset[str]


def normalize_target_dict(raw_target: Any) -> dict[str, list[str]]:
    """Normalize a Home Assistant TargetSelector mapping into clean string lists."""
    normalized: dict[str, list[str]] = {key: [] for key in TARGET_KEYS}
    if not isinstance(raw_target, Mapping):
        return normalized
    for key in TARGET_KEYS:
        value = raw_target.get(key)
        items: list[str] = []
        if isinstance(value, str):
            cleaned = value.strip()
            if cleaned and cleaned != "all":
                items.append(cleaned)
        elif isinstance(value, (list, tuple, set)):
            for item in value:
                if isinstance(item, str):
                    cleaned = item.strip()
                    if cleaned and cleaned != "all":
                        items.append(cleaned)
        normalized[key] = items
    return normalized


def has_target_criteria(target: Mapping[str, list[str]]) -> bool:
    """Return True if a normalized target mapping specifies at least one criterion."""
    return any(bool(target.get(key)) for key in TARGET_KEYS)


def deduplicate_light_groups(hass: HomeAssistant, entity_ids: list[str]) -> list[str]:
    """Remove child member entities whenever their parent light group is present."""
    child_ids: set[str] = set()
    for entity_id in entity_ids:
        if not entity_id.startswith("light."):
            continue
        state = hass.states.get(entity_id)
        if state is None:
            continue
        for attr_name in GROUP_MEMBER_ATTRIBUTES:
            members = state.attributes.get(attr_name)
            if isinstance(members, (list, tuple, set)):
                for member in members:
                    if isinstance(member, str):
                        child_ids.add(member)

    seen: set[str] = set()
    deduped: list[str] = []
    for entity_id in entity_ids:
        if entity_id in child_ids or entity_id in seen:
            continue
        seen.add(entity_id)
        deduped.append(entity_id)
    return deduped


def resolve_light_target_with_ranks(
    hass: HomeAssistant,
    raw_target: Any,
    *,
    exclude_hidden: bool = False,
    prefer_groups: bool = True,
) -> tuple[list[str], dict[str, int]]:
    """Resolve a TargetSelector mapping to light entity IDs and per-entity specificity ranks."""
    target = normalize_target_dict(raw_target)
    if not has_target_criteria(target):
        return ([], {})

    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    area_reg = ar.async_get(hass)

    ranks: dict[str, int] = {}

    def _record(entity_id: str, rank: int) -> None:
        if not entity_id.startswith("light."):
            return
        if exclude_hidden:
            reg_entry = ent_reg.async_get(entity_id)
            if reg_entry is not None:
                if reg_entry.hidden_by is not None or reg_entry.disabled_by is not None:
                    return
        prev = ranks.get(entity_id, 0)
        if rank > prev:
            ranks[entity_id] = rank

    # Pre-index areas by floor and label, and devices by area and label
    area_ids_by_floor: dict[str, set[str]] = {}
    area_ids_by_label: dict[str, set[str]] = {}
    for area in area_reg.async_list_areas():
        floor_id = getattr(area, "floor_id", None)
        if floor_id:
            area_ids_by_floor.setdefault(floor_id, set()).add(area.id)
        for label in getattr(area, "labels", ()) or ():
            area_ids_by_label.setdefault(label, set()).add(area.id)

    devices_by_area: dict[str, set[str]] = {}
    devices_by_label: dict[str, set[str]] = {}
    device_area_map: dict[str, str | None] = {}
    device_iter = (
        dev_reg.devices.values()
        if isinstance(dev_reg.devices, dict)
        else dev_reg.devices
    )
    for device in device_iter:
        if isinstance(device, str):
            device = dev_reg.async_get(device)
            if device is None:
                continue
        device_area_map[device.id] = device.area_id
        if device.area_id:
            devices_by_area.setdefault(device.area_id, set()).add(device.id)
        for label in getattr(device, "labels", ()) or ():
            devices_by_label.setdefault(label, set()).add(device.id)

    target_entity_set = set(target["entity_id"])
    target_device_set = set(target["device_id"])
    target_area_set = set(target["area_id"])
    target_floor_set = set(target["floor_id"])
    target_label_set = set(target["label_id"])

    floor_area_set: set[str] = set()
    for floor_id in target_floor_set:
        floor_area_set.update(area_ids_by_floor.get(floor_id, ()))

    label_area_set: set[str] = set()
    label_device_set: set[str] = set()
    for label_id in target_label_set:
        label_area_set.update(area_ids_by_label.get(label_id, ()))
        label_device_set.update(devices_by_label.get(label_id, ()))

    # 1. Explicit entities (includes non-registry/template entities present in hass.states)
    for entity_id in target_entity_set:
        _record(entity_id, RANK_ENTITY)

    # 2. Registry-backed lights for device, area, floor, and label criteria
    if (
        target_device_set
        or target_area_set
        or floor_area_set
        or target_label_set
    ):
        for entry in ent_reg.entities.values():
            entity_id = entry.entity_id
            if not entity_id.startswith("light."):
                continue
            if entry.disabled_by is not None:
                continue
            if exclude_hidden and entry.hidden_by is not None:
                continue

            entry_device_id = entry.device_id
            effective_area_id = entry.area_id or (
                device_area_map.get(entry_device_id) if entry_device_id else None
            )
            entry_labels = set(getattr(entry, "labels", ()) or ())

            if entry_device_id and entry_device_id in target_device_set:
                _record(entity_id, RANK_DEVICE)
            if effective_area_id and effective_area_id in target_area_set:
                _record(entity_id, RANK_AREA)
            if effective_area_id and effective_area_id in floor_area_set:
                _record(entity_id, RANK_FLOOR)
            if (
                (entry_labels & target_label_set)
                or (entry_device_id and entry_device_id in label_device_set)
                or (effective_area_id and effective_area_id in label_area_set)
            ):
                _record(entity_id, RANK_LABEL)

    ordered = sorted(ranks.keys())
    if prefer_groups:
        ordered = deduplicate_light_groups(hass, ordered)
        ranks = {eid: ranks[eid] for eid in ordered}

    return (ordered, ranks)


def resolve_service_call_lights(
    hass: HomeAssistant,
    service_data: Mapping[str, Any],
) -> list[str]:
    """Expand light entities referenced by an incoming light.turn_on or light.toggle call."""
    raw_target: dict[str, Any] = {}
    nested_target = service_data.get("target")
    for key in TARGET_KEYS:
        combined: list[str] = []
        for source in (service_data, nested_target):
            if not isinstance(source, Mapping):
                continue
            val = source.get(key)
            if isinstance(val, str):
                cleaned = val.strip()
                if cleaned == "all" and key == "entity_id":
                    return sorted(
                        st.entity_id for st in hass.states.async_all("light")
                    )
                if cleaned:
                    combined.append(cleaned)
            elif isinstance(val, (list, tuple, set)):
                for item in val:
                    if isinstance(item, str) and item.strip():
                        combined.append(item.strip())
        if combined:
            raw_target[key] = combined

    entities, _ = resolve_light_target_with_ranks(
        hass,
        raw_target,
        exclude_hidden=False,
        prefer_groups=False,
    )
    return entities


def resolve_profile_targets(
    hass: HomeAssistant,
    *,
    target: Any,
    exclude_target: Any,
    exclude_hidden: bool,
    split_target: Any,
    no_transition_target: Any,
    sleep_exclude_target: Any,
) -> ResolvedTargets:
    """Resolve all target sets for an adaptive lighting profile."""
    managed_list, ranks = resolve_light_target_with_ranks(
        hass,
        target,
        exclude_hidden=exclude_hidden,
        prefer_groups=True,
    )
    excluded_list, _ = resolve_light_target_with_ranks(
        hass,
        exclude_target,
        exclude_hidden=False,
        prefer_groups=False,
    )
    excluded_set = set(excluded_list)
    managed_filtered = [eid for eid in managed_list if eid not in excluded_set]
    managed_set = set(managed_filtered)
    filtered_ranks = {eid: ranks[eid] for eid in managed_filtered}

    split_list, _ = resolve_light_target_with_ranks(
        hass,
        split_target,
        exclude_hidden=False,
        prefer_groups=False,
    )
    no_transition_list, _ = resolve_light_target_with_ranks(
        hass,
        no_transition_target,
        exclude_hidden=False,
        prefer_groups=False,
    )
    sleep_excluded_list, _ = resolve_light_target_with_ranks(
        hass,
        sleep_exclude_target,
        exclude_hidden=False,
        prefer_groups=False,
    )

    return ResolvedTargets(
        managed_lights=tuple(managed_filtered),
        specificity=filtered_ranks,
        split_lights=frozenset(eid for eid in split_list if eid in managed_set),
        no_transition_lights=frozenset(
            eid for eid in no_transition_list if eid in managed_set
        ),
        sleep_excluded_lights=frozenset(
            eid for eid in sleep_excluded_list if eid in managed_set
        ),
    )
