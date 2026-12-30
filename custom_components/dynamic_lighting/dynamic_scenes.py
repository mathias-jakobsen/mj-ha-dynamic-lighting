"""Dynamic scene animation math engine and per-subentry runtime controller."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import logging
import math
import time
from typing import TYPE_CHECKING, Any

from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Event, HomeAssistant, State, callback

from .const import (
    CONF_NAME,
    CONF_SCENE_ADJUST_BRIGHTNESS,
    CONF_SCENE_ADJUST_COLOR,
    CONF_SCENE_ANIMATION_MODE,
    CONF_SCENE_BRIGHTNESS_TOLERANCE_PCT,
    CONF_SCENE_BRIGHTNESS_VARIATION,
    CONF_SCENE_DIRECTION,
    CONF_SCENE_EXCLUDE_TARGET,
    CONF_SCENE_HUE_TOLERANCE,
    CONF_SCENE_HUE_VARIATION,
    CONF_SCENE_KELVIN_TOLERANCE,
    CONF_SCENE_KELVIN_VARIATION,
    CONF_SCENE_LIGHT_STEP_DELAY_MS,
    CONF_SCENE_MANUAL_OVERRIDE_DETECTION,
    CONF_SCENE_MANUAL_OVERRIDE_POLICY,
    CONF_SCENE_MAX_BRIGHTNESS_PCT,
    CONF_SCENE_MIN_BRIGHTNESS_PCT,
    CONF_SCENE_SATURATION_TOLERANCE,
    CONF_SCENE_SATURATION_VARIATION,
    CONF_SCENE_SETTLE_DELAY_SECONDS,
    CONF_SCENE_SOFTWARE_TRANSITION_ENABLE,
    CONF_SCENE_SOFTWARE_TRANSITION_STEPS,
    CONF_SCENE_STEP_INTERVAL_SECONDS,
    CONF_SCENE_TARGET,
    CONF_SCENE_TRANSITION_SECONDS,
    DEFAULT_SCENE_ADJUST_BRIGHTNESS,
    DEFAULT_SCENE_ADJUST_COLOR,
    DEFAULT_SCENE_ANIMATION_MODE,
    DEFAULT_SCENE_BRIGHTNESS_TOLERANCE_PCT,
    DEFAULT_SCENE_BRIGHTNESS_VARIATION,
    DEFAULT_SCENE_DIRECTION,
    DEFAULT_SCENE_HUE_TOLERANCE,
    DEFAULT_SCENE_HUE_VARIATION,
    DEFAULT_SCENE_KELVIN_TOLERANCE,
    DEFAULT_SCENE_KELVIN_VARIATION,
    DEFAULT_SCENE_LIGHT_STEP_DELAY_MS,
    DEFAULT_SCENE_MANUAL_OVERRIDE_DETECTION,
    DEFAULT_SCENE_MANUAL_OVERRIDE_POLICY,
    DEFAULT_SCENE_MAX_BRIGHTNESS_PCT,
    DEFAULT_SCENE_MIN_BRIGHTNESS_PCT,
    DEFAULT_SCENE_NAME,
    DEFAULT_SCENE_SATURATION_TOLERANCE,
    DEFAULT_SCENE_SATURATION_VARIATION,
    DEFAULT_SCENE_SETTLE_DELAY_SECONDS,
    DEFAULT_SCENE_SOFTWARE_TRANSITION_ENABLE,
    DEFAULT_SCENE_SOFTWARE_TRANSITION_STEPS,
    DEFAULT_SCENE_STEP_INTERVAL_SECONDS,
    DEFAULT_SCENE_TRANSITION_SECONDS,
    RGB_COLOR_MODES,
    SCENE_DIRECTION_PING_PONG,
    SCENE_DIRECTION_REVERSE,
    SCENE_MODE_EMBER_FLICKER,
    SCENE_MODE_ORGANIC_DRIFT,
    SCENE_MODE_PALETTE_ROTATION,
    SCENE_MODE_PALETTE_SHUFFLE,
    SCENE_MODE_PHASE_WAVE,
    SCENE_OVERRIDE_STOP_SCENE,
)
from .targets import (
    deduplicate_light_groups,
    normalize_target_dict,
    resolve_light_target_with_ranks,
    resolve_scene_target,
    resolve_service_call_scenes,
)

if TYPE_CHECKING:
    from .manager import DynamicLightingManager

_LOGGER = logging.getLogger(__name__)

LIGHT_FEATURE_TRANSITION_BIT = 32
LOW_SATURATION_HUE_DRIFT_CUTOFF = 12.0


@dataclass(frozen=True, slots=True)
class DynamicSceneConfig:
    """Immutable configuration for a single Dynamic Scene subentry."""

    name: str = DEFAULT_SCENE_NAME
    scene_target: dict[str, list[str]] = field(
        default_factory=lambda: normalize_target_dict({})
    )
    scene_exclude_target: dict[str, list[str]] = field(
        default_factory=lambda: normalize_target_dict({})
    )
    animation_mode: str = DEFAULT_SCENE_ANIMATION_MODE
    direction: str = DEFAULT_SCENE_DIRECTION
    brightness_variation: int = DEFAULT_SCENE_BRIGHTNESS_VARIATION
    hue_variation: int = DEFAULT_SCENE_HUE_VARIATION
    saturation_variation: int = DEFAULT_SCENE_SATURATION_VARIATION
    kelvin_variation: int = DEFAULT_SCENE_KELVIN_VARIATION
    min_brightness_pct: int = DEFAULT_SCENE_MIN_BRIGHTNESS_PCT
    max_brightness_pct: int = DEFAULT_SCENE_MAX_BRIGHTNESS_PCT
    adjust_brightness: bool = DEFAULT_SCENE_ADJUST_BRIGHTNESS
    adjust_color: bool = DEFAULT_SCENE_ADJUST_COLOR
    step_interval_seconds: float = DEFAULT_SCENE_STEP_INTERVAL_SECONDS
    transition_seconds: float = DEFAULT_SCENE_TRANSITION_SECONDS
    settle_delay_seconds: float = DEFAULT_SCENE_SETTLE_DELAY_SECONDS
    software_transition_enable: bool = DEFAULT_SCENE_SOFTWARE_TRANSITION_ENABLE
    software_transition_steps: int = DEFAULT_SCENE_SOFTWARE_TRANSITION_STEPS
    manual_override_detection: bool = DEFAULT_SCENE_MANUAL_OVERRIDE_DETECTION
    manual_override_policy: str = DEFAULT_SCENE_MANUAL_OVERRIDE_POLICY
    brightness_tolerance_pct: int = DEFAULT_SCENE_BRIGHTNESS_TOLERANCE_PCT
    hue_tolerance: int = DEFAULT_SCENE_HUE_TOLERANCE
    saturation_tolerance: int = DEFAULT_SCENE_SATURATION_TOLERANCE
    kelvin_tolerance: int = DEFAULT_SCENE_KELVIN_TOLERANCE
    light_step_delay_ms: int = DEFAULT_SCENE_LIGHT_STEP_DELAY_MS

    @classmethod
    def from_mapping(
        cls, title: str, data: Mapping[str, Any]
    ) -> DynamicSceneConfig:
        """Build DynamicSceneConfig from ConfigSubentry title and data."""
        return cls(
            name=str(data.get(CONF_NAME) or title or DEFAULT_SCENE_NAME).strip()
            or DEFAULT_SCENE_NAME,
            scene_target=normalize_target_dict(data.get(CONF_SCENE_TARGET)),
            scene_exclude_target=normalize_target_dict(
                data.get(CONF_SCENE_EXCLUDE_TARGET)
            ),
            animation_mode=str(
                data.get(CONF_SCENE_ANIMATION_MODE, DEFAULT_SCENE_ANIMATION_MODE)
            ),
            direction=str(data.get(CONF_SCENE_DIRECTION, DEFAULT_SCENE_DIRECTION)),
            brightness_variation=int(
                data.get(
                    CONF_SCENE_BRIGHTNESS_VARIATION,
                    DEFAULT_SCENE_BRIGHTNESS_VARIATION,
                )
            ),
            hue_variation=int(
                data.get(CONF_SCENE_HUE_VARIATION, DEFAULT_SCENE_HUE_VARIATION)
            ),
            saturation_variation=int(
                data.get(
                    CONF_SCENE_SATURATION_VARIATION,
                    DEFAULT_SCENE_SATURATION_VARIATION,
                )
            ),
            kelvin_variation=int(
                data.get(CONF_SCENE_KELVIN_VARIATION, DEFAULT_SCENE_KELVIN_VARIATION)
            ),
            min_brightness_pct=int(
                data.get(
                    CONF_SCENE_MIN_BRIGHTNESS_PCT,
                    DEFAULT_SCENE_MIN_BRIGHTNESS_PCT,
                )
            ),
            max_brightness_pct=int(
                data.get(
                    CONF_SCENE_MAX_BRIGHTNESS_PCT,
                    DEFAULT_SCENE_MAX_BRIGHTNESS_PCT,
                )
            ),
            adjust_brightness=bool(
                data.get(CONF_SCENE_ADJUST_BRIGHTNESS, DEFAULT_SCENE_ADJUST_BRIGHTNESS)
            ),
            adjust_color=bool(
                data.get(CONF_SCENE_ADJUST_COLOR, DEFAULT_SCENE_ADJUST_COLOR)
            ),
            step_interval_seconds=float(
                data.get(
                    CONF_SCENE_STEP_INTERVAL_SECONDS,
                    DEFAULT_SCENE_STEP_INTERVAL_SECONDS,
                )
            ),
            transition_seconds=float(
                data.get(
                    CONF_SCENE_TRANSITION_SECONDS, DEFAULT_SCENE_TRANSITION_SECONDS
                )
            ),
            settle_delay_seconds=float(
                data.get(
                    CONF_SCENE_SETTLE_DELAY_SECONDS,
                    DEFAULT_SCENE_SETTLE_DELAY_SECONDS,
                )
            ),
            software_transition_enable=bool(
                data.get(
                    CONF_SCENE_SOFTWARE_TRANSITION_ENABLE,
                    DEFAULT_SCENE_SOFTWARE_TRANSITION_ENABLE,
                )
            ),
            software_transition_steps=int(
                data.get(
                    CONF_SCENE_SOFTWARE_TRANSITION_STEPS,
                    DEFAULT_SCENE_SOFTWARE_TRANSITION_STEPS,
                )
            ),
            manual_override_detection=bool(
                data.get(
                    CONF_SCENE_MANUAL_OVERRIDE_DETECTION,
                    DEFAULT_SCENE_MANUAL_OVERRIDE_DETECTION,
                )
            ),
            manual_override_policy=str(
                data.get(
                    CONF_SCENE_MANUAL_OVERRIDE_POLICY,
                    DEFAULT_SCENE_MANUAL_OVERRIDE_POLICY,
                )
            ),
            brightness_tolerance_pct=int(
                data.get(
                    CONF_SCENE_BRIGHTNESS_TOLERANCE_PCT,
                    DEFAULT_SCENE_BRIGHTNESS_TOLERANCE_PCT,
                )
            ),
            hue_tolerance=int(
                data.get(CONF_SCENE_HUE_TOLERANCE, DEFAULT_SCENE_HUE_TOLERANCE)
            ),
            saturation_tolerance=int(
                data.get(
                    CONF_SCENE_SATURATION_TOLERANCE,
                    DEFAULT_SCENE_SATURATION_TOLERANCE,
                )
            ),
            kelvin_tolerance=int(
                data.get(CONF_SCENE_KELVIN_TOLERANCE, DEFAULT_SCENE_KELVIN_TOLERANCE)
            ),
            light_step_delay_ms=int(
                data.get(
                    CONF_SCENE_LIGHT_STEP_DELAY_MS,
                    DEFAULT_SCENE_LIGHT_STEP_DELAY_MS,
                )
            ),
        )


@dataclass(slots=True)
class LightBaseline:
    """Captured baseline capabilities and expected transition envelope for one light."""

    entity_id: str
    mode: str
    supports_transition: bool
    supports_color: bool
    supports_kelvin: bool
    supports_brightness: bool
    is_split_light: bool
    base_brightness_pct: int
    base_hue: float
    base_saturation: float
    base_kelvin: int
    minimum_kelvin: int
    maximum_kelvin: int
    previous_brightness_pct: int
    expected_brightness_pct: int
    previous_hue: float
    expected_hue: float
    previous_saturation: float
    expected_saturation: float
    previous_kelvin: int
    expected_kelvin: int


@dataclass(frozen=True, slots=True)
class SceneLightCommand:
    """Single light.turn_on command inside an animation sub-step frame."""

    entity_id: str
    mode: str
    is_split_light: bool
    data: dict[str, Any]
    split_color_data: dict[str, Any]
    split_brightness_data: dict[str, Any]


@dataclass(frozen=True, slots=True)
class SceneSubStepFrame:
    """One sub-step frame of commands (1 frame for hardware transitions, N for software)."""

    sub_step_index: int
    commands: tuple[SceneLightCommand, ...]


@dataclass(frozen=True, slots=True)
class SceneStepPlan:
    """Complete computed step plan including sub-step frames and next expected states."""

    step_index: int
    effective_mode: str
    total_sub_steps: int
    sub_step_delay_seconds: float
    frames: tuple[SceneSubStepFrame, ...]


@dataclass(slots=True)
class SceneBaselineSnapshot:
    """Full captured baseline snapshot of an activated scene."""

    scene_entity_id: str
    scene_initial_state: str
    active_light_entities: list[str]
    lights: dict[str, LightBaseline]
    color_palette: list[tuple[float, float]]
    kelvin_palette: list[int]
    related_scenes: dict[str, tuple[str, tuple[str, ...]]]


def capture_scene_baseline(
    hass: HomeAssistant,
    scene_entity_id: str,
    *,
    exclude_target: Mapping[str, list[str]] | None = None,
    exclude_hidden: bool = True,
    split_lights: frozenset[str] = frozenset(),
    no_transition_lights: frozenset[str] = frozenset(),
) -> SceneBaselineSnapshot:
    """Capture initial light baseline, capabilities, palettes, and related scenes."""
    scene_state = hass.states.get(scene_entity_id)
    scene_initial_state = scene_state.state if scene_state is not None else ""
    raw_members = (
        scene_state.attributes.get("entity_id", ()) if scene_state is not None else ()
    )
    if isinstance(raw_members, str):
        candidate_lights = [raw_members] if raw_members.startswith("light.") else []
    elif isinstance(raw_members, (list, tuple, set)):
        candidate_lights = [
            item
            for item in raw_members
            if isinstance(item, str) and item.startswith("light.")
        ]
    else:
        candidate_lights = []

    excluded_set: set[str] = set()
    if exclude_target:
        excl_entities, _ = resolve_light_target_with_ranks(
            hass, exclude_target, exclude_hidden=False, prefer_groups=True
        )
        excluded_set.update(excl_entities)

    if candidate_lights:
        deduped = deduplicate_light_groups(hass, candidate_lights)
        if exclude_hidden:
            from homeassistant.helpers import entity_registry as er

            ent_reg = er.async_get(hass)
            filtered: list[str] = []
            for eid in deduped:
                if eid in excluded_set:
                    continue
                reg_entry = ent_reg.async_get(eid)
                if reg_entry is not None and (
                    reg_entry.hidden_by is not None
                    or reg_entry.disabled_by is not None
                ):
                    continue
                filtered.append(eid)
        else:
            filtered = [eid for eid in deduped if eid not in excluded_set]
    else:
        filtered = []

    active_lights: list[str] = []
    baseline_lights: dict[str, LightBaseline] = {}
    color_palette: list[tuple[float, float]] = []
    kelvin_palette: list[int] = []

    for light_id in filtered:
        state = hass.states.get(light_id)
        if state is None or state.state != "on":
            continue

        attrs = state.attributes
        supported_modes = set(attrs.get("supported_color_modes") or ())
        current_color_mode = str(attrs.get("color_mode") or "")
        supported_features = int(attrs.get("supported_features") or 0)
        supports_transition = (
            (supported_features & LIGHT_FEATURE_TRANSITION_BIT) != 0
            and light_id not in no_transition_lights
        )
        supports_color = bool(supported_modes & RGB_COLOR_MODES)
        supports_kelvin = (
            "color_temp" in supported_modes
            or attrs.get("color_temp_kelvin") is not None
            or attrs.get("color_temp") is not None
        )
        supports_brightness = (
            "brightness" in supported_modes
            or supports_kelvin
            or supports_color
            or attrs.get("brightness") is not None
        ) and current_color_mode != "onoff"

        if not (supports_brightness or supports_kelvin or supports_color):
            continue

        is_color_active = current_color_mode in RGB_COLOR_MODES or (
            attrs.get("hs_color") is not None and current_color_mode != "color_temp"
        )
        is_kelvin_active = not is_color_active and (
            current_color_mode == "color_temp"
            or attrs.get("color_temp_kelvin") is not None
        )

        raw_brightness = attrs.get("brightness")
        if raw_brightness is not None:
            brightness_pct = max(
                1, min(100, round(float(raw_brightness) / 2.55))
            )
        else:
            brightness_pct = 50

        raw_hs = attrs.get("hs_color")
        if isinstance(raw_hs, (list, tuple)) and len(raw_hs) >= 2:
            hue_value = round(float(raw_hs[0]), 2)
            saturation_value = round(float(raw_hs[1]), 2)
        else:
            hue_value = 30.0
            saturation_value = 50.0

        raw_kelvin = attrs.get("color_temp_kelvin")
        raw_mireds = attrs.get("color_temp")
        if raw_kelvin is not None:
            kelvin_value = int(round(float(raw_kelvin)))
        elif raw_mireds is not None and float(raw_mireds) > 0:
            kelvin_value = int(round(1_000_000.0 / float(raw_mireds)))
        else:
            kelvin_value = 2700

        min_kelvin = int(attrs.get("min_color_temp_kelvin") or 2000)
        max_kelvin = int(attrs.get("max_color_temp_kelvin") or 6500)

        if is_color_active and supports_color:
            resolved_mode = "hs"
        elif is_kelvin_active and supports_kelvin:
            resolved_mode = "color_temp"
        else:
            resolved_mode = "brightness"

        active_lights.append(light_id)
        baseline_lights[light_id] = LightBaseline(
            entity_id=light_id,
            mode=resolved_mode,
            supports_transition=supports_transition,
            supports_color=supports_color,
            supports_kelvin=supports_kelvin,
            supports_brightness=supports_brightness,
            is_split_light=light_id in split_lights,
            base_brightness_pct=brightness_pct,
            base_hue=hue_value,
            base_saturation=saturation_value,
            base_kelvin=kelvin_value,
            minimum_kelvin=min_kelvin,
            maximum_kelvin=max_kelvin,
            previous_brightness_pct=brightness_pct,
            expected_brightness_pct=brightness_pct,
            previous_hue=hue_value,
            expected_hue=hue_value,
            previous_saturation=saturation_value,
            expected_saturation=saturation_value,
            previous_kelvin=kelvin_value,
            expected_kelvin=kelvin_value,
        )

        if resolved_mode == "hs":
            color_palette.append((hue_value, saturation_value))
        elif resolved_mode == "color_temp":
            kelvin_palette.append(kelvin_value)

    related_scenes: dict[str, tuple[str, tuple[str, ...]]] = {}
    if active_lights:
        active_set = set(active_lights)
        for st in hass.states.async_all("scene"):
            members = st.attributes.get("entity_id")
            if isinstance(members, (list, tuple, set)):
                overlapping = tuple(
                    eid for eid in members if isinstance(eid, str) and eid in active_set
                )
                if overlapping:
                    related_scenes[st.entity_id] = (st.state, overlapping)

    return SceneBaselineSnapshot(
        scene_entity_id=scene_entity_id,
        scene_initial_state=scene_initial_state,
        active_light_entities=active_lights,
        lights=baseline_lights,
        color_palette=color_palette,
        kelvin_palette=kelvin_palette,
        related_scenes=related_scenes,
    )


def evaluate_light_drift(
    *,
    light_state: State | None,
    baseline: LightBaseline,
    manual_override_detection: bool,
    brightness_tolerance_pct: int,
    hue_tolerance: int,
    saturation_tolerance: int,
    kelvin_tolerance: int,
) -> str | None:
    """Return a release reason string if the light turned off or drifted manually, else None."""
    if light_state is None or light_state.state != "on":
        return "turned_off"
    if not manual_override_detection:
        return None

    attrs = light_state.attributes
    current_color_mode = str(attrs.get("color_mode") or "")

    # 1. Brightness drift outside active transition envelope
    raw_brightness = attrs.get("brightness")
    if raw_brightness is not None:
        current_bri = round(float(raw_brightness) / 2.55)
        low_bri = min(baseline.expected_brightness_pct, baseline.previous_brightness_pct)
        high_bri = max(baseline.expected_brightness_pct, baseline.previous_brightness_pct)
        if current_bri < low_bri:
            bri_diff = low_bri - current_bri
        elif current_bri > high_bri:
            bri_diff = current_bri - high_bri
        else:
            bri_diff = 0
        if bri_diff > brightness_tolerance_pct:
            return "manual_brightness_change"

    # 2. Color mode switch (e.g. HS -> white color_temp or vice versa)
    if baseline.mode == "hs" and current_color_mode == "color_temp":
        return "manual_mode_change_to_white"
    if baseline.mode == "color_temp" and current_color_mode in RGB_COLOR_MODES:
        return "manual_mode_change_to_color"

    # 3. Hue and saturation drift for color lights
    if baseline.mode == "hs":
        raw_hs = attrs.get("hs_color")
        if isinstance(raw_hs, (list, tuple)) and len(raw_hs) >= 2:
            current_hue = float(raw_hs[0])
            current_sat = float(raw_hs[1])

            raw_hue_cur = abs(current_hue - baseline.expected_hue)
            ang_hue_cur = min(raw_hue_cur, abs(360.0 - raw_hue_cur))
            raw_hue_prev = abs(current_hue - baseline.previous_hue)
            ang_hue_prev = min(raw_hue_prev, abs(360.0 - raw_hue_prev))
            step_span = abs(baseline.expected_hue - baseline.previous_hue)
            step_ang_span = min(step_span, abs(360.0 - step_span))
            effective_hue_drift = max(
                min(ang_hue_cur, ang_hue_prev) - (step_ang_span * 0.5),
                0.0,
            )

            low_sat = min(baseline.expected_saturation, baseline.previous_saturation)
            high_sat = max(baseline.expected_saturation, baseline.previous_saturation)
            if current_sat < low_sat:
                sat_diff = low_sat - current_sat
            elif current_sat > high_sat:
                sat_diff = current_sat - high_sat
            else:
                sat_diff = 0.0

            if (
                baseline.expected_saturation >= LOW_SATURATION_HUE_DRIFT_CUTOFF
                and effective_hue_drift > float(hue_tolerance)
            ):
                return "manual_hue_change"
            if sat_diff > float(saturation_tolerance):
                return "manual_saturation_change"

    # 4. Kelvin drift for white color_temp lights
    if baseline.mode == "color_temp":
        raw_kelvin = attrs.get("color_temp_kelvin")
        if raw_kelvin is not None:
            current_kelvin = int(round(float(raw_kelvin)))
            low_k = min(baseline.expected_kelvin, baseline.previous_kelvin)
            high_k = max(baseline.expected_kelvin, baseline.previous_kelvin)
            if current_kelvin < low_k:
                k_diff = low_k - current_kelvin
            elif current_kelvin > high_k:
                k_diff = current_kelvin - high_k
            else:
                k_diff = 0
            if k_diff > kelvin_tolerance:
                return "manual_kelvin_change"

    return None


def calculate_dynamic_scene_step(
    *,
    baseline: SceneBaselineSnapshot,
    active_light_entities: list[str],
    step_index: int,
    config: DynamicSceneConfig,
) -> SceneStepPlan:
    """Compute next animation step commands and advance baseline expected states."""
    step_number = max(1, int(step_index))
    active_count = len(active_light_entities)
    color_palette = baseline.color_palette
    color_palette_count = len(color_palette)
    kelvin_palette = baseline.kelvin_palette
    kelvin_palette_count = len(kelvin_palette)

    effective_mode = (
        SCENE_MODE_ORGANIC_DRIFT
        if (
            active_count <= 1
            and config.animation_mode
            in (SCENE_MODE_PALETTE_ROTATION, SCENE_MODE_PALETTE_SHUFFLE)
        )
        else config.animation_mode
    )

    rotation_pool_size = max(color_palette_count, 2)
    if config.direction == SCENE_DIRECTION_REVERSE:
        direction_sign = -1
        rotation_offset = -step_number
    elif config.direction == SCENE_DIRECTION_PING_PONG and rotation_pool_size > 1:
        cycle_length = (rotation_pool_size - 1) * 2
        cycle_pos = step_number % cycle_length
        if cycle_pos < rotation_pool_size:
            rotation_offset = cycle_pos
            direction_sign = 1
        else:
            rotation_offset = cycle_length - cycle_pos
            direction_sign = -1
    else:
        direction_sign = 1
        rotation_offset = step_number

    active_transition = max(0.0, float(config.transition_seconds))
    configured_sub_steps = (
        max(1, min(12, int(config.software_transition_steps)))
        if (config.software_transition_enable and active_transition > 0.0)
        else 1
    )

    min_bri_limit = max(1, min(100, int(config.min_brightness_pct)))
    max_bri_limit = max(min_bri_limit, min(100, int(config.max_brightness_pct)))

    requires_software_substeps = False
    color_counter = 0
    kelvin_counter = 0
    targets: list[dict[str, Any]] = []

    for light_index, light_id in enumerate(active_light_entities):
        info = baseline.lights.get(light_id)
        if info is None:
            continue

        if not info.supports_transition and configured_sub_steps > 1:
            requires_software_substeps = True

        anchor_bri = float(info.base_brightness_pct)
        anchor_hue = info.base_hue
        anchor_sat = info.base_saturation
        anchor_kelvin = float(info.base_kelvin)

        if (
            info.mode == "hs"
            and color_palette_count > 1
            and effective_mode == SCENE_MODE_PALETTE_ROTATION
        ):
            slot_idx = (color_counter + rotation_offset) % color_palette_count
            anchor_hue, anchor_sat = color_palette[slot_idx]
            color_counter += 1
        elif (
            info.mode == "hs"
            and color_palette_count > 1
            and effective_mode == SCENE_MODE_PALETTE_SHUFFLE
        ):
            coprime = (
                3
                if (color_palette_count % 3 != 0)
                else (5 if (color_palette_count % 5 != 0) else 1)
            )
            slot_idx = (
                (color_counter * coprime)
                + (step_number * 7)
                + ((step_number // color_palette_count) * 3)
            ) % color_palette_count
            anchor_hue, anchor_sat = color_palette[slot_idx]
            color_counter += 1
        elif (
            info.mode == "color_temp"
            and kelvin_palette_count > 1
            and effective_mode
            in (SCENE_MODE_PALETTE_ROTATION, SCENE_MODE_PALETTE_SHUFFLE)
        ):
            slot_idx = (kelvin_counter + rotation_offset) % kelvin_palette_count
            anchor_kelvin = float(kelvin_palette[slot_idx])
            kelvin_counter += 1

        polarity = 1.0 if (light_index % 2 == 0) else -1.0
        freq_scale = 1.0 + ((light_index % 4) * 0.17)

        if effective_mode == SCENE_MODE_PHASE_WAVE:
            spatial_phase = 2.0 * math.pi * light_index / max(active_count, 1)
            temporal_phase = direction_sign * step_number * (math.pi / 4.0)
            wave_angle = temporal_phase + spatial_phase
            bri_factor = math.sin(wave_angle)
            hue_factor = math.sin(wave_angle + (math.pi / 3.0))
            sat_factor = math.sin(wave_angle * 0.5)
            kelvin_factor = math.sin(wave_angle + (math.pi / 4.0))
        elif effective_mode == SCENE_MODE_EMBER_FLICKER:
            seed_angle = step_number * 1.15 * freq_scale
            primary_flicker = (
                (math.sin(seed_angle) * 0.65) + (math.sin(seed_angle * 1.93) * 0.35)
            ) * polarity
            bri_factor = primary_flicker
            hue_factor = math.sin(seed_angle * 1.27) * 0.8 * polarity
            sat_factor = math.sin(seed_angle * 0.83) * 0.6
            kelvin_factor = -0.25 + (primary_flicker * 0.65)
        elif effective_mode in (
            SCENE_MODE_PALETTE_ROTATION,
            SCENE_MODE_PALETTE_SHUFFLE,
        ):
            micro_angle = step_number * 0.55 * freq_scale * polarity
            bri_factor = math.sin(micro_angle)
            hue_factor = math.sin(micro_angle * 1.15) * 0.20
            sat_factor = math.sin(micro_angle * 0.75) * 0.20
            kelvin_factor = math.sin(micro_angle) * 0.25
        else:
            primary_angle = step_number * 0.52 * freq_scale * polarity
            secondary_angle = step_number * 0.81 * freq_scale * (-polarity)
            bri_factor = (math.sin(primary_angle) * 0.72) + (
                math.sin(secondary_angle) * 0.28
            )
            hue_factor = (math.sin(secondary_angle) * 0.68) + (
                math.sin(primary_angle * 0.79) * 0.32
            )
            sat_factor = (math.sin(primary_angle * 0.63) * 0.75) + (
                math.sin(secondary_angle * 0.91) * 0.25
            )
            kelvin_factor = (math.sin(primary_angle) * 0.65) + (
                math.sin(secondary_angle) * 0.35
            )

        if config.adjust_brightness:
            raw_bri = anchor_bri + (bri_factor * float(config.brightness_variation))
            target_bri = max(min_bri_limit, min(max_bri_limit, round(raw_bri)))
        else:
            target_bri = round(anchor_bri)

        if config.adjust_color:
            target_hue = round(
                ((anchor_hue + (hue_factor * float(config.hue_variation))) % 360.0), 1
            )
            target_sat = round(
                max(
                    0.0,
                    min(
                        100.0,
                        anchor_sat + (sat_factor * float(config.saturation_variation)),
                    ),
                ),
                1,
            )
            raw_kelvin = anchor_kelvin + (
                kelvin_factor * float(config.kelvin_variation)
            )
            target_kelvin = max(
                info.minimum_kelvin, min(info.maximum_kelvin, round(raw_kelvin))
            )
        else:
            target_hue = round(anchor_hue, 1)
            target_sat = round(anchor_sat, 1)
            target_kelvin = round(anchor_kelvin)

        target_mode = (
            "hs"
            if (info.mode == "hs" and info.supports_color)
            else (
                "color_temp"
                if (info.mode == "color_temp" and info.supports_kelvin)
                else "brightness"
            )
        )

        start_bri = info.expected_brightness_pct
        start_hue = info.expected_hue
        start_sat = info.expected_saturation
        start_kelvin = info.expected_kelvin
        signed_hue_delta = ((target_hue - start_hue + 540.0) % 360.0) - 180.0

        targets.append(
            {
                "entity_id": light_id,
                "mode": target_mode,
                "supports_transition": info.supports_transition,
                "supports_brightness": info.supports_brightness,
                "is_split_light": info.is_split_light,
                "start_bri": start_bri,
                "target_bri": target_bri,
                "start_hue": start_hue,
                "signed_hue_delta": signed_hue_delta,
                "start_sat": start_sat,
                "target_sat": target_sat,
                "start_kelvin": start_kelvin,
                "target_kelvin": target_kelvin,
            }
        )

        info.previous_brightness_pct = start_bri
        info.expected_brightness_pct = target_bri
        info.previous_hue = start_hue
        info.expected_hue = target_hue
        info.previous_saturation = start_sat
        info.expected_saturation = target_sat
        info.previous_kelvin = start_kelvin
        info.expected_kelvin = target_kelvin

    total_sub_steps = configured_sub_steps if requires_software_substeps else 1
    frames: list[SceneSubStepFrame] = []

    for sub_idx in range(1, total_sub_steps + 1):
        interp = sub_idx / float(total_sub_steps)
        prev_interp = (sub_idx - 1) / float(total_sub_steps)
        commands: list[SceneLightCommand] = []

        for item in targets:
            hw_transition = bool(item["supports_transition"])
            if (hw_transition or total_sub_steps == 1) and sub_idx != 1:
                continue

            factor = 1.0 if (hw_transition or total_sub_steps == 1) else interp
            prev_factor = (
                0.0 if (hw_transition or total_sub_steps == 1) else prev_interp
            )

            frame_bri = round(
                item["start_bri"] + factor * (item["target_bri"] - item["start_bri"])
            )
            prev_frame_bri = round(
                item["start_bri"]
                + prev_factor * (item["target_bri"] - item["start_bri"])
            )
            frame_hue = round(
                (item["start_hue"] + factor * item["signed_hue_delta"]) % 360.0, 1
            )
            frame_sat = round(
                item["start_sat"] + factor * (item["target_sat"] - item["start_sat"]),
                1,
            )
            frame_kelvin = round(
                item["start_kelvin"]
                + factor * (item["target_kelvin"] - item["start_kelvin"])
            )

            wants_bri = bool(item["supports_brightness"]) and config.adjust_brightness
            wants_col = item["mode"] in ("hs", "color_temp") and (
                config.adjust_color
                or effective_mode
                in (SCENE_MODE_PALETTE_ROTATION, SCENE_MODE_PALETTE_SHUFFLE)
            )
            bri_changed = (frame_bri != prev_frame_bri) or (
                sub_idx == total_sub_steps and frame_bri != item["start_bri"]
            )
            include_bri = wants_bri and (
                hw_transition or not wants_col or bri_changed
            )

            combined: dict[str, Any] = {}
            color_only: dict[str, Any] = {}
            bri_only: dict[str, Any] = {}

            if include_bri:
                combined["brightness_pct"] = frame_bri
                bri_only["brightness_pct"] = frame_bri

            if item["mode"] == "hs" and wants_col:
                combined["hs_color"] = [frame_hue, frame_sat]
                color_only["hs_color"] = [frame_hue, frame_sat]
            elif item["mode"] == "color_temp" and wants_col:
                combined["color_temp_kelvin"] = frame_kelvin
                color_only["color_temp_kelvin"] = frame_kelvin

            if hw_transition and active_transition > 0.0:
                combined["transition"] = active_transition
                bri_only["transition"] = active_transition
                if not item["is_split_light"]:
                    color_only["transition"] = active_transition

            if combined:
                is_split = bool(item["is_split_light"]) and bool(color_only) and bool(
                    bri_only
                )
                commands.append(
                    SceneLightCommand(
                        entity_id=str(item["entity_id"]),
                        mode=str(item["mode"]),
                        is_split_light=is_split,
                        data=combined,
                        split_color_data=color_only,
                        split_brightness_data=bri_only,
                    )
                )

        if commands:
            frames.append(
                SceneSubStepFrame(
                    sub_step_index=sub_idx,
                    commands=tuple(commands),
                )
            )

    effective_frames = max(len(frames), 1)
    sub_step_delay = (
        round(active_transition / float(effective_frames), 2)
        if (effective_frames > 1 and active_transition > 0.0)
        else 0.0
    )

    return SceneStepPlan(
        step_index=step_number,
        effective_mode=effective_mode,
        total_sub_steps=effective_frames,
        sub_step_delay_seconds=sub_step_delay,
        frames=tuple(frames),
    )


@dataclass(slots=True)
class DynamicSceneSession:
    """Live state of one animated scene inside a DynamicSceneController."""

    scene_entity_id: str
    session_key: str
    active_lights: list[str] = field(default_factory=list)
    step_index: int = 0
    task: asyncio.Task[Any] | None = None


class DynamicSceneController:
    """Runtime controller for one Dynamic Scene subentry under a DynamicLightingManager."""

    def __init__(
        self,
        *,
        manager: DynamicLightingManager,
        subentry_id: str,
        config: DynamicSceneConfig,
    ) -> None:
        """Initialize the subentry controller."""
        self.manager = manager
        self.hass: HomeAssistant = manager.hass
        self.subentry_id = subentry_id
        self.config = config
        self.enabled: bool = True
        self._sessions: dict[str, DynamicSceneSession] = {}
        self._listeners: list[Callable[[], None]] = []
        self._unsub_call_service: Callable[[], None] | None = None
        self._stopping: bool = False

    @property
    def name(self) -> str:
        """Return display name for this Dynamic Scene subentry."""
        return self.config.name

    @property
    def is_active(self) -> bool:
        """Return True while at least one scene animation session is running."""
        return bool(self._sessions)

    @property
    def active_scenes(self) -> list[str]:
        """Return sorted list of currently animated scene entity IDs."""
        return sorted(self._sessions.keys())

    @property
    def active_lights(self) -> list[str]:
        """Return sorted unique list of lights currently animated by this subentry."""
        lights: set[str] = set()
        for session in self._sessions.values():
            lights.update(session.active_lights)
        return sorted(lights)

    @property
    def max_step_index(self) -> int:
        """Return highest current step index among active sessions."""
        if not self._sessions:
            return 0
        return max(session.step_index for session in self._sessions.values())

    def async_add_listener(
        self, update_callback: Callable[[], None]
    ) -> Callable[[], None]:
        """Register an entity listener for subentry state updates."""
        self._listeners.append(update_callback)

        @callback
        def _remove() -> None:
            if update_callback in self._listeners:
                self._listeners.remove(update_callback)

        return _remove

    def _notify_listeners(self) -> None:
        """Push updated state to all entities attached to this subentry."""
        for listener in list(self._listeners):
            listener()

    def matches_scene(self, scene_entity_id: str) -> bool:
        """Return True if scene_entity_id matches this subentry's scene_target."""
        matched = resolve_scene_target(
            self.hass,
            self.config.scene_target,
            exclude_hidden=self.manager.config.exclude_hidden,
        )
        return scene_entity_id in matched

    def start(self) -> None:
        """Subscribe to scene.turn_on service calls."""
        self._stopping = False
        if self._unsub_call_service is None:
            self._unsub_call_service = self.hass.bus.async_listen(
                EVENT_CALL_SERVICE, self._handle_call_service
            )

    async def async_shutdown(self) -> None:
        """Unsubscribe listeners and stop all active scene animations cleanly."""
        self._stopping = True
        if self._unsub_call_service is not None:
            self._unsub_call_service()
            self._unsub_call_service = None
        await self.async_stop_scene(apply_circadian=False)

    def update_config(self, new_config: DynamicSceneConfig) -> None:
        """Apply updated subentry configuration live."""
        self.config = new_config
        self._notify_listeners()

    async def async_set_enabled(self, enabled: bool) -> None:
        """Enable or disable automatic animation on scene activation."""
        self.enabled = enabled
        if not enabled:
            await self.async_stop_scene(apply_circadian=False)
        self._notify_listeners()

    async def async_update_option(self, option_key: str, value: Any) -> None:
        """Persist a single live CONFIG entity change to ConfigSubentry.data."""
        await self.manager.async_update_scene_subentry_option(
            self.subentry_id, option_key, value
        )

    @callback
    def _handle_call_service(self, event: Event) -> None:
        """Intercept scene.turn_on events matching this subentry's scene target."""
        if self._stopping or not self.enabled:
            return
        if event.data.get("domain") != "scene" or event.data.get("service") != "turn_on":
            return
        service_data = event.data.get("service_data")
        if not isinstance(service_data, Mapping):
            return
        called_scenes = resolve_service_call_scenes(self.hass, service_data)
        if not called_scenes:
            return
        matched_targets = set(
            resolve_scene_target(
                self.hass,
                self.config.scene_target,
                exclude_hidden=self.manager.config.exclude_hidden,
            )
        )
        for scene_entity_id in called_scenes:
            if scene_entity_id in matched_targets:
                self.hass.async_create_task(
                    self.async_start_scene(scene_entity_id, skip_settle=False)
                )

    async def async_start_scene(
        self,
        scene_entity_id: str,
        *,
        skip_settle: bool = False,
    ) -> bool:
        """Start or restart animation for scene_entity_id."""
        if self._stopping:
            return False

        # Cancel any prior session for this scene first
        existing = self._sessions.pop(scene_entity_id, None)
        if existing is not None:
            if existing.task is not None and not existing.task.done():
                existing.task.cancel()
                await asyncio.gather(existing.task, return_exceptions=True)
            self.manager.hub.release_scene_lights(existing.session_key)

        session_key = f"{self.manager.entry_id}:{self.subentry_id}:{scene_entity_id}"
        session = DynamicSceneSession(
            scene_entity_id=scene_entity_id,
            session_key=session_key,
        )
        self._sessions[scene_entity_id] = session
        session.task = self.hass.async_create_task(
            self._async_run_session(session, skip_settle=skip_settle)
        )
        self._notify_listeners()
        return True

    async def async_stop_scene(
        self,
        scene_entity_id: str | None = None,
        *,
        apply_circadian: bool = False,
    ) -> list[str]:
        """Stop one scene session (or all active sessions) and optionally restore circadian."""
        if scene_entity_id is not None:
            target_keys = [scene_entity_id] if scene_entity_id in self._sessions else []
        else:
            target_keys = list(self._sessions.keys())

        released_lights: list[str] = []
        tasks_to_await: list[asyncio.Task[Any]] = []
        for key in target_keys:
            session = self._sessions.pop(key, None)
            if session is None:
                continue
            released_lights.extend(session.active_lights)
            released_lights.extend(
                self.manager.hub.release_scene_lights(session.session_key)
            )
            if session.task is not None and not session.task.done():
                session.task.cancel()
                tasks_to_await.append(session.task)

        if tasks_to_await:
            await asyncio.gather(*tasks_to_await, return_exceptions=True)

        self._notify_listeners()

        unique_released = sorted(set(released_lights))
        if apply_circadian and unique_released and not self._stopping:
            await self.manager.async_apply(
                entity_ids=unique_released,
                reset_overrides=True,
                is_mode_transition=True,
            )
        return unique_released

    async def _async_run_session(
        self,
        session: DynamicSceneSession,
        *,
        skip_settle: bool,
    ) -> None:
        """Background animation loop for one active scene."""
        try:
            if not skip_settle and self.config.settle_delay_seconds > 0:
                await asyncio.sleep(self.config.settle_delay_seconds)

            resolved = self.manager.resolved_targets
            baseline = capture_scene_baseline(
                self.hass,
                session.scene_entity_id,
                exclude_target=self.config.scene_exclude_target,
                exclude_hidden=self.manager.config.exclude_hidden,
                split_lights=resolved.split_lights,
                no_transition_lights=resolved.no_transition_lights,
            )
            if not baseline.active_light_entities:
                _LOGGER.debug(
                    "Dynamic scene '%s' found no active modulatable lights for %s",
                    self.name,
                    session.scene_entity_id,
                )
                return

            session.active_lights = list(baseline.active_light_entities)
            self.manager.hub.claim_scene_lights(
                session.session_key, session.active_lights
            )
            self._notify_listeners()

            step_index = 0
            while not self._stopping and session.active_lights:
                step_started = time.monotonic()

                # Evaluate whether source scene was retriggered, another scene claimed lights,
                # or any light turned off / was adjusted manually outside tolerances.
                if step_index > 0:
                    source_state = self.hass.states.get(baseline.scene_entity_id)
                    if (
                        source_state is not None
                        and source_state.state != baseline.scene_initial_state
                    ):
                        break

                    claimed_by_other: set[str] = set()
                    for rel_id, (
                        init_state,
                        overlapping,
                    ) in baseline.related_scenes.items():
                        if rel_id == baseline.scene_entity_id:
                            continue
                        cur_rel = self.hass.states.get(rel_id)
                        if cur_rel is not None and cur_rel.state != init_state:
                            claimed_by_other.update(overlapping)

                    remaining: list[str] = []
                    had_release = False
                    for light_id in session.active_lights:
                        if light_id in claimed_by_other:
                            had_release = True
                            continue
                        light_baseline = baseline.lights.get(light_id)
                        if light_baseline is None:
                            continue
                        reason = evaluate_light_drift(
                            light_state=self.hass.states.get(light_id),
                            baseline=light_baseline,
                            manual_override_detection=self.config.manual_override_detection,
                            brightness_tolerance_pct=self.config.brightness_tolerance_pct,
                            hue_tolerance=self.config.hue_tolerance,
                            saturation_tolerance=self.config.saturation_tolerance,
                            kelvin_tolerance=self.config.kelvin_tolerance,
                        )
                        if reason is not None:
                            had_release = True
                            _LOGGER.debug(
                                "Dynamic scene '%s' releasing %s (%s)",
                                self.name,
                                light_id,
                                reason,
                            )
                            continue
                        remaining.append(light_id)

                    if (
                        had_release
                        and self.config.manual_override_policy
                        == SCENE_OVERRIDE_STOP_SCENE
                    ):
                        session.active_lights = []
                        break

                    if remaining != session.active_lights:
                        session.active_lights = remaining
                        self.manager.hub.claim_scene_lights(
                            session.session_key, session.active_lights
                        )
                        self._notify_listeners()

                    if not session.active_lights:
                        break

                step_index += 1
                session.step_index = step_index
                plan = calculate_dynamic_scene_step(
                    baseline=baseline,
                    active_light_entities=session.active_lights,
                    step_index=step_index,
                    config=self.config,
                )

                for frame_idx, frame in enumerate(plan.frames):
                    if self._stopping:
                        break
                    await self._async_dispatch_frame(frame)
                    if (
                        frame_idx < len(plan.frames) - 1
                        and plan.sub_step_delay_seconds > 0.0
                    ):
                        await asyncio.sleep(plan.sub_step_delay_seconds)

                self._notify_listeners()

                elapsed = time.monotonic() - step_started
                remaining_sleep = max(
                    0.1, float(self.config.step_interval_seconds) - elapsed
                )
                await asyncio.sleep(remaining_sleep)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning(
                "Dynamic scene '%s' stopped due to error on %s: %s",
                self.name,
                session.scene_entity_id,
                err,
            )
        finally:
            if self._sessions.get(session.scene_entity_id) is session:
                self._sessions.pop(session.scene_entity_id, None)
            self.manager.hub.release_scene_lights(session.session_key)
            self._notify_listeners()

    async def _async_dispatch_frame(self, frame: SceneSubStepFrame) -> None:
        """Dispatch all light commands in one animation sub-step frame."""
        step_delay_s = max(0.0, float(self.config.light_step_delay_ms) / 1000.0)
        split_delay_s = max(0.0, float(self.manager.config.split_delay_ms) / 1000.0)

        for idx, command in enumerate(frame.commands):
            if self._stopping:
                break
            try:
                if command.is_split_light:
                    await self.manager.hub.async_call_light_turn_on(
                        [command.entity_id],
                        command.split_color_data,
                    )
                    if split_delay_s > 0.0:
                        await asyncio.sleep(split_delay_s)
                    await self.manager.hub.async_call_light_turn_on(
                        [command.entity_id],
                        command.split_brightness_data,
                    )
                else:
                    await self.manager.hub.async_call_light_turn_on(
                        [command.entity_id],
                        command.data,
                    )
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug(
                    "Dynamic scene '%s' failed sending step to %s: %s",
                    self.name,
                    command.entity_id,
                    err,
                )
            if step_delay_s > 0.0 and idx < len(frame.commands) - 1:
                await asyncio.sleep(step_delay_s)
