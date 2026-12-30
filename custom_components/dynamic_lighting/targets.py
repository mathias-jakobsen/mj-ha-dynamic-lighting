"""Target resolution, smart hardware vs. software group handling, and specificity ranking."""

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

GROUP_KIND_HARDWARE = "hardware"
GROUP_KIND_SOFTWARE = "software"

GROUP_MEMBER_ATTRIBUTES = (
    "group_entities",
    "entity_id",
    "entity_ids",
    "lights",
    "members",
)


@dataclass(frozen=True, slots=True)
class ResolvedTargets:
    """Cached resolved light sets and hardware group mappings for a profile."""

    managed_lights: tuple[str, ...]
    specificity: dict[str, int]
    split_lights: frozenset[str]
    no_transition_lights: frozenset[str]
    sleep_excluded_lights: frozenset[str]
    hardware_groups: frozenset[str] = frozenset()
    group_to_members: dict[str, frozenset[str]] = None  # type: ignore[assignment]
    member_to_group: dict[str, str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.group_to_members is None:
            object.__setattr__(self, "group_to_members", {})
        if self.member_to_group is None:
            object.__setattr__(self, "member_to_group", {})


def _iter_devices(dev_reg: Any) -> list[Any]:
    """Iterate DeviceRegistry entries without triggering HA 2026.12 mapping deprecations."""
    raw_devices = getattr(dev_reg, "devices", ())
    device_iter = raw_devices.values() if isinstance(raw_devices, dict) else raw_devices
    result: list[Any] = []
    for device in device_iter:
        if isinstance(device, str):
            device = dev_reg.async_get(device)
            if device is None:
                continue
        result.append(device)
    return result


def _iter_entities(ent_reg: Any) -> list[Any]:
    """Iterate EntityRegistry entries cleanly across HA versions and test stubs."""
    raw_entities = getattr(ent_reg, "entities", ())
    ent_iter = raw_entities.values() if isinstance(raw_entities, dict) else raw_entities.values()
    return list(ent_iter)


def _extract_member_light_ids(attrs: Mapping[str, Any], keys: tuple[str, ...]) -> list[str]:
    """Extract valid light.* entity IDs from candidate group state attributes."""
    members: list[str] = []
    seen: set[str] = set()
    for attr_name in keys:
        raw = attrs.get(attr_name)
        if isinstance(raw, (list, tuple, set)):
            for item in raw:
                if isinstance(item, str) and item.startswith("light.") and item not in seen:
                    seen.add(item)
                    members.append(item)
    return members


def is_dynamic_areas_group(
    hass: HomeAssistant,
    entity_id: str,
    *,
    ent_reg: Any | None = None,
) -> bool:
    """Return True if entity_id is a Dynamic Areas synthetic smart light group."""
    if not entity_id.startswith("light."):
        return False
    ent_registry = ent_reg if ent_reg is not None else er.async_get(hass)
    reg_entry = ent_registry.async_get(entity_id)
    platform = getattr(reg_entry, "platform", None) if reg_entry is not None else None
    if platform == "dynamic_areas":
        return True
    state = hass.states.get(entity_id)
    attrs: Mapping[str, Any] = state.attributes if state is not None else {}
    return bool(attrs.get("is_dynamic_areas_group"))


def classify_light_group(
    hass: HomeAssistant,
    entity_id: str,
    *,
    ent_reg: Any | None = None,
    dev_reg: Any | None = None,
) -> tuple[str | None, list[str]]:
    """Classify a light entity as hardware multicast group, software HA group, or single light.

    Returns (group_kind, member_entity_ids) where group_kind is
    GROUP_KIND_HARDWARE, GROUP_KIND_SOFTWARE, or None.
    """
    if not entity_id.startswith("light."):
        return (None, [])

    ent_registry = ent_reg if ent_reg is not None else er.async_get(hass)
    dev_registry = dev_reg if dev_reg is not None else dr.async_get(hass)
    reg_entry = ent_registry.async_get(entity_id)
    platform = getattr(reg_entry, "platform", None) if reg_entry is not None else None

    state = hass.states.get(entity_id)
    attrs: Mapping[str, Any] = state.attributes if state is not None else {}

    # 1. Home Assistant software Light Group or Dynamic Areas smart light group -> always expand
    if platform in ("group", "dynamic_areas") or attrs.get("is_dynamic_areas_group"):
        members = _extract_member_light_ids(attrs, ("entity_id", "entity_ids"))
        return (GROUP_KIND_SOFTWARE, members)

    # 2. ZHA Zigbee multicast group
    zha_members = _extract_member_light_ids(attrs, ("group_entities",))
    if platform == "zha" and zha_members:
        return (GROUP_KIND_HARDWARE, zha_members)
    if zha_members:
        return (GROUP_KIND_HARDWARE, zha_members)

    # 3. Philips Hue room / zone multicast group
    if platform == "hue" or attrs.get("is_hue_group"):
        if attrs.get("is_hue_group"):
            members = _extract_member_light_ids(attrs, ("entity_id", "lights", "members"))
            return (GROUP_KIND_HARDWARE, members)

    # 4. deCONZ multicast group
    if platform == "deconz" or attrs.get("is_deconz_group"):
        if attrs.get("is_deconz_group"):
            members = _extract_member_light_ids(attrs, ("entity_id", "lights", "members"))
            return (GROUP_KIND_HARDWARE, members)

    # 5. Zigbee2MQTT / MQTT multicast group
    if platform == "mqtt" or attrs.get("is_zigbee2mqtt_group"):
        is_z2m_group = bool(attrs.get("is_zigbee2mqtt_group"))
        if not is_z2m_group and reg_entry is not None and reg_entry.device_id:
            device = dev_registry.async_get(reg_entry.device_id)
            if device is not None and str(getattr(device, "model", "")).lower() == "group":
                is_z2m_group = True
        if is_z2m_group:
            members = _extract_member_light_ids(attrs, ("entity_id", "entity_ids", "members"))
            return (GROUP_KIND_HARDWARE, members)

    # 6. Fallback for state-only HA Light Group in unit tests (no registry platform set)
    if platform is None:
        generic_members = _extract_member_light_ids(attrs, ("entity_id", "entity_ids"))
        if generic_members:
            return (GROUP_KIND_SOFTWARE, generic_members)

    return (None, [])


def expand_software_light_groups(
    hass: HomeAssistant,
    entity_ids: list[str],
    *,
    ranks: dict[str, int] | None = None,
    expand_dynamic_areas: bool = True,
) -> tuple[list[str], dict[str, int]]:
    """Recursively expand Home Assistant software light groups into underlying lights."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    out_ranks: dict[str, int] = {}
    ordered: list[str] = []
    seen_out: set[str] = set()

    def _expand_one(entity_id: str, rank: int, visited: set[str]) -> None:
        if entity_id in visited:
            return
        visited.add(entity_id)
        is_dynamic_areas = is_dynamic_areas_group(hass, entity_id, ent_reg=ent_reg)
        if is_dynamic_areas and not expand_dynamic_areas:
            prev_rank = out_ranks.get(entity_id, 0)
            if rank > prev_rank:
                out_ranks[entity_id] = rank
            if entity_id not in seen_out:
                seen_out.add(entity_id)
                ordered.append(entity_id)
            return
        kind, members = classify_light_group(
            hass, entity_id, ent_reg=ent_reg, dev_reg=dev_reg
        )
        if kind == GROUP_KIND_SOFTWARE:
            if members:
                for member in members:
                    _expand_one(member, rank, visited)
                return
            if is_dynamic_areas:
                # Never treat an empty or not-yet-populated Dynamic Areas group as a concrete bulb
                return
        prev_rank = out_ranks.get(entity_id, 0)
        if rank > prev_rank:
            out_ranks[entity_id] = rank
        if entity_id not in seen_out:
            seen_out.add(entity_id)
            ordered.append(entity_id)

    for entity_id in entity_ids:
        base_rank = ranks.get(entity_id, RANK_ENTITY) if ranks is not None else RANK_ENTITY
        _expand_one(entity_id, base_rank, set())

    return (ordered, out_ranks)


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
    """Expand software groups and remove child entities covered by present hardware groups."""
    expanded, _ = expand_software_light_groups(hass, entity_ids)
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)

    child_ids: set[str] = set()
    for entity_id in expanded:
        kind, members = classify_light_group(
            hass, entity_id, ent_reg=ent_reg, dev_reg=dev_reg
        )
        if kind == GROUP_KIND_HARDWARE and members:
            child_ids.update(members)

    seen: set[str] = set()
    deduped: list[str] = []
    for entity_id in expanded:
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
    for device in _iter_devices(dev_reg):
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
        for entry in _iter_entities(ent_reg):
            entity_id = entry.entity_id
            if not entity_id.startswith("light."):
                continue
            if entry.disabled_by is not None:
                continue
            if exclude_hidden and entry.hidden_by is not None:
                continue
            if getattr(entry, "platform", None) == "dynamic_areas":
                # Synthetic Dynamic Areas smart light groups are skipped in area/floor/label scans
                # because their underlying concrete lights are already matched directly.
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
        ordered, ranks = expand_software_light_groups(hass, ordered, ranks=ranks)
        ordered = sorted(ranks.keys())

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
                        st.entity_id
                        for st in hass.states.async_all("light")
                        if not is_dynamic_areas_group(hass, st.entity_id)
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
    # Keep Dynamic Areas smart light groups unexpanded on outer light.turn_on / light.toggle
    # interception so Dynamic Areas can apply active-only filtering before issuing inner turn_on calls.
    expanded, _ = expand_software_light_groups(
        hass, entities, expand_dynamic_areas=False
    )
    return expanded


def resolve_scene_target(
    hass: HomeAssistant,
    raw_target: Any,
    *,
    exclude_hidden: bool = False,
) -> list[str]:
    """Resolve a TargetSelector mapping to concrete scene.* entity IDs."""
    target = normalize_target_dict(raw_target)
    if not has_target_criteria(target):
        return []

    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    area_reg = ar.async_get(hass)

    matched: set[str] = set()

    def _record(entity_id: str) -> None:
        if not entity_id.startswith("scene."):
            return
        if exclude_hidden:
            reg_entry = ent_reg.async_get(entity_id)
            if reg_entry is not None and (
                reg_entry.hidden_by is not None or reg_entry.disabled_by is not None
            ):
                return
        matched.add(entity_id)

    for entity_id in target["entity_id"]:
        _record(entity_id)

    target_device_set = set(target["device_id"])
    target_area_set = set(target["area_id"])
    target_floor_set = set(target["floor_id"])
    target_label_set = set(target["label_id"])

    if not (
        target_device_set or target_area_set or target_floor_set or target_label_set
    ):
        return sorted(matched)

    area_ids_by_floor: dict[str, set[str]] = {}
    area_ids_by_label: dict[str, set[str]] = {}
    for area in area_reg.async_list_areas():
        floor_id = getattr(area, "floor_id", None)
        if floor_id:
            area_ids_by_floor.setdefault(floor_id, set()).add(area.id)
        for label in getattr(area, "labels", ()) or ():
            area_ids_by_label.setdefault(label, set()).add(area.id)

    devices_by_label: dict[str, set[str]] = {}
    device_area_map: dict[str, str | None] = {}
    for device in _iter_devices(dev_reg):
        device_area_map[device.id] = device.area_id
        for label in getattr(device, "labels", ()) or ():
            devices_by_label.setdefault(label, set()).add(device.id)

    floor_area_set: set[str] = set()
    for floor_id in target_floor_set:
        floor_area_set.update(area_ids_by_floor.get(floor_id, ()))

    label_area_set: set[str] = set()
    label_device_set: set[str] = set()
    for label_id in target_label_set:
        label_area_set.update(area_ids_by_label.get(label_id, ()))
        label_device_set.update(devices_by_label.get(label_id, ()))

    for entry in _iter_entities(ent_reg):
        entity_id = entry.entity_id
        if not entity_id.startswith("scene."):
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

        if (
            (entry_device_id and entry_device_id in target_device_set)
            or (effective_area_id and effective_area_id in target_area_set)
            or (effective_area_id and effective_area_id in floor_area_set)
            or (entry_labels & target_label_set)
            or (entry_device_id and entry_device_id in label_device_set)
            or (effective_area_id and effective_area_id in label_area_set)
        ):
            matched.add(entity_id)

    return sorted(matched)


def resolve_service_call_scenes(
    hass: HomeAssistant,
    service_data: Mapping[str, Any],
) -> list[str]:
    """Expand scene.* entity IDs referenced by an incoming scene.turn_on service call."""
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
                if cleaned and cleaned != "all":
                    combined.append(cleaned)
            elif isinstance(val, (list, tuple, set)):
                for item in val:
                    if isinstance(item, str) and item.strip():
                        combined.append(item.strip())
        if combined:
            raw_target[key] = combined

    return resolve_scene_target(hass, raw_target, exclude_hidden=False)


def _discover_hardware_groups(
    hass: HomeAssistant,
    *,
    exclude_hidden: bool,
) -> dict[str, list[str]]:
    """Discover all active hardware multicast light groups and their member light lists."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    candidate_ids: set[str] = {
        st.entity_id for st in hass.states.async_all("light")
    }
    for entry in _iter_entities(ent_reg):
        if entry.entity_id.startswith("light."):
            candidate_ids.add(entry.entity_id)

    hw_groups: dict[str, list[str]] = {}
    for entity_id in sorted(candidate_ids):
        reg_entry = ent_reg.async_get(entity_id)
        if reg_entry is not None:
            if reg_entry.disabled_by is not None:
                continue
            if exclude_hidden and reg_entry.hidden_by is not None:
                continue
        kind, members = classify_light_group(
            hass, entity_id, ent_reg=ent_reg, dev_reg=dev_reg
        )
        if kind == GROUP_KIND_HARDWARE:
            hw_groups[entity_id] = members
    return hw_groups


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
    """Resolve managed lights with software-group expansion and hardware-group optimization."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)

    # 1. Resolve target lights (software HA light groups are expanded automatically)
    raw_managed_list, ranks = resolve_light_target_with_ranks(
        hass,
        target,
        exclude_hidden=exclude_hidden,
        prefer_groups=True,
    )

    # 2. Resolve exclusions and hardware-quirk sets (expand software groups so quirks apply to members)
    excluded_list, _ = resolve_light_target_with_ranks(
        hass,
        exclude_target,
        exclude_hidden=False,
        prefer_groups=True,
    )
    excluded_set = set(excluded_list)

    split_raw, _ = resolve_light_target_with_ranks(
        hass, split_target, exclude_hidden=False, prefer_groups=True
    )
    no_transition_raw, _ = resolve_light_target_with_ranks(
        hass, no_transition_target, exclude_hidden=False, prefer_groups=True
    )
    sleep_excluded_raw, _ = resolve_light_target_with_ranks(
        hass, sleep_exclude_target, exclude_hidden=False, prefer_groups=True
    )

    split_set = set(split_raw)
    no_transition_set = set(no_transition_raw)
    sleep_excluded_set = set(sleep_excluded_raw)

    # 3. Apply explicit exclusions; if a hardware group has an excluded member, unpack it to remaining members
    working_ranks: dict[str, int] = {}
    for entity_id in raw_managed_list:
        if entity_id in excluded_set:
            continue
        rank = ranks[entity_id]
        kind, members = classify_light_group(
            hass, entity_id, ent_reg=ent_reg, dev_reg=dev_reg
        )
        if kind == GROUP_KIND_HARDWARE and members and (set(members) & excluded_set):
            for member in members:
                if member not in excluded_set:
                    working_ranks[member] = max(working_ranks.get(member, 0), rank)
            continue
        working_ranks[entity_id] = max(working_ranks.get(entity_id, 0), rank)

    # 4. Deduplicate child members already covered by a selected hardware multicast group
    hw_groups_all = _discover_hardware_groups(hass, exclude_hidden=exclude_hidden)
    selected_hw_children: set[str] = set()
    for entity_id in list(working_ranks.keys()):
        members = hw_groups_all.get(entity_id, [])
        if members:
            selected_hw_children.update(members)
            # Propagate uniform member quirks to the hardware group if not already flagged
            if all(m in split_set for m in members):
                split_set.add(entity_id)
            if all(m in no_transition_set for m in members):
                no_transition_set.add(entity_id)
            if all(m in sleep_excluded_set for m in members):
                sleep_excluded_set.add(entity_id)

    for child_id in selected_hw_children:
        working_ranks.pop(child_id, None)

    # 5. Auto-promote complete hardware multicast groups when ALL members match cleanly with identical quirks
    for group_id, members in hw_groups_all.items():
        if len(members) < 2 or group_id in working_ranks or group_id in excluded_set:
            continue
        member_set = set(members)
        if member_set & excluded_set:
            continue
        if not member_set.issubset(working_ranks.keys()):
            continue

        # Require identical quirk membership across all group members to prevent broken partial quirks
        quirk_sigs = {
            (m in split_set, m in no_transition_set, m in sleep_excluded_set)
            for m in members
        }
        if len(quirk_sigs) != 1:
            continue

        is_split, is_no_tr, is_sleep_excl = next(iter(quirk_sigs))
        promoted_rank = max(working_ranks[m] for m in members)
        for member in members:
            working_ranks.pop(member, None)
        working_ranks[group_id] = promoted_rank
        if is_split:
            split_set.add(group_id)
        if is_no_tr:
            no_transition_set.add(group_id)
        if is_sleep_excl:
            sleep_excluded_set.add(group_id)

    managed_filtered = sorted(working_ranks.keys())
    managed_set = set(managed_filtered)

    # 6. Build hardware group -> members and member -> parent group reverse maps
    hardware_groups: set[str] = set()
    group_to_members: dict[str, frozenset[str]] = {}
    member_to_group: dict[str, str] = {}
    for entity_id in managed_filtered:
        if entity_id in hw_groups_all:
            hardware_groups.add(entity_id)
            members = hw_groups_all[entity_id]
            if members:
                group_to_members[entity_id] = frozenset(members)
                for member in members:
                    member_to_group[member] = entity_id

    # Keep quirk sets scoped to managed lights AND their concrete hardware-group members
    # (needed when a hardware group temporarily falls back to individual siblings)
    relevant_entities = managed_set | set(member_to_group.keys())

    return ResolvedTargets(
        managed_lights=tuple(managed_filtered),
        specificity={eid: working_ranks[eid] for eid in managed_filtered},
        split_lights=frozenset(eid for eid in split_set if eid in relevant_entities),
        no_transition_lights=frozenset(
            eid for eid in no_transition_set if eid in relevant_entities
        ),
        sleep_excluded_lights=frozenset(
            eid for eid in sleep_excluded_set if eid in relevant_entities
        ),
        hardware_groups=frozenset(hardware_groups),
        group_to_members=group_to_members,
        member_to_group=member_to_group,
    )
