"""Per-profile adaptive lighting manager, override state machine, and batched executor."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    EVENT_HOMEASSISTANT_STARTED,
    EVENT_HOMEASSISTANT_STOP,
    EVENT_STATE_CHANGED,
)
from homeassistant.core import Context, Event, HomeAssistant, ServiceCall, State, callback
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.util import dt as dt_util

from .circadian import (
    CircadianParameters,
    CircadianSnapshot,
    calculate_circadian_snapshot,
    clamp_kelvin,
    is_rgb_color_matching,
)
from .const import (
    ACTIVE_PRESENCE_STATES,
    ACTIVE_WINTER_STATES,
    CONF_ADAPTATION_TRANSITION_SECONDS,
    CONF_BRIGHTNESS_TOLERANCE_PCT,
    CONF_CALCULATION_MODE,
    CONF_CURVE_SHAPE,
    CONF_CUSTOM_TRIGGER_BYPASS_OVERRIDE,
    CONF_EXCLUDE_HIDDEN,
    CONF_EXCLUDE_TARGET,
    CONF_INTERCEPT_TURN_ON,
    CONF_KELVIN_TOLERANCE,
    CONF_MANUAL_OVERRIDE_DETECTION,
    CONF_MANUAL_OVERRIDE_POLICY,
    CONF_MAX_BRIGHTNESS_PCT,
    CONF_MAX_ELEVATION,
    CONF_MAX_KELVIN,
    CONF_MIN_BRIGHTNESS_PCT,
    CONF_MIN_ELEVATION,
    CONF_MIN_KELVIN,
    CONF_NAME,
    CONF_NO_TRANSITION_TARGET,
    CONF_OFF_CLEAR_DELAY_SECONDS,
    CONF_PAUSE_ENTITY,
    CONF_PAUSE_STATES,
    CONF_PRESENCE_ENTITY,
    CONF_RELOAD_PRESERVE_RGB,
    CONF_SLEEP_BRIGHTNESS_PCT,
    CONF_SLEEP_COLOR_MODE,
    CONF_SLEEP_ENTITY,
    CONF_SLEEP_EXCLUDE_TARGET,
    CONF_SLEEP_KELVIN,
    CONF_SLEEP_NON_RGB_POLICY,
    CONF_SLEEP_RGB_COLOR,
    CONF_SLEEP_STATES,
    CONF_SLEEP_TURN_ON_TRANSITION_SECONDS,
    CONF_SPLIT_DELAY_MS,
    CONF_SPLIT_TARGET,
    CONF_TARGET,
    CONF_TIME_EVENING_END,
    CONF_TIME_MORNING_START,
    CONF_TIME_PEAK_END,
    CONF_TIME_PEAK_START,
    CONF_TURN_ON_ATTRIBUTE_POLICY,
    CONF_TURN_ON_TRANSITION_ENABLE,
    CONF_TURN_ON_TRANSITION_SECONDS,
    CONF_UPDATE_INTERVAL_SECONDS,
    CONF_WINTER_HOLD_ENABLE,
    CONF_WINTER_HOLD_UNTIL,
    CONF_WINTER_SEASON_ENTITY,
    DEFAULT_ADAPTATION_TRANSITION_SECONDS,
    DEFAULT_BRIGHTNESS_TOLERANCE_PCT,
    DEFAULT_CALCULATION_MODE,
    DEFAULT_CURVE_SHAPE,
    DEFAULT_CUSTOM_TRIGGER_BYPASS_OVERRIDE,
    DEFAULT_EXCLUDE_HIDDEN,
    DEFAULT_INTERCEPT_TURN_ON,
    DEFAULT_KELVIN_TOLERANCE,
    DEFAULT_MANUAL_OVERRIDE_DETECTION,
    DEFAULT_MANUAL_OVERRIDE_POLICY,
    DEFAULT_MAX_BRIGHTNESS_PCT,
    DEFAULT_MAX_ELEVATION,
    DEFAULT_MAX_KELVIN,
    DEFAULT_MIN_BRIGHTNESS_PCT,
    DEFAULT_MIN_ELEVATION,
    DEFAULT_MIN_KELVIN,
    DEFAULT_NAME,
    DEFAULT_OFF_CLEAR_DELAY_SECONDS,
    DEFAULT_PAUSE_STATES,
    DEFAULT_RELOAD_PRESERVE_RGB,
    DEFAULT_SLEEP_BRIGHTNESS_PCT,
    DEFAULT_SLEEP_COLOR_MODE,
    DEFAULT_SLEEP_KELVIN,
    DEFAULT_SLEEP_NON_RGB_POLICY,
    DEFAULT_SLEEP_RGB_COLOR,
    DEFAULT_SLEEP_STATES,
    DEFAULT_SLEEP_TURN_ON_TRANSITION_SECONDS,
    DEFAULT_SPLIT_DELAY_MS,
    DEFAULT_TIME_EVENING_END,
    DEFAULT_TIME_MORNING_START,
    DEFAULT_TIME_PEAK_END,
    DEFAULT_TIME_PEAK_START,
    DEFAULT_TURN_ON_ATTRIBUTE_POLICY,
    DEFAULT_TURN_ON_TRANSITION_ENABLE,
    DEFAULT_TURN_ON_TRANSITION_SECONDS,
    DEFAULT_UPDATE_INTERVAL_SECONDS,
    DEFAULT_WINTER_HOLD_ENABLE,
    DEFAULT_WINTER_HOLD_UNTIL,
    EXPLICIT_BRIGHTNESS_KEYS,
    EXPLICIT_KELVIN_KEYS,
    EXPLICIT_RGB_KEYS,
    MIN_BRIGHTNESS_UPDATE_DELTA,
    MIN_KELVIN_UPDATE_DELTA,
    MODE_TIME,
    OVERRIDE_STOP_ALL,
    PERIODIC_TRANSITION_INTERVAL_RATIO,
    POLICY_IGNORE_TURN_ON,
    POLICY_KEEP_EXPLICIT,
    POLICY_STRICT_PRESERVE,
    RECENT_INTERCEPT_WINDOW_SECONDS,
    RGB_COLOR_MODES,
    SLEEP_NON_RGB_BRIGHTNESS_ONLY,
    SLEEP_NON_RGB_SKIP,
    SUBENTRY_TYPE_DYNAMIC_SCENE,
    TRANSITION_GRACE_SECONDS,
    UNAVAILABLE_STATES,
)
from .dynamic_scenes import DynamicSceneConfig, DynamicSceneController
from .interceptor import DynamicLightingHub
from .targets import ResolvedTargets, TARGET_KEYS, resolve_profile_targets

_LOGGER = logging.getLogger(__name__)


def _parse_states_list(raw: Any, default: list[str]) -> tuple[str, ...]:
    """Normalize a list or comma-separated string of state values."""
    if raw is None:
        return tuple(default)
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",") if part.strip()]
        return tuple(items)
    if isinstance(raw, (list, tuple, set)):
        return tuple(str(item).strip() for item in raw if str(item).strip())
    return tuple(default)


def _parse_rgb_tuple(raw: Any) -> tuple[int, int, int]:
    """Normalize an RGB color sequence into a 3-tuple of ints in 0..255."""
    if isinstance(raw, (list, tuple)) and len(raw) >= 3:
        return (
            max(0, min(255, int(raw[0]))),
            max(0, min(255, int(raw[1]))),
            max(0, min(255, int(raw[2]))),
        )
    return (
        DEFAULT_SLEEP_RGB_COLOR[0],
        DEFAULT_SLEEP_RGB_COLOR[1],
        DEFAULT_SLEEP_RGB_COLOR[2],
    )


def _clean_optional_entity(raw: Any) -> str | None:
    """Normalize an optional entity selector value to str or None."""
    if isinstance(raw, str):
        cleaned = raw.strip()
        return cleaned if cleaned else None
    return None


def _freeze_value(value: Any) -> Any:
    """Convert nested containers into hashable tuples for payload batching keys."""
    if isinstance(value, list):
        return tuple(_freeze_value(item) for item in value)
    if isinstance(value, dict):
        return tuple(sorted((k, _freeze_value(v)) for k, v in value.items()))
    return value


def _payload_batch_key(payload: Mapping[str, Any]) -> tuple[Any, ...]:
    """Create a canonical hashable key representing an exact light.turn_on payload."""
    return tuple(sorted((k, _freeze_value(v)) for k, v in payload.items()))


@dataclass(frozen=True, slots=True)
class DynamicLightingConfig:
    """Complete immutable configuration for a single dynamic lighting profile."""

    name: str = DEFAULT_NAME
    target: dict[str, Any] = field(default_factory=dict)
    exclude_target: dict[str, Any] = field(default_factory=dict)
    exclude_hidden: bool = DEFAULT_EXCLUDE_HIDDEN
    split_target: dict[str, Any] = field(default_factory=dict)
    split_delay_ms: int = DEFAULT_SPLIT_DELAY_MS
    no_transition_target: dict[str, Any] = field(default_factory=dict)
    intercept_turn_on: bool = DEFAULT_INTERCEPT_TURN_ON

    calculation_mode: str = DEFAULT_CALCULATION_MODE
    curve_shape: str = DEFAULT_CURVE_SHAPE
    min_kelvin: int = DEFAULT_MIN_KELVIN
    max_kelvin: int = DEFAULT_MAX_KELVIN
    min_brightness_pct: int = DEFAULT_MIN_BRIGHTNESS_PCT
    max_brightness_pct: int = DEFAULT_MAX_BRIGHTNESS_PCT
    time_morning_start: str = DEFAULT_TIME_MORNING_START
    time_peak_start: str = DEFAULT_TIME_PEAK_START
    time_peak_end: str = DEFAULT_TIME_PEAK_END
    time_evening_end: str = DEFAULT_TIME_EVENING_END
    min_elevation: float = DEFAULT_MIN_ELEVATION
    max_elevation: float = DEFAULT_MAX_ELEVATION
    winter_hold_enable: bool = DEFAULT_WINTER_HOLD_ENABLE
    winter_hold_until: str = DEFAULT_WINTER_HOLD_UNTIL
    winter_season_entity: str | None = None
    update_interval_seconds: int = DEFAULT_UPDATE_INTERVAL_SECONDS

    sleep_entity: str | None = None
    sleep_states: tuple[str, ...] = tuple(DEFAULT_SLEEP_STATES)
    sleep_color_mode: str = DEFAULT_SLEEP_COLOR_MODE
    sleep_kelvin: int = DEFAULT_SLEEP_KELVIN
    sleep_rgb_color: tuple[int, int, int] = (255, 0, 0)
    sleep_brightness_pct: int = DEFAULT_SLEEP_BRIGHTNESS_PCT
    sleep_turn_on_transition_seconds: float = DEFAULT_SLEEP_TURN_ON_TRANSITION_SECONDS
    sleep_non_rgb_policy: str = DEFAULT_SLEEP_NON_RGB_POLICY
    sleep_exclude_target: dict[str, Any] = field(default_factory=dict)

    turn_on_attribute_policy: str = DEFAULT_TURN_ON_ATTRIBUTE_POLICY
    turn_on_transition_enable: bool = DEFAULT_TURN_ON_TRANSITION_ENABLE
    turn_on_transition_seconds: float = DEFAULT_TURN_ON_TRANSITION_SECONDS
    adaptation_transition_seconds: float = DEFAULT_ADAPTATION_TRANSITION_SECONDS
    manual_override_detection: bool = DEFAULT_MANUAL_OVERRIDE_DETECTION
    brightness_tolerance_pct: int = DEFAULT_BRIGHTNESS_TOLERANCE_PCT
    kelvin_tolerance: int = DEFAULT_KELVIN_TOLERANCE
    manual_override_policy: str = DEFAULT_MANUAL_OVERRIDE_POLICY
    off_clear_delay_seconds: float = DEFAULT_OFF_CLEAR_DELAY_SECONDS
    reload_preserve_rgb: bool = DEFAULT_RELOAD_PRESERVE_RGB
    custom_trigger_bypass_override: bool = DEFAULT_CUSTOM_TRIGGER_BYPASS_OVERRIDE

    pause_entity: str | None = None
    pause_states: tuple[str, ...] = tuple(DEFAULT_PAUSE_STATES)
    presence_entity: str | None = None

    @classmethod
    def from_mappings(
        cls, data: Mapping[str, Any], options: Mapping[str, Any]
    ) -> DynamicLightingConfig:
        """Build DynamicLightingConfig by merging ConfigEntry data and options."""
        merged: dict[str, Any] = {**data, **options}
        return cls(
            name=str(merged.get(CONF_NAME, DEFAULT_NAME)).strip() or DEFAULT_NAME,
            target=dict(merged.get(CONF_TARGET) or {}),
            exclude_target=dict(merged.get(CONF_EXCLUDE_TARGET) or {}),
            exclude_hidden=bool(merged.get(CONF_EXCLUDE_HIDDEN, DEFAULT_EXCLUDE_HIDDEN)),
            split_target=dict(merged.get(CONF_SPLIT_TARGET) or {}),
            split_delay_ms=max(0, int(merged.get(CONF_SPLIT_DELAY_MS, DEFAULT_SPLIT_DELAY_MS))),
            no_transition_target=dict(merged.get(CONF_NO_TRANSITION_TARGET) or {}),
            intercept_turn_on=bool(
                merged.get(CONF_INTERCEPT_TURN_ON, DEFAULT_INTERCEPT_TURN_ON)
            ),
            calculation_mode=str(
                merged.get(CONF_CALCULATION_MODE, DEFAULT_CALCULATION_MODE)
            ),
            curve_shape=str(merged.get(CONF_CURVE_SHAPE, DEFAULT_CURVE_SHAPE)),
            min_kelvin=int(merged.get(CONF_MIN_KELVIN, DEFAULT_MIN_KELVIN)),
            max_kelvin=int(merged.get(CONF_MAX_KELVIN, DEFAULT_MAX_KELVIN)),
            min_brightness_pct=int(
                merged.get(CONF_MIN_BRIGHTNESS_PCT, DEFAULT_MIN_BRIGHTNESS_PCT)
            ),
            max_brightness_pct=int(
                merged.get(CONF_MAX_BRIGHTNESS_PCT, DEFAULT_MAX_BRIGHTNESS_PCT)
            ),
            time_morning_start=str(
                merged.get(CONF_TIME_MORNING_START, DEFAULT_TIME_MORNING_START)
            ),
            time_peak_start=str(
                merged.get(CONF_TIME_PEAK_START, DEFAULT_TIME_PEAK_START)
            ),
            time_peak_end=str(merged.get(CONF_TIME_PEAK_END, DEFAULT_TIME_PEAK_END)),
            time_evening_end=str(
                merged.get(CONF_TIME_EVENING_END, DEFAULT_TIME_EVENING_END)
            ),
            min_elevation=float(
                merged.get(CONF_MIN_ELEVATION, DEFAULT_MIN_ELEVATION)
            ),
            max_elevation=float(
                merged.get(CONF_MAX_ELEVATION, DEFAULT_MAX_ELEVATION)
            ),
            winter_hold_enable=bool(
                merged.get(CONF_WINTER_HOLD_ENABLE, DEFAULT_WINTER_HOLD_ENABLE)
            ),
            winter_hold_until=str(
                merged.get(CONF_WINTER_HOLD_UNTIL, DEFAULT_WINTER_HOLD_UNTIL)
            ),
            winter_season_entity=_clean_optional_entity(
                merged.get(CONF_WINTER_SEASON_ENTITY)
            ),
            update_interval_seconds=max(
                10,
                int(
                    merged.get(
                        CONF_UPDATE_INTERVAL_SECONDS, DEFAULT_UPDATE_INTERVAL_SECONDS
                    )
                ),
            ),
            sleep_entity=_clean_optional_entity(merged.get(CONF_SLEEP_ENTITY)),
            sleep_states=_parse_states_list(
                merged.get(CONF_SLEEP_STATES), DEFAULT_SLEEP_STATES
            ),
            sleep_color_mode=str(
                merged.get(CONF_SLEEP_COLOR_MODE, DEFAULT_SLEEP_COLOR_MODE)
            ),
            sleep_kelvin=int(merged.get(CONF_SLEEP_KELVIN, DEFAULT_SLEEP_KELVIN)),
            sleep_rgb_color=_parse_rgb_tuple(merged.get(CONF_SLEEP_RGB_COLOR)),
            sleep_brightness_pct=int(
                merged.get(CONF_SLEEP_BRIGHTNESS_PCT, DEFAULT_SLEEP_BRIGHTNESS_PCT)
            ),
            sleep_turn_on_transition_seconds=float(
                merged.get(
                    CONF_SLEEP_TURN_ON_TRANSITION_SECONDS,
                    DEFAULT_SLEEP_TURN_ON_TRANSITION_SECONDS,
                )
            ),
            sleep_non_rgb_policy=str(
                merged.get(CONF_SLEEP_NON_RGB_POLICY, DEFAULT_SLEEP_NON_RGB_POLICY)
            ),
            sleep_exclude_target=dict(merged.get(CONF_SLEEP_EXCLUDE_TARGET) or {}),
            turn_on_attribute_policy=str(
                merged.get(
                    CONF_TURN_ON_ATTRIBUTE_POLICY, DEFAULT_TURN_ON_ATTRIBUTE_POLICY
                )
            ),
            turn_on_transition_enable=bool(
                merged.get(
                    CONF_TURN_ON_TRANSITION_ENABLE, DEFAULT_TURN_ON_TRANSITION_ENABLE
                )
            ),
            turn_on_transition_seconds=float(
                merged.get(
                    CONF_TURN_ON_TRANSITION_SECONDS, DEFAULT_TURN_ON_TRANSITION_SECONDS
                )
            ),
            adaptation_transition_seconds=float(
                merged.get(
                    CONF_ADAPTATION_TRANSITION_SECONDS,
                    DEFAULT_ADAPTATION_TRANSITION_SECONDS,
                )
            ),
            manual_override_detection=bool(
                merged.get(
                    CONF_MANUAL_OVERRIDE_DETECTION, DEFAULT_MANUAL_OVERRIDE_DETECTION
                )
            ),
            brightness_tolerance_pct=int(
                merged.get(
                    CONF_BRIGHTNESS_TOLERANCE_PCT, DEFAULT_BRIGHTNESS_TOLERANCE_PCT
                )
            ),
            kelvin_tolerance=int(
                merged.get(CONF_KELVIN_TOLERANCE, DEFAULT_KELVIN_TOLERANCE)
            ),
            manual_override_policy=str(
                merged.get(CONF_MANUAL_OVERRIDE_POLICY, DEFAULT_MANUAL_OVERRIDE_POLICY)
            ),
            off_clear_delay_seconds=max(
                0.0,
                float(
                    merged.get(
                        CONF_OFF_CLEAR_DELAY_SECONDS, DEFAULT_OFF_CLEAR_DELAY_SECONDS
                    )
                ),
            ),
            reload_preserve_rgb=bool(
                merged.get(CONF_RELOAD_PRESERVE_RGB, DEFAULT_RELOAD_PRESERVE_RGB)
            ),
            custom_trigger_bypass_override=bool(
                merged.get(
                    CONF_CUSTOM_TRIGGER_BYPASS_OVERRIDE,
                    DEFAULT_CUSTOM_TRIGGER_BYPASS_OVERRIDE,
                )
            ),
            pause_entity=_clean_optional_entity(merged.get(CONF_PAUSE_ENTITY)),
            pause_states=_parse_states_list(
                merged.get(CONF_PAUSE_STATES), DEFAULT_PAUSE_STATES
            ),
            presence_entity=_clean_optional_entity(merged.get(CONF_PRESENCE_ENTITY)),
        )

    def to_circadian_parameters(self) -> CircadianParameters:
        """Convert profile configuration to CircadianParameters."""
        return CircadianParameters(
            mode=self.calculation_mode,
            curve=self.curve_shape,
            min_kelvin=self.min_kelvin,
            max_kelvin=self.max_kelvin,
            min_brightness_pct=self.min_brightness_pct,
            max_brightness_pct=self.max_brightness_pct,
            time_morning_start=self.time_morning_start,
            time_peak_start=self.time_peak_start,
            time_peak_end=self.time_peak_end,
            time_evening_end=self.time_evening_end,
            min_elevation=self.min_elevation,
            max_elevation=self.max_elevation,
            winter_hold_enable=self.winter_hold_enable,
            winter_hold_until=self.winter_hold_until,
            sleep_color_mode=self.sleep_color_mode,
            sleep_kelvin=self.sleep_kelvin,
            sleep_rgb_color=self.sleep_rgb_color,
            sleep_brightness_pct=self.sleep_brightness_pct,
        )


@dataclass(slots=True)
class LightTracker:
    """In-memory manual override and range-aware transition state for one light."""

    brightness_overridden: bool = False
    color_overridden: bool = False
    transition_until: float = 0.0
    transition_start_brightness_pct: int | None = None
    transition_target_brightness_pct: int | None = None
    transition_start_kelvin: int | None = None
    transition_target_kelvin: int | None = None
    recent_intercept_until: float = 0.0
    off_clear_cancel: Callable[[], None] | None = None

    @property
    def is_overridden(self) -> bool:
        """Return True if either brightness or color is overridden."""
        return self.brightness_overridden or self.color_overridden

    def cancel_off_timer(self) -> None:
        """Cancel any pending off-clear timer."""
        if self.off_clear_cancel is not None:
            self.off_clear_cancel()
            self.off_clear_cancel = None

    def clear_overrides(self) -> bool:
        """Clear both override flags and return True if anything changed."""
        changed = self.brightness_overridden or self.color_overridden
        self.brightness_overridden = False
        self.color_overridden = False
        return changed

    def record_transition(
        self,
        *,
        now_mono: float,
        duration: float | None,
        start_brightness_pct: int | None,
        target_brightness_pct: int | None,
        start_kelvin: int | None,
        target_kelvin: int | None,
    ) -> None:
        """Record an active transition window and start/target bounds for range-aware drift checks."""
        self.transition_until = now_mono + (duration or 0.0) + TRANSITION_GRACE_SECONDS
        self.transition_start_brightness_pct = start_brightness_pct
        self.transition_target_brightness_pct = target_brightness_pct
        self.transition_start_kelvin = start_kelvin
        self.transition_target_kelvin = target_kelvin


def _light_capabilities(state: State | None) -> tuple[bool, bool, bool]:
    """Return (supports_brightness, supports_color_temp, supports_rgb) for a light state."""
    if state is None:
        return (True, True, False)
    modes = state.attributes.get("supported_color_modes") or []
    supports_rgb = any(mode in RGB_COLOR_MODES for mode in modes)
    supports_brightness = (
        "brightness" in modes
        or "color_temp" in modes
        or supports_rgb
        or "white" in modes
        or state.attributes.get("brightness") is not None
        or len(modes) == 0
    )
    supports_color_temp = (
        "color_temp" in modes
        or state.attributes.get("color_temp_kelvin") is not None
        or state.attributes.get("color_temp") is not None
        or len(modes) == 0
    )
    return (supports_brightness, supports_color_temp, supports_rgb)


def _current_light_values(
    state: State | None,
) -> tuple[int | None, int | None, bool]:
    """Return (brightness_pct, kelvin, is_active_rgb_mode) for a light state."""
    if state is None:
        return (None, None, False)
    raw_bri = state.attributes.get("brightness")
    brightness_pct = round(float(raw_bri) / 2.55) if raw_bri is not None else None

    kelvin: int | None = None
    raw_kelvin = state.attributes.get("color_temp_kelvin")
    if raw_kelvin is not None:
        kelvin = int(raw_kelvin)
    else:
        raw_mired = state.attributes.get("color_temp")
        if raw_mired is not None and float(raw_mired) > 0:
            kelvin = round(1_000_000.0 / float(raw_mired))

    color_mode = state.attributes.get("color_mode")
    is_active_rgb = color_mode in RGB_COLOR_MODES
    return (brightness_pct, kelvin, is_active_rgb)


class DynamicLightingManager:
    """Manages circadian calculation, interception, overrides, batching, and entities for a profile."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        config: DynamicLightingConfig,
        hub: DynamicLightingHub,
        entry: ConfigEntry | None = None,
    ) -> None:
        """Initialize the profile manager."""
        self.hass = hass
        self.entry_id = entry_id
        self.config = config
        self.hub = hub
        self._entry = entry

        # User-controlled switch states
        self.enabled: bool = True
        self.adapt_brightness: bool = True
        self.adapt_color: bool = True
        self.sleep_mode: bool = False

        self._resolved = ResolvedTargets(
            managed_lights=(),
            specificity={},
            split_lights=frozenset(),
            no_transition_lights=frozenset(),
            sleep_excluded_lights=frozenset(),
        )
        self._trackers: dict[str, LightTracker] = {}
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[Callable[[], None]] = []
        self._timer_unsub: Callable[[], None] | None = None
        self._started_unsub: Callable[[], None] | None = None
        self._stop_unsub: Callable[[], None] | None = None
        self._snapshot: CircadianSnapshot = self._compute_snapshot()
        self._paused: bool = False
        self._pause_reason: str | None = None
        self._stopping: bool = False
        self._internal_option_update: bool = False
        self.profile_device_id: str | None = None
        self.scene_controllers: dict[str, DynamicSceneController] = {}
        self._background_tasks: set[asyncio.Task[Any]] = set()

    @property
    def is_internal_option_update(self) -> bool:
        """Return True while options or subentries are being updated in place by CONFIG entities."""
        return self._internal_option_update

    def _is_stopping(self) -> bool:
        """Return True if this manager or Home Assistant Core is shutting down."""
        return self._stopping or bool(getattr(self.hass, "is_stopping", False))

    @property
    def profile_name(self) -> str:
        """Return display name for this profile."""
        return self.config.name

    @property
    def resolved_targets(self) -> ResolvedTargets:
        """Return cached resolved light targets and hardware group mappings."""
        return self._resolved

    @property
    def snapshot(self) -> CircadianSnapshot:
        """Return the latest computed circadian snapshot."""
        return self._snapshot

    @property
    def is_paused(self) -> bool:
        """Return True if the bound pause entity is currently in a pause state."""
        return self._paused

    @property
    def pause_reason(self) -> str | None:
        """Return the current bound pause state string if paused."""
        return self._pause_reason

    def async_add_listener(self, update_callback: Callable[[], None]) -> Callable[[], None]:
        """Register an entity listener for state updates."""
        self._listeners.append(update_callback)

        @callback
        def _remove() -> None:
            if update_callback in self._listeners:
                self._listeners.remove(update_callback)

        return _remove

    def _notify_listeners(self) -> None:
        """Notify all attached entities of state changes."""
        for listener in list(self._listeners):
            listener()

    def _create_background_task(self, coro: Any) -> None:
        """Schedule an async task safely and track it for clean shutdown."""
        task = self.hass.async_create_task(coro)
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    def get_overrides_map(self) -> dict[str, dict[str, bool]]:
        """Return a mapping of currently overridden lights and group members."""
        return {
            eid: {
                "brightness": tracker.brightness_overridden,
                "color": tracker.color_overridden,
            }
            for eid, tracker in sorted(self._trackers.items())
            if tracker.is_overridden
        }

    def get_active_transitions_map(self) -> dict[str, dict[str, Any]]:
        """Return diagnostic summary of lights currently inside an active transition window."""
        now_mono = time.monotonic()
        active: dict[str, dict[str, Any]] = {}
        for eid, tracker in sorted(self._trackers.items()):
            if tracker.transition_until > now_mono:
                active[eid] = {
                    "remaining_seconds": round(tracker.transition_until - now_mono, 1),
                    "start_brightness_pct": tracker.transition_start_brightness_pct,
                    "target_brightness_pct": tracker.transition_target_brightness_pct,
                    "start_kelvin": tracker.transition_start_kelvin,
                    "target_kelvin": tracker.transition_target_kelvin,
                }
        return active

    def _get_tracker(self, entity_id: str) -> LightTracker:
        """Get or create a LightTracker for entity_id."""
        tracker = self._trackers.get(entity_id)
        if tracker is None:
            tracker = LightTracker()
            self._trackers[entity_id] = tracker
        return tracker

    def _get_overridden_children(self, group_id: str) -> set[str]:
        """Return concrete member lights of a hardware group that are individually overridden."""
        members = self._resolved.group_to_members.get(group_id)
        if not members:
            return set()
        return {
            member_id
            for member_id in members
            if (tr := self._trackers.get(member_id)) is not None and tr.is_overridden
        }

    def _clear_children_overrides(self, group_id: str) -> bool:
        """Clear individual overrides for all members of a hardware group."""
        members = self._resolved.group_to_members.get(group_id)
        if not members:
            return False
        changed = False
        for member_id in members:
            tracker = self._trackers.get(member_id)
            if tracker is not None:
                tracker.cancel_off_timer()
                if tracker.clear_overrides():
                    changed = True
        return changed

    def _is_winter_active(self) -> bool:
        """Return True if winter hold is enabled and optional winter season matches."""
        if not self.config.winter_hold_enable:
            return False
        season_entity = self.config.winter_season_entity
        if not season_entity:
            return True
        state = self.hass.states.get(season_entity)
        if state is None or state.state in UNAVAILABLE_STATES:
            return False
        return state.state.lower() in ACTIVE_WINTER_STATES

    def _current_sun_elevation(self) -> float:
        """Read current solar elevation from sun.sun."""
        sun_state = self.hass.states.get("sun.sun")
        if sun_state is None:
            return 0.0
        elev = sun_state.attributes.get("elevation")
        try:
            return float(elev) if elev is not None else 0.0
        except (TypeError, ValueError):
            return 0.0

    def _compute_snapshot(self) -> CircadianSnapshot:
        """Compute current circadian snapshot from time, sun, winter, and sleep mode."""
        return calculate_circadian_snapshot(
            now=dt_util.now(),
            params=self.config.to_circadian_parameters(),
            sun_elevation=self._current_sun_elevation(),
            sleep_active=self.sleep_mode,
            winter_hold_active=self._is_winter_active(),
        )

    def _evaluate_pause_state(self) -> bool:
        """Evaluate bound pause entity and return True if pause status changed."""
        pause_entity = self.config.pause_entity
        new_paused = False
        new_reason: str | None = None
        if pause_entity and self.config.pause_states:
            state = self.hass.states.get(pause_entity)
            if state is not None and state.state in self.config.pause_states:
                new_paused = True
                new_reason = state.state
        changed = new_paused != self._paused or new_reason != self._pause_reason
        self._paused = new_paused
        self._pause_reason = new_reason
        return changed

    def _is_presence_active(self) -> bool:
        """Evaluate optional presence gating entity (used ONLY for periodic ticks)."""
        presence_entity = self.config.presence_entity
        if not presence_entity:
            return True
        state = self.hass.states.get(presence_entity)
        if state is None or state.state in UNAVAILABLE_STATES:
            return True
        if state.state.lower() in ACTIVE_PRESENCE_STATES:
            return True
        try:
            return int(float(state.state)) > 0
        except (TypeError, ValueError):
            return False

    def should_adapt_on_turn_on(self) -> bool:
        """Return True if active turn-on/toggle events should be adapted."""
        return (
            self.enabled
            and not self._paused
            and self.config.turn_on_attribute_policy != POLICY_IGNORE_TURN_ON
        )

    def refresh_targets(self) -> None:
        """Re-resolve managed lights, hardware groups, and quirk sets."""
        self._resolved = resolve_profile_targets(
            self.hass,
            target=self.config.target,
            exclude_target=self.config.exclude_target,
            exclude_hidden=self.config.exclude_hidden,
            split_target=self.config.split_target,
            no_transition_target=self.config.no_transition_target,
            sleep_exclude_target=self.config.sleep_exclude_target,
        )
        valid_tracked = set(self._resolved.managed_lights) | set(
            self._resolved.member_to_group.keys()
        )
        for stale_id in [eid for eid in self._trackers if eid not in valid_tracked]:
            tracker = self._trackers.pop(stale_id)
            tracker.cancel_off_timer()

        self.hub.recompute_ownership()
        self._notify_listeners()

    def _effective_managed_lights(self) -> list[str]:
        """Return managed lights owned by this profile, excluding sleep-excluded lights."""
        excluded = (
            self._resolved.sleep_excluded_lights if self.sleep_mode else frozenset()
        )
        return [
            eid
            for eid in self._resolved.managed_lights
            if eid not in excluded and self.hub.get_owner_entry_id(eid) == self.entry_id
        ]

    async def async_start(self) -> None:
        """Start listeners, periodic timer, target cache, and register with hub."""
        self.refresh_targets()
        self._evaluate_pause_state()

        if self.config.sleep_entity and self.config.sleep_states:
            sleep_state = self.hass.states.get(self.config.sleep_entity)
            if sleep_state is not None and sleep_state.state not in UNAVAILABLE_STATES:
                self.sleep_mode = sleep_state.state in self.config.sleep_states

        self._snapshot = self._compute_snapshot()
        self.hub.register_manager(self)

        self._unsubs.append(
            self.hass.bus.async_listen(
                EVENT_STATE_CHANGED, self._async_handle_state_changed
            )
        )
        for reg_event in (
            er.EVENT_ENTITY_REGISTRY_UPDATED,
            dr.EVENT_DEVICE_REGISTRY_UPDATED,
            ar.EVENT_AREA_REGISTRY_UPDATED,
        ):
            self._unsubs.append(
                self.hass.bus.async_listen(reg_event, self._handle_registry_updated)
            )

        # Stop periodic ticks immediately when Home Assistant starts shutting down
        self._stop_unsub = self.hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP, self._handle_ha_stop
        )

        # Post-startup resync once HA finishes loading ZHA/Hue/deCONZ groups
        if not getattr(self.hass, "is_running", True):
            self._started_unsub = self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, self._handle_ha_started
            )

        self._schedule_periodic_timer()
        self._init_scene_controllers()
        self._notify_listeners()

    def _init_scene_controllers(self) -> None:
        """Instantiate and start DynamicSceneController instances for configured subentries."""
        subentries = getattr(self._entry, "subentries", None) or {}
        for subentry_id, subentry in subentries.items():
            if getattr(subentry, "subentry_type", None) != SUBENTRY_TYPE_DYNAMIC_SCENE:
                continue
            data = getattr(subentry, "data", {}) or {}
            title = str(getattr(subentry, "title", None) or subentry_id)
            scene_config = DynamicSceneConfig.from_mapping(title, data)
            controller = DynamicSceneController(
                manager=self,
                subentry_id=subentry_id,
                config=scene_config,
            )
            controller.start()
            self.scene_controllers[subentry_id] = controller

    def sync_scene_subentries_from_entry(self) -> None:
        """Refresh existing DynamicSceneController configs from ConfigEntry.subentries."""
        subentries = getattr(self._entry, "subentries", None) or {}
        for subentry_id, controller in self.scene_controllers.items():
            subentry = subentries.get(subentry_id)
            if subentry is None:
                continue
            data = getattr(subentry, "data", {}) or {}
            title = str(getattr(subentry, "title", None) or subentry_id)
            controller.update_config(DynamicSceneConfig.from_mapping(title, data))

    async def async_update_scene_subentry_option(
        self,
        subentry_id: str,
        option_key: str,
        value: Any,
    ) -> None:
        """Persist a single live Dynamic Scene CONFIG entity value to ConfigSubentry.data."""
        controller = self.scene_controllers.get(subentry_id)
        if controller is None:
            return

        subentries = getattr(self._entry, "subentries", None) or {}
        subentry = subentries.get(subentry_id)
        if self._entry is not None and subentry is not None:
            updated_data = {**(getattr(subentry, "data", {}) or {}), option_key: value}
            self._internal_option_update = True
            try:
                updater = getattr(self.hass.config_entries, "async_update_subentry", None)
                if callable(updater):
                    updater(self._entry, subentry, data=updated_data)
                else:
                    subentry.data = updated_data
            finally:
                self._internal_option_update = False
            title = str(getattr(subentry, "title", None) or controller.name)
            controller.update_config(DynamicSceneConfig.from_mapping(title, updated_data))
        else:
            current_dict = {
                field_name: getattr(controller.config, field_name)
                for field_name in controller.config.__dataclass_fields__
            }
            current_dict[option_key] = value
            controller.update_config(
                DynamicSceneConfig.from_mapping(controller.name, current_dict)
            )

    @callback
    def _handle_ha_stop(self, _event: Event) -> None:
        """Halt periodic ticks and pending adaptations immediately on HA shutdown."""
        self._stop_unsub = None
        self._stopping = True
        if self._timer_unsub is not None:
            self._timer_unsub()
            self._timer_unsub = None
        for task in list(self._background_tasks):
            task.cancel()

    @callback
    def _handle_ha_started(self, _event: Event) -> None:
        """Re-resolve hardware groups and sync already-on lights after HA startup completes."""
        self._started_unsub = None
        self.refresh_targets()
        self._evaluate_pause_state()
        self._snapshot = self._compute_snapshot()
        self._notify_listeners()
        if self.enabled and not self._paused:
            self._create_background_task(
                self.async_apply(is_reload=True, reset_overrides=False)
            )

    def _schedule_periodic_timer(self) -> None:
        """Start or restart the periodic circadian evaluation timer."""
        if self._timer_unsub is not None:
            self._timer_unsub()
            self._timer_unsub = None
        self._timer_unsub = async_track_time_interval(
            self.hass,
            self._async_handle_periodic_tick,
            timedelta(seconds=self.config.update_interval_seconds),
        )

    async def async_shutdown(self) -> None:
        """Stop all listeners, timers, pending tasks, and unregister from hub."""
        self._stopping = True
        if self._timer_unsub is not None:
            self._timer_unsub()
            self._timer_unsub = None
        if self._started_unsub is not None:
            self._started_unsub()
            self._started_unsub = None
        if self._stop_unsub is not None:
            self._stop_unsub()
            self._stop_unsub = None
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        for tracker in self._trackers.values():
            tracker.cancel_off_timer()
        for controller in list(self.scene_controllers.values()):
            await controller.async_shutdown()
        self.scene_controllers.clear()
        for task in list(self._background_tasks):
            task.cancel()
        if self._background_tasks:
            await asyncio.gather(*self._background_tasks, return_exceptions=True)
        self._background_tasks.clear()
        self.hub.unregister_manager(self.entry_id)

    def update_config(self, new_config: DynamicLightingConfig) -> None:
        """Apply updated options/reconfigure settings live without losing overrides."""
        interval_changed = (
            new_config.update_interval_seconds != self.config.update_interval_seconds
        )
        self.config = new_config
        self.refresh_targets()
        self._evaluate_pause_state()
        self._snapshot = self._compute_snapshot()
        self.hub.reconcile_interceptor()
        if interval_changed:
            self._schedule_periodic_timer()
        self._init_scene_controllers()
        self._notify_listeners()

    def _init_scene_controllers(self) -> None:
        """Instantiate and start DynamicSceneController instances for configured subentries."""
        subentries = getattr(self._entry, "subentries", None) or {}
        for subentry_id, subentry in subentries.items():
            if getattr(subentry, "subentry_type", None) != SUBENTRY_TYPE_DYNAMIC_SCENE:
                continue
            data = getattr(subentry, "data", {}) or {}
            title = str(getattr(subentry, "title", None) or subentry_id)
            scene_config = DynamicSceneConfig.from_mapping(title, data)
            controller = DynamicSceneController(
                manager=self,
                subentry_id=subentry_id,
                config=scene_config,
            )
            controller.start()
            self.scene_controllers[subentry_id] = controller

    def sync_scene_subentries_from_entry(self) -> None:
        """Refresh existing DynamicSceneController configs from ConfigEntry.subentries."""
        subentries = getattr(self._entry, "subentries", None) or {}
        for subentry_id, controller in self.scene_controllers.items():
            subentry = subentries.get(subentry_id)
            if subentry is None:
                continue
            data = getattr(subentry, "data", {}) or {}
            title = str(getattr(subentry, "title", None) or subentry_id)
            controller.update_config(DynamicSceneConfig.from_mapping(title, data))

    async def async_update_scene_subentry_option(
        self,
        subentry_id: str,
        option_key: str,
        value: Any,
    ) -> None:
        """Persist a single live Dynamic Scene CONFIG entity value to ConfigSubentry.data."""
        controller = self.scene_controllers.get(subentry_id)
        if controller is None:
            return

        subentries = getattr(self._entry, "subentries", None) or {}
        subentry = subentries.get(subentry_id)
        if self._entry is not None and subentry is not None:
            updated_data = {**(getattr(subentry, "data", {}) or {}), option_key: value}
            self._internal_option_update = True
            try:
                updater = getattr(self.hass.config_entries, "async_update_subentry", None)
                if callable(updater):
                    updater(self._entry, subentry, data=updated_data)
                else:
                    subentry.data = updated_data
            finally:
                self._internal_option_update = False
            title = str(getattr(subentry, "title", None) or controller.name)
            controller.update_config(DynamicSceneConfig.from_mapping(title, updated_data))
        else:
            current_dict = {
                field_name: getattr(controller.config, field_name)
                for field_name in controller.config.__dataclass_fields__
            }
            current_dict[option_key] = value
            controller.update_config(
                DynamicSceneConfig.from_mapping(controller.name, current_dict)
            )

    async def async_update_option(
        self,
        option_key: str,
        value: Any,
        *,
        apply_now: bool = True,
    ) -> None:
        """Persist a single CONFIG entity value to ConfigEntry.options and adapt live."""
        if self._entry is not None:
            updated_options = {**self._entry.options, option_key: value}
            self.hass.config_entries.async_update_entry(
                self._entry, options=updated_options
            )
            # Update config immediately in case update listener runs asynchronously
            new_config = DynamicLightingConfig.from_mappings(
                self._entry.data, updated_options
            )
            self.update_config(new_config)
        else:
            current_dict = {
                field_name: getattr(self.config, field_name)
                for field_name in self.config.__dataclass_fields__
            }
            current_dict[option_key] = value
            self.update_config(DynamicLightingConfig.from_mappings(current_dict, {}))

        if apply_now and self.enabled and not self._paused:
            fast_transition = min(self.config.adaptation_transition_seconds, 1.0)
            await self.async_apply(
                is_mode_transition=True,
                reset_overrides=False,
                transition=fast_transition,
            )

    # --- User switch mutations ---

    async def async_set_enabled(self, enabled: bool, *, apply_now: bool = True) -> None:
        """Enable or disable this profile."""
        if self.enabled == enabled:
            return
        self.enabled = enabled
        self._notify_listeners()
        if enabled and apply_now and not self._paused:
            await self.async_apply(
                is_mode_transition=True,
                reset_overrides=False,
            )

    async def async_set_adapt_brightness(
        self, adapt_brightness: bool, *, apply_now: bool = True
    ) -> None:
        """Toggle adaptive brightness control."""
        if self.adapt_brightness == adapt_brightness:
            return
        self.adapt_brightness = adapt_brightness
        self._notify_listeners()
        if adapt_brightness and apply_now and self.enabled and not self._paused:
            await self.async_apply(is_mode_transition=True, reset_overrides=False)

    async def async_set_adapt_color(
        self, adapt_color: bool, *, apply_now: bool = True
    ) -> None:
        """Toggle adaptive color temperature and sleep RGB control."""
        if self.adapt_color == adapt_color:
            return
        self.adapt_color = adapt_color
        self._notify_listeners()
        if adapt_color and apply_now and self.enabled and not self._paused:
            await self.async_apply(is_mode_transition=True, reset_overrides=False)

    async def async_set_sleep_mode(
        self, sleep_mode: bool, *, apply_now: bool = True
    ) -> None:
        """Toggle sleep mode (last-writer-wins with bound sleep entity)."""
        if self.sleep_mode == sleep_mode:
            return
        self.sleep_mode = sleep_mode
        self._snapshot = self._compute_snapshot()
        self._notify_listeners()
        if apply_now and self.enabled and not self._paused:
            await self.async_apply(
                is_mode_transition=True,
                reset_overrides=False,
            )

    # --- Manual override controls ---

    def set_manual_control(
        self,
        entity_ids: list[str] | None,
        *,
        brightness: bool | None = None,
        color: bool | None = None,
    ) -> list[str]:
        """Set or clear manual override locks for specific lights or all managed lights."""
        valid_entities = set(self._resolved.managed_lights) | set(
            self._resolved.member_to_group.keys()
        )
        if entity_ids is not None:
            targets = [eid for eid in entity_ids if eid in valid_entities]
        else:
            targets = sorted(valid_entities)

        changed = False
        for entity_id in targets:
            tracker = self._get_tracker(entity_id)
            if brightness is not None and tracker.brightness_overridden != brightness:
                tracker.brightness_overridden = brightness
                changed = True
            if color is not None and tracker.color_overridden != color:
                tracker.color_overridden = color
                changed = True
            # Clearing a hardware group also clears its individual member overrides
            if (
                brightness is False
                and color is False
                and entity_id in self._resolved.group_to_members
            ):
                if self._clear_children_overrides(entity_id):
                    changed = True

        if changed:
            self._notify_listeners()
        return targets

    async def async_reset_manual_control(
        self,
        entity_ids: list[str] | None = None,
        *,
        apply_after_reset: bool = True,
    ) -> list[str]:
        """Clear manual overrides for specified lights (or all) and optionally re-adapt."""
        cleared = self.set_manual_control(entity_ids, brightness=False, color=False)
        if apply_after_reset and self.enabled and not self._paused:
            await self.async_apply(
                entity_ids=cleared if entity_ids is not None else None,
                reset_overrides=False,
                is_mode_transition=True,
            )
        return cleared

    # --- Registry & event handlers ---

    @callback
    def _handle_registry_updated(self, _event: Event) -> None:
        """Invalidate and recompute cached targets on HA registry mutations."""
        self.refresh_targets()

    async def _async_handle_periodic_tick(self, _now: Any) -> None:
        """Run periodic circadian calculation and background light adaptation."""
        if self._is_stopping():
            return
        previous_snapshot = self._snapshot
        self._snapshot = self._compute_snapshot()
        self._notify_listeners()
        if not self.enabled or self._paused:
            return
        if not self._is_presence_active():
            return
        await self.async_apply(is_periodic=True, previous_snapshot=previous_snapshot)

    @callback
    def _async_handle_state_changed(self, event: Event) -> None:
        """React to bound entity changes, solar elevation changes, and managed light events."""
        if self._is_stopping():
            return
        entity_id: str | None = event.data.get("entity_id")
        if not entity_id:
            return
        old_state: State | None = event.data.get("old_state")
        new_state: State | None = event.data.get("new_state")

        handled_bound_entity = False

        # 1. Bound sleep entity (last-writer-wins on state entry/exit)
        if self.config.sleep_entity and entity_id == self.config.sleep_entity:
            handled_bound_entity = True
            if new_state is not None and new_state.state not in UNAVAILABLE_STATES:
                was_sleep = (
                    old_state is not None
                    and old_state.state in self.config.sleep_states
                )
                now_sleep = new_state.state in self.config.sleep_states
                if was_sleep != now_sleep or old_state is None:
                    self._create_background_task(
                        self.async_set_sleep_mode(now_sleep, apply_now=True)
                    )

        # 2. Bound pause entity (independent binary pause state)
        if self.config.pause_entity and entity_id == self.config.pause_entity:
            handled_bound_entity = True
            was_paused = self._paused
            if self._evaluate_pause_state():
                self._notify_listeners()
                if was_paused and not self._paused and self.enabled:
                    self._create_background_task(
                        self.async_apply(is_mode_transition=True, reset_overrides=False)
                    )

        # 3. Bound winter season entity
        if (
            self.config.winter_season_entity
            and entity_id == self.config.winter_season_entity
        ):
            handled_bound_entity = True
            self._snapshot = self._compute_snapshot()
            self._notify_listeners()
            if self.enabled and not self._paused:
                self._create_background_task(
                    self.async_apply(is_mode_transition=True, reset_overrides=False)
                )

        # 4. Presence entity became active -> trigger a background sync
        if self.config.presence_entity and entity_id == self.config.presence_entity:
            handled_bound_entity = True
            if self._is_presence_active() and self.enabled and not self._paused:
                self._create_background_task(
                    self.async_apply(is_periodic=True, is_mode_transition=True)
                )

        if handled_bound_entity:
            return

        # 5. Solar elevation change (only relevant outside time mode)
        if entity_id == "sun.sun" and self.config.calculation_mode != MODE_TIME:
            old_elev = old_state.attributes.get("elevation") if old_state else None
            new_elev = new_state.attributes.get("elevation") if new_state else None
            if old_elev != new_elev:
                previous_snapshot = self._snapshot
                self._snapshot = self._compute_snapshot()
                self._notify_listeners()
                if self.enabled and not self._paused and self._is_presence_active():
                    self._create_background_task(
                        self.async_apply(
                            is_periodic=True, previous_snapshot=previous_snapshot
                        )
                    )
            return

        # 5b. Late-loading hardware group discovery (e.g. ZHA group publishing group_entities after boot)
        if (
            entity_id.startswith("light.")
            and new_state is not None
            and new_state.attributes.get("group_entities")
            and entity_id not in self._resolved.group_to_members
        ):
            self.refresh_targets()

        # 6. Managed lights AND individual members of owned hardware groups
        is_direct_managed = (
            entity_id in self._resolved.managed_lights
            and self.hub.get_owner_entry_id(entity_id) == self.entry_id
        )
        parent_group = self._resolved.member_to_group.get(entity_id)
        is_managed_group_member = (
            parent_group is not None
            and self.hub.get_owner_entry_id(parent_group) == self.entry_id
        )
        if not is_direct_managed and not is_managed_group_member:
            return

        # Lights currently animated by a Dynamic Scene are owned by the scene engine
        if self.hub.is_light_owned_by_dynamic_scene(entity_id):
            return

        tracker = self._get_tracker(entity_id)
        old_val = old_state.state if old_state is not None else None
        new_val = new_state.state if new_state is not None else None

        # 6a. Light turned off -> schedule per-light off-clear timer
        if new_val == "off":
            if tracker.is_overridden or (
                is_direct_managed and bool(self._get_overridden_children(entity_id))
            ):
                self._schedule_off_clear(entity_id, tracker)
            return

        # 6b. Light turned on -> cancel any pending off-clear timer
        if new_val == "on":
            tracker.cancel_off_timer()

        # Ignore our own outgoing commands
        if self.hub.is_own_context(event.context):
            return

        now_mono = time.monotonic()

        # If a hardware group entity updates because a single member is overridden, skip false group drift
        if is_direct_managed and self._get_overridden_children(entity_id):
            return

        # If a member updates right after its parent hardware group was intercepted/adapted, ignore echo
        if is_managed_group_member and parent_group is not None:
            parent_tracker = self._trackers.get(parent_group)
            if parent_tracker is not None and (
                now_mono < parent_tracker.recent_intercept_until
                or now_mono < parent_tracker.transition_until
            ):
                return

        # 6c. External / physical turn-on (off -> on) not already handled by interceptor
        if new_val == "on" and old_val != "on":
            if now_mono < tracker.recent_intercept_until:
                return
            if not self.should_adapt_on_turn_on():
                return
            if self.sleep_mode and entity_id in self._resolved.sleep_excluded_lights:
                return
            changed = tracker.clear_overrides()
            if is_direct_managed and self._clear_children_overrides(entity_id):
                changed = True
            if changed:
                self._notify_listeners()
            self._create_background_task(
                self.async_apply(
                    entity_ids=[entity_id],
                    is_turn_on=True,
                    reset_overrides=False,
                )
            )
            return

        # 6d. Light adjusted externally while already on -> range-aware drift check
        if (
            new_val == "on"
            and old_val == "on"
            and new_state is not None
            and self.enabled
            and not self._paused
            and self.config.manual_override_detection
            and now_mono >= tracker.recent_intercept_until
        ):
            if self._check_and_record_drift(entity_id, new_state, tracker, now_mono):
                self._notify_listeners()

    def _schedule_off_clear(self, entity_id: str, tracker: LightTracker) -> None:
        """Schedule an individual per-light timer to clear manual overrides after staying off."""
        tracker.cancel_off_timer()
        delay = self.config.off_clear_delay_seconds

        @callback
        def _clear_if_still_off(_now: Any) -> None:
            tracker.off_clear_cancel = None
            state = self.hass.states.get(entity_id)
            if state is not None and state.state == "off":
                changed = tracker.clear_overrides()
                if entity_id in self._resolved.group_to_members:
                    if self._clear_children_overrides(entity_id):
                        changed = True
                if changed:
                    self._notify_listeners()

        if delay <= 0:
            _clear_if_still_off(None)
        else:
            tracker.off_clear_cancel = async_call_later(
                self.hass, delay, _clear_if_still_off
            )

    def _check_and_record_drift(
        self,
        entity_id: str,
        state: State,
        tracker: LightTracker,
        now_mono: float,
        *,
        previous_snapshot: CircadianSnapshot | None = None,
    ) -> bool:
        """Compare live state against target (or active transition / prior snapshot) and record drift."""
        snapshot = self._snapshot
        _, supports_color_temp, supports_rgb = _light_capabilities(state)
        use_rgb = snapshot.is_sleep_rgb_active and supports_rgb
        current_bri, current_kelvin, is_active_rgb = _current_light_values(state)

        min_k = state.attributes.get("min_color_temp_kelvin")
        max_k = state.attributes.get("max_color_temp_kelvin")
        clamped_target_kelvin = clamp_kelvin(snapshot.color_temp_kelvin, min_k, max_k)
        clamped_prev_kelvin = (
            clamp_kelvin(previous_snapshot.color_temp_kelvin, min_k, max_k)
            if previous_snapshot is not None
            else None
        )

        in_transition = now_mono < tracker.transition_until
        bri_tol = self.config.brightness_tolerance_pct
        kelvin_tol = self.config.kelvin_tolerance

        # Brightness drift check (range-aware during active transitions; honors prior snapshot)
        brightness_drifted = False
        if self.adapt_brightness and current_bri is not None:
            if in_transition:
                if (
                    tracker.transition_start_brightness_pct is not None
                    and tracker.transition_target_brightness_pct is not None
                ):
                    low_bri = (
                        min(
                            tracker.transition_start_brightness_pct,
                            tracker.transition_target_brightness_pct,
                        )
                        - bri_tol
                    )
                    high_bri = (
                        max(
                            tracker.transition_start_brightness_pct,
                            tracker.transition_target_brightness_pct,
                        )
                        + bri_tol
                    )
                    brightness_drifted = current_bri < low_bri or current_bri > high_bri
            else:
                matches_prev_bri = (
                    previous_snapshot is not None
                    and abs(current_bri - previous_snapshot.brightness_pct) <= bri_tol
                )
                brightness_drifted = (
                    not matches_prev_bri
                    and abs(current_bri - snapshot.brightness_pct) > bri_tol
                )

        # Color drift check (range-aware during active transitions; honors prior snapshot)
        color_drifted = False
        if self.adapt_color:
            if use_rgb:
                if not in_transition and (
                    not is_active_rgb
                    or not is_rgb_color_matching(
                        current_hs=state.attributes.get("hs_color"),
                        current_rgb=state.attributes.get("rgb_color"),
                        target_rgb=snapshot.rgb_color,
                    )
                ):
                    color_drifted = True
            else:
                if is_active_rgb:
                    color_drifted = True
                elif supports_color_temp and current_kelvin is not None:
                    if in_transition:
                        if (
                            tracker.transition_start_kelvin is not None
                            and tracker.transition_target_kelvin is not None
                        ):
                            low_k = (
                                min(
                                    tracker.transition_start_kelvin,
                                    tracker.transition_target_kelvin,
                                )
                                - kelvin_tol
                            )
                            high_k = (
                                max(
                                    tracker.transition_start_kelvin,
                                    tracker.transition_target_kelvin,
                                )
                                + kelvin_tol
                            )
                            color_drifted = (
                                current_kelvin < low_k or current_kelvin > high_k
                            )
                    else:
                        matches_prev_k = (
                            clamped_prev_kelvin is not None
                            and abs(current_kelvin - clamped_prev_kelvin) <= kelvin_tol
                        )
                        color_drifted = (
                            not matches_prev_k
                            and abs(current_kelvin - clamped_target_kelvin) > kelvin_tol
                        )

        changed = False
        if brightness_drifted and not tracker.brightness_overridden:
            tracker.brightness_overridden = True
            changed = True
        if color_drifted and not tracker.color_overridden:
            tracker.color_overridden = True
            changed = True
        return changed

    # --- Transition resolution helper ---

    def _resolve_transition(
        self,
        *,
        is_turn_on: bool,
        is_periodic: bool = False,
        explicit_transition: float | None = None,
    ) -> float | None:
        """Resolve effective transition duration in seconds (or None to omit)."""
        if explicit_transition is not None:
            return explicit_transition if explicit_transition > 0 else None
        if is_turn_on:
            if not self.config.turn_on_transition_enable:
                return None
            duration = (
                self.config.sleep_turn_on_transition_seconds
                if self.sleep_mode
                else self.config.turn_on_transition_seconds
            )
            return duration if duration > 0 else None
        duration = self.config.adaptation_transition_seconds
        if is_periodic:
            max_periodic = (
                float(self.config.update_interval_seconds)
                * PERIODIC_TRANSITION_INTERVAL_RATIO
            )
            duration = min(duration, max_periodic)
        return round(duration, 2) if duration > 0 else None

    # --- Intercepted zero-flash turn-on execution (with dynamic batching) ---

    async def async_handle_intercepted_turn_on(
        self, entity_ids: list[str], call: ServiceCall
    ) -> None:
        """Adapt intercepted light.turn_on targets in batched payload buckets."""
        self._snapshot = self._compute_snapshot()
        snapshot = self._snapshot
        raw_call_data = dict(call.data)

        nested_params = raw_call_data.get("params")
        call_data: dict[str, Any] = {
            k: v
            for k, v in raw_call_data.items()
            if k not in TARGET_KEYS and k not in ("target", "params")
        }
        if isinstance(nested_params, Mapping):
            call_data.update(nested_params)

        has_explicit_brightness = any(k in call_data for k in EXPLICIT_BRIGHTNESS_KEYS)
        has_explicit_kelvin = any(k in call_data for k in EXPLICIT_KELVIN_KEYS)
        has_explicit_rgb = any(k in call_data for k in EXPLICIT_RGB_KEYS)
        has_any_explicit = (
            has_explicit_brightness or has_explicit_kelvin or has_explicit_rgb
        )
        explicit_transition = (
            float(call_data["transition"])
            if "transition" in call_data and call_data["transition"] is not None
            else None
        )
        transition = self._resolve_transition(
            is_turn_on=True, explicit_transition=explicit_transition
        )

        policy = self.config.turn_on_attribute_policy
        base_extra = {k: v for k, v in call_data.items() if k != "transition"}

        now_mono = time.monotonic()
        overrides_changed = False

        standard_batches: dict[tuple[Any, ...], tuple[list[str], dict[str, Any]]] = {}
        split_batches: dict[
            tuple[Any, ...],
            tuple[list[str], dict[str, Any], dict[str, Any], float | None],
        ] = {}

        for entity_id in entity_ids:
            # Sleep-excluded lights pass through untouched
            if self.sleep_mode and entity_id in self._resolved.sleep_excluded_lights:
                pass_data = dict(base_extra)
                if explicit_transition is not None:
                    pass_data["transition"] = explicit_transition
                key = _payload_batch_key(pass_data)
                if key not in standard_batches:
                    standard_batches[key] = ([], pass_data)
                standard_batches[key][0].append(entity_id)
                continue

            tracker = self._get_tracker(entity_id)
            tracker.cancel_off_timer()
            tracker.recent_intercept_until = now_mono + RECENT_INTERCEPT_WINDOW_SECONDS

            # Bare turn-on clears existing manual overrides (and any child overrides if a hardware group)
            if not has_any_explicit:
                if tracker.clear_overrides():
                    overrides_changed = True
                if entity_id in self._resolved.group_to_members:
                    if self._clear_children_overrides(entity_id):
                        overrides_changed = True

            explicit_bri_lock = policy in (
                POLICY_KEEP_EXPLICIT,
                POLICY_STRICT_PRESERVE,
            ) and (
                has_explicit_brightness
                or (
                    policy == POLICY_STRICT_PRESERVE
                    and (has_explicit_kelvin or has_explicit_rgb)
                )
            )
            explicit_col_lock = policy in (
                POLICY_KEEP_EXPLICIT,
                POLICY_STRICT_PRESERVE,
            ) and (
                has_explicit_kelvin
                or has_explicit_rgb
                or (policy == POLICY_STRICT_PRESERVE and has_explicit_brightness)
            )

            if self.config.manual_override_detection:
                if explicit_bri_lock and not tracker.brightness_overridden:
                    tracker.brightness_overridden = True
                    overrides_changed = True
                if explicit_col_lock and not tracker.color_overridden:
                    tracker.color_overridden = True
                    overrides_changed = True

            eff_bri_override = tracker.brightness_overridden or explicit_bri_lock
            eff_col_override = tracker.color_overridden or explicit_col_lock
            stop_bri = eff_bri_override or (
                eff_col_override
                and self.config.manual_override_policy == OVERRIDE_STOP_ALL
            )
            stop_col = eff_col_override or (
                eff_bri_override
                and self.config.manual_override_policy == OVERRIDE_STOP_ALL
            )

            state = self.hass.states.get(entity_id)
            start_bri, start_kelvin, _ = _current_light_values(state)
            supports_bri, supports_ct, supports_rgb = _light_capabilities(state)
            use_rgb = snapshot.is_sleep_rgb_active and supports_rgb
            is_non_rgb_in_sleep_rgb = snapshot.is_sleep_rgb_active and not supports_rgb
            skip_non_rgb = (
                is_non_rgb_in_sleep_rgb
                and self.config.sleep_non_rgb_policy == SLEEP_NON_RGB_SKIP
            )
            skip_non_rgb_color = (
                is_non_rgb_in_sleep_rgb
                and self.config.sleep_non_rgb_policy
                in (SLEEP_NON_RGB_SKIP, SLEEP_NON_RGB_BRIGHTNESS_ONLY)
            )

            should_adapt_bri = (
                self.adapt_brightness
                and supports_bri
                and not stop_bri
                and not skip_non_rgb
            )
            should_adapt_col = (
                self.adapt_color
                and (supports_rgb if use_rgb else supports_ct)
                and not stop_col
                and not has_explicit_rgb
                and not skip_non_rgb_color
            )

            adapted_data = dict(base_extra)
            target_bri_sent: int | None = None
            target_kelvin_sent: int | None = None

            if should_adapt_bri:
                for key in EXPLICIT_BRIGHTNESS_KEYS:
                    adapted_data.pop(key, None)
                adapted_data["brightness_pct"] = snapshot.brightness_pct
                target_bri_sent = snapshot.brightness_pct

            if should_adapt_col:
                for key in EXPLICIT_KELVIN_KEYS | EXPLICIT_RGB_KEYS:
                    adapted_data.pop(key, None)
                if use_rgb:
                    adapted_data["rgb_color"] = snapshot.rgb_color
                else:
                    clamped_k = clamp_kelvin(
                        snapshot.color_temp_kelvin,
                        state.attributes.get("min_color_temp_kelvin") if state else None,
                        state.attributes.get("max_color_temp_kelvin") if state else None,
                    )
                    adapted_data["color_temp_kelvin"] = clamped_k
                    target_kelvin_sent = clamped_k

            is_no_transition = entity_id in self._resolved.no_transition_lights
            is_split = entity_id in self._resolved.split_lights
            eff_transition = None if is_no_transition else transition

            _LOGGER.debug(
                "Profile '%s' intercepted %s: explicit=(bri=%s,k=%s,rgb=%s) "
                "adapt=(bri=%s,col=%s) split=%s no_tr=%s payload=%s",
                self.profile_name,
                entity_id,
                has_explicit_brightness,
                has_explicit_kelvin,
                has_explicit_rgb,
                should_adapt_bri,
                should_adapt_col,
                is_split,
                is_no_transition,
                adapted_data,
            )

            tracker.record_transition(
                now_mono=now_mono,
                duration=eff_transition,
                start_brightness_pct=start_bri,
                target_brightness_pct=target_bri_sent,
                start_kelvin=start_kelvin,
                target_kelvin=target_kelvin_sent,
            )

            if is_split and should_adapt_bri and should_adapt_col:
                color_payload = (
                    {"rgb_color": snapshot.rgb_color}
                    if use_rgb
                    else {"color_temp_kelvin": adapted_data["color_temp_kelvin"]}
                )
                bri_payload = {"brightness_pct": snapshot.brightness_pct}
                s_key = (
                    _payload_batch_key(color_payload),
                    _payload_batch_key(bri_payload),
                    eff_transition,
                )
                if s_key not in split_batches:
                    split_batches[s_key] = ([], color_payload, bri_payload, eff_transition)
                split_batches[s_key][0].append(entity_id)
            else:
                if eff_transition is not None:
                    adapted_data["transition"] = eff_transition
                b_key = _payload_batch_key(adapted_data)
                if b_key not in standard_batches:
                    standard_batches[b_key] = ([], adapted_data)
                standard_batches[b_key][0].append(entity_id)

        if overrides_changed:
            self._notify_listeners()

        tasks: list[Any] = [
            self.hub.async_call_light_turn_on(
                batch_eids, payload, context=call.context
            )
            for batch_eids, payload in standard_batches.values()
        ]
        for batch_eids, color_p, bri_p, tr_val in split_batches.values():
            tasks.append(
                self._async_execute_split_batch(
                    entity_ids=batch_eids,
                    color_payload=color_p,
                    brightness_payload=bri_p,
                    transition=tr_val,
                    context=call.context,
                )
            )

        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for result in results:
                if isinstance(result, Exception):
                    _LOGGER.warning(
                        "Failed to apply intercepted adaptive turn-on in '%s': %s",
                        self.profile_name,
                        result,
                    )

    # --- General adaptation pipeline (with dynamic multicast->sibling fallback & batching) ---

    async def async_apply(
        self,
        *,
        entity_ids: list[str] | None = None,
        reset_overrides: bool = False,
        transition: float | None = None,
        adapt_brightness_override: bool | None = None,
        adapt_color_override: bool | None = None,
        is_periodic: bool = False,
        is_turn_on: bool = False,
        is_mode_transition: bool = False,
        is_reload: bool = False,
        previous_snapshot: CircadianSnapshot | None = None,
    ) -> int:
        """Evaluate candidate lights and apply circadian updates in batched buckets."""
        if self._is_stopping():
            return 0
        prior_snapshot = (
            previous_snapshot if previous_snapshot is not None else self._snapshot
        )
        self._snapshot = self._compute_snapshot()
        snapshot = self._snapshot

        effective_managed = self._effective_managed_lights()
        valid_members = set(self._resolved.member_to_group.keys())

        if entity_ids is not None:
            requested = set(entity_ids)
            base_candidates = [
                eid
                for eid in list(effective_managed) + sorted(valid_members)
                if eid in requested
                and (
                    is_turn_on
                    or (
                        (st := self.hass.states.get(eid)) is not None
                        and st.state == "on"
                    )
                )
            ]
        else:
            base_candidates = [
                eid
                for eid in effective_managed
                if (st := self.hass.states.get(eid)) is not None and st.state == "on"
            ]

        if not base_candidates:
            self._notify_listeners()
            return 0

        # Resolve hardware groups: clear child overrides on reset, or fall back to non-overridden siblings
        overrides_changed = False
        candidates: list[str] = []
        seen_candidates: set[str] = set()
        for entity_id in base_candidates:
            if entity_id in self._resolved.group_to_members:
                group_tracker = self._get_tracker(entity_id)
                if reset_overrides:
                    if self._clear_children_overrides(entity_id):
                        overrides_changed = True
                overridden_children = self._get_overridden_children(entity_id)
                if overridden_children and not group_tracker.is_overridden:
                    # Dynamic multicast -> unicast fallback for non-overridden active siblings
                    members = sorted(self._resolved.group_to_members[entity_id])
                    for child_id in members:
                        if child_id in overridden_children or child_id in seen_candidates:
                            continue
                        child_st = self.hass.states.get(child_id)
                        if child_st is not None and child_st.state == "on":
                            seen_candidates.add(child_id)
                            candidates.append(child_id)
                    continue
            if entity_id not in seen_candidates:
                seen_candidates.add(entity_id)
                candidates.append(entity_id)

        if not candidates:
            if overrides_changed or is_periodic:
                self._notify_listeners()
            return 0

        eff_adapt_bri = (
            self.adapt_brightness
            if adapt_brightness_override is None
            else adapt_brightness_override
        )
        eff_adapt_col = (
            self.adapt_color
            if adapt_color_override is None
            else adapt_color_override
        )
        eff_transition_base = self._resolve_transition(
            is_turn_on=is_turn_on,
            is_periodic=is_periodic,
            explicit_transition=transition,
        )
        bypass_drift = (
            is_reload
            or is_turn_on
            or reset_overrides
            or (is_mode_transition and self.config.custom_trigger_bypass_override)
        )

        now_mono = time.monotonic()
        standard_batches: dict[tuple[Any, ...], tuple[list[str], dict[str, Any]]] = {}
        split_batches: dict[
            tuple[Any, ...],
            tuple[list[str], dict[str, Any], dict[str, Any], float | None],
        ] = {}
        adjusted_count = 0

        for entity_id in candidates:
            if self.hub.is_light_owned_by_dynamic_scene(entity_id):
                continue
            state = self.hass.states.get(entity_id)
            if state is None:
                continue

            tracker = self._get_tracker(entity_id)
            supports_bri, supports_ct, supports_rgb = _light_capabilities(state)
            use_rgb = snapshot.is_sleep_rgb_active and supports_rgb
            current_bri, current_kelvin, is_active_rgb = _current_light_values(state)

            preserve_rgb = (
                (is_reload or reset_overrides)
                and self.config.reload_preserve_rgb
                and is_active_rgb
                and not use_rgb
            )

            if reset_overrides and not preserve_rgb:
                if tracker.clear_overrides():
                    overrides_changed = True

            # Range-aware drift detection on periodic ticks
            if not bypass_drift and self.config.manual_override_detection:
                if self._check_and_record_drift(
                    entity_id,
                    state,
                    tracker,
                    now_mono,
                    previous_snapshot=prior_snapshot,
                ):
                    overrides_changed = True

            eff_bri_override = tracker.brightness_overridden
            eff_col_override = tracker.color_overridden or preserve_rgb
            stop_bri = eff_bri_override or (
                eff_col_override
                and self.config.manual_override_policy == OVERRIDE_STOP_ALL
            )
            stop_col = eff_col_override or (
                eff_bri_override
                and self.config.manual_override_policy == OVERRIDE_STOP_ALL
            )

            clamped_kelvin = clamp_kelvin(
                snapshot.color_temp_kelvin,
                state.attributes.get("min_color_temp_kelvin"),
                state.attributes.get("max_color_temp_kelvin"),
            )
            bri_dev = (
                abs(current_bri - snapshot.brightness_pct)
                if current_bri is not None
                else 100
            )
            kelvin_dev = (
                abs(current_kelvin - clamped_kelvin)
                if current_kelvin is not None
                else 1000
            )
            rgb_matches = is_rgb_color_matching(
                current_hs=state.attributes.get("hs_color"),
                current_rgb=state.attributes.get("rgb_color"),
                target_rgb=snapshot.rgb_color,
            )

            force_send = is_reload or is_turn_on or is_mode_transition or reset_overrides
            needs_bri = (
                force_send
                or current_bri is None
                or bri_dev > MIN_BRIGHTNESS_UPDATE_DELTA
            )
            needs_col = (
                force_send
                or (use_rgb and (not is_active_rgb or not rgb_matches))
                or (
                    not use_rgb
                    and (
                        is_active_rgb
                        or current_kelvin is None
                        or kelvin_dev > MIN_KELVIN_UPDATE_DELTA
                    )
                )
            )

            is_non_rgb_in_sleep_rgb = snapshot.is_sleep_rgb_active and not supports_rgb
            skip_non_rgb = (
                is_non_rgb_in_sleep_rgb
                and self.config.sleep_non_rgb_policy == SLEEP_NON_RGB_SKIP
            )
            skip_non_rgb_col = (
                is_non_rgb_in_sleep_rgb
                and self.config.sleep_non_rgb_policy
                in (SLEEP_NON_RGB_SKIP, SLEEP_NON_RGB_BRIGHTNESS_ONLY)
            )

            should_bri = (
                needs_bri
                and eff_adapt_bri
                and supports_bri
                and not stop_bri
                and not skip_non_rgb
            )
            should_col = (
                needs_col
                and eff_adapt_col
                and (supports_rgb if use_rgb else supports_ct)
                and not stop_col
                and not skip_non_rgb_col
            )

            if not should_bri and not should_col:
                continue

            adjusted_count += 1
            is_no_transition = entity_id in self._resolved.no_transition_lights
            is_split = entity_id in self._resolved.split_lights
            eff_transition = None if is_no_transition else eff_transition_base

            tracker.record_transition(
                now_mono=now_mono,
                duration=eff_transition,
                start_brightness_pct=current_bri,
                target_brightness_pct=snapshot.brightness_pct if should_bri else None,
                start_kelvin=current_kelvin,
                target_kelvin=clamped_kelvin if (should_col and not use_rgb) else None,
            )

            if is_split and should_bri and should_col:
                color_payload = (
                    {"rgb_color": snapshot.rgb_color}
                    if use_rgb
                    else {"color_temp_kelvin": clamped_kelvin}
                )
                bri_payload = {"brightness_pct": snapshot.brightness_pct}
                s_key = (
                    _payload_batch_key(color_payload),
                    _payload_batch_key(bri_payload),
                    eff_transition,
                )
                if s_key not in split_batches:
                    split_batches[s_key] = ([], color_payload, bri_payload, eff_transition)
                split_batches[s_key][0].append(entity_id)
            else:
                payload: dict[str, Any] = {}
                if should_bri:
                    payload["brightness_pct"] = snapshot.brightness_pct
                if should_col:
                    if use_rgb:
                        payload["rgb_color"] = snapshot.rgb_color
                    else:
                        payload["color_temp_kelvin"] = clamped_kelvin
                if eff_transition is not None:
                    payload["transition"] = eff_transition
                b_key = _payload_batch_key(payload)
                if b_key not in standard_batches:
                    standard_batches[b_key] = ([], payload)
                standard_batches[b_key][0].append(entity_id)

        if overrides_changed or is_periodic:
            self._notify_listeners()

        tasks: list[Any] = [
            self.hub.async_call_light_turn_on(batch_eids, payload)
            for batch_eids, payload in standard_batches.values()
        ]
        for batch_eids, color_p, bri_p, tr_val in split_batches.values():
            tasks.append(
                self._async_execute_split_batch(
                    entity_ids=batch_eids,
                    color_payload=color_p,
                    brightness_payload=bri_p,
                    transition=tr_val,
                )
            )

        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for result in results:
                if isinstance(result, Exception):
                    _LOGGER.warning(
                        "Failed to apply adaptive update in '%s': %s",
                        self.profile_name,
                        result,
                    )
        return adjusted_count

    async def _async_execute_split_batch(
        self,
        *,
        entity_ids: list[str],
        color_payload: dict[str, Any],
        brightness_payload: dict[str, Any],
        transition: float | None,
        context: Context | None = None,
    ) -> None:
        """Send batched color then brightness commands for split-command fixtures."""
        await self.hub.async_call_light_turn_on(
            entity_ids, color_payload, context=context
        )
        if self.config.split_delay_ms > 0:
            await asyncio.sleep(self.config.split_delay_ms / 1000.0)
        bri_data = dict(brightness_payload)
        if transition is not None:
            bri_data["transition"] = transition
        await self.hub.async_call_light_turn_on(
            entity_ids, bri_data, context=context
        )
