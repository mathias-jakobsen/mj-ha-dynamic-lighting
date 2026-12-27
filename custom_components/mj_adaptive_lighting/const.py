"""Constants for the MJ Adaptive Lighting integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "mj_adaptive_lighting"
INTEGRATION_NAME = "MJ Adaptive Lighting"

PLATFORMS: list[Platform] = [
    Platform.SWITCH,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.TIME,
]

# Configuration & option keys
CONF_NAME = "name"
CONF_TARGET = "target"
CONF_EXCLUDE_TARGET = "exclude_target"
CONF_EXCLUDE_HIDDEN = "exclude_hidden"
CONF_SPLIT_TARGET = "split_target"
CONF_SPLIT_DELAY_MS = "split_delay_ms"
CONF_NO_TRANSITION_TARGET = "no_transition_target"
CONF_INTERCEPT_TURN_ON = "intercept_turn_on"

CONF_CALCULATION_MODE = "calculation_mode"
CONF_CURVE_SHAPE = "curve_shape"
CONF_MIN_KELVIN = "min_kelvin"
CONF_MAX_KELVIN = "max_kelvin"
CONF_MIN_BRIGHTNESS_PCT = "min_brightness_pct"
CONF_MAX_BRIGHTNESS_PCT = "max_brightness_pct"
CONF_TIME_MORNING_START = "time_morning_start"
CONF_TIME_PEAK_START = "time_peak_start"
CONF_TIME_PEAK_END = "time_peak_end"
CONF_TIME_EVENING_END = "time_evening_end"
CONF_MIN_ELEVATION = "min_elevation"
CONF_MAX_ELEVATION = "max_elevation"
CONF_WINTER_HOLD_ENABLE = "winter_hold_enable"
CONF_WINTER_HOLD_UNTIL = "winter_hold_until"
CONF_WINTER_SEASON_ENTITY = "winter_season_entity"
CONF_UPDATE_INTERVAL_SECONDS = "update_interval_seconds"

CONF_SLEEP_ENTITY = "sleep_entity"
CONF_SLEEP_STATES = "sleep_states"
CONF_SLEEP_COLOR_MODE = "sleep_color_mode"
CONF_SLEEP_KELVIN = "sleep_kelvin"
CONF_SLEEP_RGB_COLOR = "sleep_rgb_color"
CONF_SLEEP_BRIGHTNESS_PCT = "sleep_brightness_pct"
CONF_SLEEP_TURN_ON_TRANSITION_SECONDS = "sleep_turn_on_transition_seconds"
CONF_SLEEP_NON_RGB_POLICY = "sleep_non_rgb_policy"
CONF_SLEEP_EXCLUDE_TARGET = "sleep_exclude_target"

CONF_TURN_ON_ATTRIBUTE_POLICY = "turn_on_attribute_policy"
CONF_TURN_ON_TRANSITION_ENABLE = "turn_on_transition_enable"
CONF_TURN_ON_TRANSITION_SECONDS = "turn_on_transition_seconds"
CONF_ADAPTATION_TRANSITION_SECONDS = "adaptation_transition_seconds"
CONF_MANUAL_OVERRIDE_DETECTION = "manual_override_detection"
CONF_BRIGHTNESS_TOLERANCE_PCT = "brightness_tolerance_pct"
CONF_KELVIN_TOLERANCE = "kelvin_tolerance"
CONF_MANUAL_OVERRIDE_POLICY = "manual_override_policy"
CONF_OFF_CLEAR_DELAY_SECONDS = "off_clear_delay_seconds"
CONF_RELOAD_PRESERVE_RGB = "reload_preserve_rgb"
CONF_CUSTOM_TRIGGER_BYPASS_OVERRIDE = "custom_trigger_bypass_override"

CONF_PAUSE_ENTITY = "pause_entity"
CONF_PAUSE_STATES = "pause_states"
CONF_PRESENCE_ENTITY = "presence_entity"

# Calculation modes
MODE_TIME = "time"
MODE_SUN = "sun"
MODE_HYBRID_WINTER = "hybrid_winter"
CALCULATION_MODES = [MODE_TIME, MODE_HYBRID_WINTER, MODE_SUN]

# Curve shapes
CURVE_SINUSOIDAL = "sinusoidal"
CURVE_SIGMOID = "sigmoid"
CURVE_LINEAR = "linear"
CURVE_LOGARITHMIC = "logarithmic"
CURVE_QUINTIC = "quintic"
CURVE_SHAPES = [
    CURVE_SINUSOIDAL,
    CURVE_SIGMOID,
    CURVE_LINEAR,
    CURVE_LOGARITHMIC,
    CURVE_QUINTIC,
]

# Sleep color modes
SLEEP_COLOR_TEMP = "color_temp"
SLEEP_RGB_COLOR = "rgb_color"
SLEEP_COLOR_MODES = [SLEEP_COLOR_TEMP, SLEEP_RGB_COLOR]

# Sleep non-RGB light policies
SLEEP_NON_RGB_FALLBACK_KELVIN = "fallback_kelvin"
SLEEP_NON_RGB_BRIGHTNESS_ONLY = "brightness_only"
SLEEP_NON_RGB_SKIP = "skip"
SLEEP_NON_RGB_POLICIES = [
    SLEEP_NON_RGB_FALLBACK_KELVIN,
    SLEEP_NON_RGB_BRIGHTNESS_ONLY,
    SLEEP_NON_RGB_SKIP,
]

# Turn-on attribute policies
POLICY_KEEP_EXPLICIT = "keep_explicit"
POLICY_STRICT_PRESERVE = "strict_preserve"
POLICY_OVERWRITE_ALL = "overwrite_all"
POLICY_IGNORE_TURN_ON = "ignore_turn_on"
TURN_ON_POLICIES = [
    POLICY_KEEP_EXPLICIT,
    POLICY_STRICT_PRESERVE,
    POLICY_OVERWRITE_ALL,
    POLICY_IGNORE_TURN_ON,
]

# Manual override policies
OVERRIDE_STOP_ALL = "stop_all"
OVERRIDE_ADAPT_REMAINING = "adapt_remaining"
MANUAL_OVERRIDE_POLICIES = [
    OVERRIDE_STOP_ALL,
    OVERRIDE_ADAPT_REMAINING,
]

# Defaults
DEFAULT_NAME = "Adaptive lighting"
DEFAULT_EXCLUDE_HIDDEN = True
DEFAULT_SPLIT_DELAY_MS = 50
DEFAULT_INTERCEPT_TURN_ON = True

DEFAULT_CALCULATION_MODE = MODE_TIME
DEFAULT_CURVE_SHAPE = CURVE_SINUSOIDAL
DEFAULT_MIN_KELVIN = 2200
DEFAULT_MAX_KELVIN = 4000
DEFAULT_MIN_BRIGHTNESS_PCT = 10
DEFAULT_MAX_BRIGHTNESS_PCT = 100
DEFAULT_TIME_MORNING_START = "06:00:00"
DEFAULT_TIME_PEAK_START = "07:30:00"
DEFAULT_TIME_PEAK_END = "20:00:00"
DEFAULT_TIME_EVENING_END = "22:30:00"
DEFAULT_MIN_ELEVATION = -6.0
DEFAULT_MAX_ELEVATION = 45.0
DEFAULT_WINTER_HOLD_ENABLE = True
DEFAULT_WINTER_HOLD_UNTIL = "17:30:00"
DEFAULT_UPDATE_INTERVAL_SECONDS = 60

DEFAULT_SLEEP_STATES: list[str] = ["Night", "on"]
DEFAULT_SLEEP_COLOR_MODE = SLEEP_COLOR_TEMP
DEFAULT_SLEEP_KELVIN = 1800
DEFAULT_SLEEP_RGB_COLOR: list[int] = [255, 0, 0]
DEFAULT_SLEEP_BRIGHTNESS_PCT = 5
DEFAULT_SLEEP_TURN_ON_TRANSITION_SECONDS = 2.0
DEFAULT_SLEEP_NON_RGB_POLICY = SLEEP_NON_RGB_FALLBACK_KELVIN

DEFAULT_TURN_ON_ATTRIBUTE_POLICY = POLICY_KEEP_EXPLICIT
DEFAULT_TURN_ON_TRANSITION_ENABLE = True
DEFAULT_TURN_ON_TRANSITION_SECONDS = 0.4
DEFAULT_ADAPTATION_TRANSITION_SECONDS = 60.0
DEFAULT_MANUAL_OVERRIDE_DETECTION = True
DEFAULT_BRIGHTNESS_TOLERANCE_PCT = 15
DEFAULT_KELVIN_TOLERANCE = 350
DEFAULT_MANUAL_OVERRIDE_POLICY = OVERRIDE_STOP_ALL
DEFAULT_OFF_CLEAR_DELAY_SECONDS = 2.0
DEFAULT_RELOAD_PRESERVE_RGB = True
DEFAULT_CUSTOM_TRIGGER_BYPASS_OVERRIDE = True

DEFAULT_PAUSE_STATES: list[str] = ["Cleaning", "Vacation", "on"]

# Internal timing constants
TRANSITION_GRACE_SECONDS = 3.0
RECENT_INTERCEPT_WINDOW_SECONDS = 2.0
OWN_CONTEXT_TTL_SECONDS = 120.0
MAX_OWN_CONTEXTS = 500
MIN_BRIGHTNESS_UPDATE_DELTA = 1
MIN_KELVIN_UPDATE_DELTA = 25
SENSOR_KELVIN_ROUNDING_STEP = 5
PERIODIC_TRANSITION_INTERVAL_RATIO = 0.8

# Service names & attributes
SERVICE_APPLY = "apply"
SERVICE_RESET_MANUAL_CONTROL = "reset_manual_control"
SERVICE_SET_MANUAL_CONTROL = "set_manual_control"

ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_ENTITY_ID = "entity_id"
ATTR_RESET_OVERRIDES = "reset_overrides"
ATTR_TRANSITION = "transition"
ATTR_ADAPT_BRIGHTNESS = "adapt_brightness"
ATTR_ADAPT_COLOR = "adapt_color"
ATTR_BRIGHTNESS = "brightness"
ATTR_COLOR = "color"
ATTR_APPLY_AFTER_RESET = "apply_after_reset"

# Light attribute keys
EXPLICIT_BRIGHTNESS_KEYS = frozenset(
    {"brightness", "brightness_pct", "brightness_step", "brightness_step_pct"}
)
EXPLICIT_KELVIN_KEYS = frozenset({"color_temp", "color_temp_kelvin", "kelvin"})
EXPLICIT_RGB_KEYS = frozenset(
    {
        "rgb_color",
        "rgbw_color",
        "rgbww_color",
        "hs_color",
        "xy_color",
        "color_name",
        "profile",
        "effect",
    }
)
RGB_COLOR_MODES = frozenset({"hs", "rgb", "rgbw", "rgbww", "xy"})
ACTIVE_PRESENCE_STATES = frozenset({"on", "home", "occupied"})
ACTIVE_WINTER_STATES = frozenset({"winter", "on", "true"})
UNAVAILABLE_STATES = frozenset({"unknown", "unavailable"})
