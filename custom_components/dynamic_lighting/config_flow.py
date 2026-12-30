"""Config, reconfigure, and streamlined menu-driven options flows for Dynamic Lighting."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CALCULATION_MODES,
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
    CONF_SLEEP_COLOR_MODE,
    CONF_SLEEP_ENTITY,
    CONF_SLEEP_EXCLUDE_TARGET,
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
    CONF_UPDATE_INTERVAL_SECONDS,
    CONF_WINTER_HOLD_ENABLE,
    CONF_WINTER_SEASON_ENTITY,
    CURVE_SHAPES,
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
    DEFAULT_SLEEP_COLOR_MODE,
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
    DEFAULT_UPDATE_INTERVAL_SECONDS,
    DEFAULT_WINTER_HOLD_ENABLE,
    DOMAIN,
    MANUAL_OVERRIDE_POLICIES,
    SCENE_DIRECTIONS,
    SCENE_MODES,
    SCENE_OVERRIDE_POLICIES,
    SLEEP_COLOR_MODES,
    SLEEP_NON_RGB_POLICIES,
    SUBENTRY_TYPE_DYNAMIC_SCENE,
    TURN_ON_POLICIES,
    UNAVAILABLE_STATES,
)

TRIGGER_ENTITY_DOMAINS: list[str] = [
    "input_select",
    "select",
    "input_boolean",
    "binary_sensor",
    "switch",
    "sensor",
    "schedule",
]

WINTER_SEASON_DOMAINS: list[str] = [
    "sensor",
    "input_select",
    "select",
    "binary_sensor",
    "input_boolean",
]

PRESENCE_ENTITY_DOMAINS: list[str] = [
    "zone",
    "binary_sensor",
    "input_boolean",
    "person",
    "device_tracker",
    "sensor",
    "group",
]

_BINARY_STATE_DOMAINS = frozenset(
    {"input_boolean", "binary_sensor", "switch", "schedule", "light"}
)
_PRESENCE_STATE_DOMAINS = frozenset({"person", "device_tracker"})


def _slugify_profile_name(name: str) -> str:
    """Create a deterministic normalized unique_id from a profile name."""
    slug = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return slug or "dynamic_lighting"


def _light_target_selector() -> selector.TargetSelector:
    """Return a Home Assistant TargetSelector constrained to the light domain."""
    return selector.TargetSelector(
        selector.TargetSelectorConfig(
            entity=selector.EntityFilterSelectorConfig(domain="light")
        )
    )


def _normalize_states_list(
    value: Any, default: list[str] | None = None
) -> list[str]:
    """Normalize a state list, sequence, or legacy CSV string into a clean list."""
    if value is None:
        return list(default) if default is not None else []
    if isinstance(value, str):
        raw_items = [part.strip() for part in value.split(",") if part.strip()]
    elif isinstance(value, (list, tuple, set)):
        raw_items = [str(item).strip() for item in value if str(item).strip()]
    else:
        return list(default) if default is not None else []

    seen: set[str] = set()
    result: list[str] = []
    for item in raw_items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _build_state_options(
    hass: HomeAssistant | None,
    entity_id: str | None,
    current_values: list[str],
    defaults: list[str],
) -> list[str]:
    """Build dynamic dropdown options from the bound entity's valid states plus saved values."""
    discovered: list[str] = []
    has_explicit_entity_options = False

    if hass is not None and entity_id:
        domain = entity_id.split(".", 1)[0]
        state = hass.states.get(entity_id)
        if state is not None:
            raw_options = state.attributes.get("options")
            if isinstance(raw_options, (list, tuple)) and raw_options:
                discovered.extend(
                    str(opt).strip() for opt in raw_options if str(opt).strip()
                )
                has_explicit_entity_options = True
            if (
                not has_explicit_entity_options
                and state.state
                and state.state not in UNAVAILABLE_STATES
            ):
                discovered.append(str(state.state))
        if not has_explicit_entity_options:
            if domain in _BINARY_STATE_DOMAINS:
                discovered.extend(["on", "off"])
            elif domain in _PRESENCE_STATE_DOMAINS:
                discovered.extend(["home", "not_home"])

    candidates: list[str] = list(discovered)
    candidates.extend(current_values)
    if not has_explicit_entity_options:
        candidates.extend(defaults)

    seen: set[str] = set()
    unique: list[str] = []
    for item in candidates:
        if item and item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _states_select_selector(options: list[str]) -> selector.SelectSelector:
    """Return a multi-select chip dropdown allowing both known states and custom values."""
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=options,
            multiple=True,
            custom_value=True,
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def _validate_schedule_input(user_input: dict[str, Any]) -> dict[str, str]:
    """Validate circadian numeric bounds and return any field errors."""
    errors: dict[str, str] = {}
    if CONF_MIN_KELVIN in user_input and CONF_MAX_KELVIN in user_input:
        if int(user_input[CONF_MIN_KELVIN]) >= int(user_input[CONF_MAX_KELVIN]):
            errors[CONF_MIN_KELVIN] = "kelvin_range_invalid"
    if CONF_MIN_BRIGHTNESS_PCT in user_input and CONF_MAX_BRIGHTNESS_PCT in user_input:
        if int(user_input[CONF_MIN_BRIGHTNESS_PCT]) > int(
            user_input[CONF_MAX_BRIGHTNESS_PCT]
        ):
            errors[CONF_MIN_BRIGHTNESS_PCT] = "brightness_range_invalid"
    if CONF_MIN_ELEVATION in user_input and CONF_MAX_ELEVATION in user_input:
        if float(user_input[CONF_MIN_ELEVATION]) >= float(user_input[CONF_MAX_ELEVATION]):
            errors[CONF_MIN_ELEVATION] = "elevation_range_invalid"
    return errors


def _build_targets_schema(
    defaults: dict[str, Any], *, include_name: bool, include_quirks: bool
) -> vol.Schema:
    """Build schema for profile identity, targets, and optional hardware quirks."""
    fields: dict[Any, Any] = {}
    if include_name:
        fields[vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, DEFAULT_NAME))] = (
            selector.TextSelector()
        )
    fields[
        vol.Optional(CONF_TARGET, default=defaults.get(CONF_TARGET, {}))
    ] = _light_target_selector()
    fields[
        vol.Optional(CONF_EXCLUDE_TARGET, default=defaults.get(CONF_EXCLUDE_TARGET, {}))
    ] = _light_target_selector()
    fields[
        vol.Optional(
            CONF_EXCLUDE_HIDDEN,
            default=defaults.get(CONF_EXCLUDE_HIDDEN, DEFAULT_EXCLUDE_HIDDEN),
        )
    ] = selector.BooleanSelector()

    if include_quirks:
        fields[
            vol.Optional(
                CONF_INTERCEPT_TURN_ON,
                default=defaults.get(CONF_INTERCEPT_TURN_ON, DEFAULT_INTERCEPT_TURN_ON),
            )
        ] = selector.BooleanSelector()
        fields[
            vol.Optional(
                CONF_SPLIT_TARGET, default=defaults.get(CONF_SPLIT_TARGET, {})
            )
        ] = _light_target_selector()
        fields[
            vol.Optional(
                CONF_SPLIT_DELAY_MS,
                default=defaults.get(CONF_SPLIT_DELAY_MS, DEFAULT_SPLIT_DELAY_MS),
            )
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0,
                max=2000,
                step=25,
                unit_of_measurement="ms",
                mode=selector.NumberSelectorMode.SLIDER,
            )
        )
        fields[
            vol.Optional(
                CONF_NO_TRANSITION_TARGET,
                default=defaults.get(CONF_NO_TRANSITION_TARGET, {}),
            )
        ] = _light_target_selector()

    return vol.Schema(fields)


def _build_initial_schedule_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Build initial setup schema for circadian mode, curve, Kelvin/brightness, and times."""
    return vol.Schema(
        {
            vol.Required(
                CONF_CALCULATION_MODE,
                default=defaults.get(CONF_CALCULATION_MODE, DEFAULT_CALCULATION_MODE),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=CALCULATION_MODES,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key="calculation_mode",
                )
            ),
            vol.Required(
                CONF_CURVE_SHAPE,
                default=defaults.get(CONF_CURVE_SHAPE, DEFAULT_CURVE_SHAPE),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=CURVE_SHAPES,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key="curve_shape",
                )
            ),
            vol.Required(
                CONF_MIN_KELVIN,
                default=defaults.get(CONF_MIN_KELVIN, DEFAULT_MIN_KELVIN),
            ): selector.ColorTempSelector(
                selector.ColorTempSelectorConfig(
                    unit=selector.ColorTempSelectorUnit.KELVIN, min=1500, max=4000
                )
            ),
            vol.Required(
                CONF_MAX_KELVIN,
                default=defaults.get(CONF_MAX_KELVIN, DEFAULT_MAX_KELVIN),
            ): selector.ColorTempSelector(
                selector.ColorTempSelectorConfig(
                    unit=selector.ColorTempSelectorUnit.KELVIN, min=3000, max=6500
                )
            ),
            vol.Required(
                CONF_MIN_BRIGHTNESS_PCT,
                default=defaults.get(
                    CONF_MIN_BRIGHTNESS_PCT, DEFAULT_MIN_BRIGHTNESS_PCT
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1,
                    max=100,
                    step=1,
                    unit_of_measurement="%",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_MAX_BRIGHTNESS_PCT,
                default=defaults.get(
                    CONF_MAX_BRIGHTNESS_PCT, DEFAULT_MAX_BRIGHTNESS_PCT
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1,
                    max=100,
                    step=1,
                    unit_of_measurement="%",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Optional(
                CONF_TIME_MORNING_START,
                default=defaults.get(
                    CONF_TIME_MORNING_START, DEFAULT_TIME_MORNING_START
                ),
            ): selector.TimeSelector(),
            vol.Optional(
                CONF_TIME_PEAK_START,
                default=defaults.get(CONF_TIME_PEAK_START, DEFAULT_TIME_PEAK_START),
            ): selector.TimeSelector(),
            vol.Optional(
                CONF_TIME_PEAK_END,
                default=defaults.get(CONF_TIME_PEAK_END, DEFAULT_TIME_PEAK_END),
            ): selector.TimeSelector(),
            vol.Optional(
                CONF_TIME_EVENING_END,
                default=defaults.get(CONF_TIME_EVENING_END, DEFAULT_TIME_EVENING_END),
            ): selector.TimeSelector(),
        }
    )


class DynamicLightingConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a 2-step config flow and reconfigure flow for Dynamic Lighting."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize temporary flow state."""
        self._step_one_data: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 1: Configure profile name and target lights."""
        errors: dict[str, str] = {}
        if user_input is not None:
            profile_name = str(user_input.get(CONF_NAME, "")).strip()
            if not profile_name:
                errors[CONF_NAME] = "name_required"
            else:
                unique_id = _slugify_profile_name(profile_name)
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                self._step_one_data = {
                    CONF_NAME: profile_name,
                    CONF_TARGET: dict(user_input.get(CONF_TARGET) or {}),
                    CONF_EXCLUDE_TARGET: dict(user_input.get(CONF_EXCLUDE_TARGET) or {}),
                    CONF_EXCLUDE_HIDDEN: bool(
                        user_input.get(CONF_EXCLUDE_HIDDEN, DEFAULT_EXCLUDE_HIDDEN)
                    ),
                }
                return await self.async_step_schedule()

        return self.async_show_form(
            step_id="user",
            data_schema=_build_targets_schema(
                user_input or {}, include_name=True, include_quirks=False
            ),
            errors=errors,
        )

    async def async_step_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2: Configure initial circadian curve mode, Kelvin/brightness range, and times."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_schedule_input(user_input)
            if not errors:
                data = dict(self._step_one_data)
                options = {
                    CONF_CALCULATION_MODE: user_input[CONF_CALCULATION_MODE],
                    CONF_CURVE_SHAPE: user_input[CONF_CURVE_SHAPE],
                    CONF_MIN_KELVIN: int(user_input[CONF_MIN_KELVIN]),
                    CONF_MAX_KELVIN: int(user_input[CONF_MAX_KELVIN]),
                    CONF_MIN_BRIGHTNESS_PCT: int(user_input[CONF_MIN_BRIGHTNESS_PCT]),
                    CONF_MAX_BRIGHTNESS_PCT: int(user_input[CONF_MAX_BRIGHTNESS_PCT]),
                    CONF_TIME_MORNING_START: str(user_input[CONF_TIME_MORNING_START]),
                    CONF_TIME_PEAK_START: str(user_input[CONF_TIME_PEAK_START]),
                    CONF_TIME_PEAK_END: str(user_input[CONF_TIME_PEAK_END]),
                    CONF_TIME_EVENING_END: str(user_input[CONF_TIME_EVENING_END]),
                }
                return self.async_create_entry(
                    title=data[CONF_NAME],
                    data=data,
                    options=options,
                )

        return self.async_show_form(
            step_id="schedule",
            data_schema=_build_initial_schedule_schema(user_input or {}),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow updating profile name and core targets without recreating entities."""
        reconfigure_entry = self._get_reconfigure_entry()
        current = {**reconfigure_entry.data, **reconfigure_entry.options}
        errors: dict[str, str] = {}

        if user_input is not None:
            profile_name = str(user_input.get(CONF_NAME, "")).strip()
            if not profile_name:
                errors[CONF_NAME] = "name_required"
            else:
                new_unique_id = _slugify_profile_name(profile_name)
                if new_unique_id != reconfigure_entry.unique_id:
                    await self.async_set_unique_id(new_unique_id)
                    self._abort_if_unique_id_configured()

                updated_data = {
                    **reconfigure_entry.data,
                    CONF_NAME: profile_name,
                    CONF_TARGET: dict(user_input.get(CONF_TARGET) or {}),
                    CONF_EXCLUDE_TARGET: dict(user_input.get(CONF_EXCLUDE_TARGET) or {}),
                    CONF_EXCLUDE_HIDDEN: bool(
                        user_input.get(CONF_EXCLUDE_HIDDEN, DEFAULT_EXCLUDE_HIDDEN)
                    ),
                }
                updated_options = dict(reconfigure_entry.options)
                for key in (CONF_TARGET, CONF_EXCLUDE_TARGET, CONF_EXCLUDE_HIDDEN):
                    updated_options.pop(key, None)

                self.hass.config_entries.async_update_entry(
                    reconfigure_entry,
                    title=profile_name,
                    data=updated_data,
                    options=updated_options,
                )
                return self.async_abort(reason="reconfigure_successful")

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_build_targets_schema(
                user_input or current, include_name=True, include_quirks=False
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> DynamicLightingOptionsFlow:
        """Return the streamlined menu-driven options flow handler."""
        return DynamicLightingOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return supported subentry flows for Dynamic Lighting."""
        return {SUBENTRY_TYPE_DYNAMIC_SCENE: DynamicSceneSubentryFlow}


class DynamicLightingOptionsFlow(OptionsFlow):
    """Streamlined menu-driven options flow for structural and advanced settings."""

    def _current_merged(self) -> dict[str, Any]:
        """Return merged data and options for displaying current values."""
        return {**self.config_entry.data, **self.config_entry.options}

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the top-level options menu."""
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "targets_quirks",
                "schedule_solar",
                "sleep_mode",
                "overrides_transitions",
                "gating_pause",
            ],
        )

    async def async_step_targets_quirks(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure target lights, exclusions, split lights, no-transition lights, and interception."""
        current = self._current_merged()
        if user_input is not None:
            updated = {
                **self.config_entry.options,
                CONF_TARGET: dict(user_input.get(CONF_TARGET) or {}),
                CONF_EXCLUDE_TARGET: dict(user_input.get(CONF_EXCLUDE_TARGET) or {}),
                CONF_EXCLUDE_HIDDEN: bool(
                    user_input.get(CONF_EXCLUDE_HIDDEN, DEFAULT_EXCLUDE_HIDDEN)
                ),
                CONF_INTERCEPT_TURN_ON: bool(
                    user_input.get(CONF_INTERCEPT_TURN_ON, DEFAULT_INTERCEPT_TURN_ON)
                ),
                CONF_SPLIT_TARGET: dict(user_input.get(CONF_SPLIT_TARGET) or {}),
                CONF_SPLIT_DELAY_MS: int(
                    user_input.get(CONF_SPLIT_DELAY_MS, DEFAULT_SPLIT_DELAY_MS)
                ),
                CONF_NO_TRANSITION_TARGET: dict(
                    user_input.get(CONF_NO_TRANSITION_TARGET) or {}
                ),
            }
            return self.async_create_entry(title="", data=updated)

        return self.async_show_form(
            step_id="targets_quirks",
            data_schema=_build_targets_schema(
                current, include_name=False, include_quirks=True
            ),
        )

    async def async_step_schedule_solar(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure solar angles, winter hold enable/season entity, and periodic update interval."""
        current = self._current_merged()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_schedule_input(user_input)
            if not errors:
                updated = {
                    **self.config_entry.options,
                    CONF_MIN_ELEVATION: float(user_input[CONF_MIN_ELEVATION]),
                    CONF_MAX_ELEVATION: float(user_input[CONF_MAX_ELEVATION]),
                    CONF_WINTER_HOLD_ENABLE: bool(user_input[CONF_WINTER_HOLD_ENABLE]),
                    CONF_WINTER_SEASON_ENTITY: user_input.get(CONF_WINTER_SEASON_ENTITY),
                    CONF_UPDATE_INTERVAL_SECONDS: int(
                        user_input[CONF_UPDATE_INTERVAL_SECONDS]
                    ),
                }
                return self.async_create_entry(title="", data=updated)

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_MIN_ELEVATION,
                    default=current.get(CONF_MIN_ELEVATION, DEFAULT_MIN_ELEVATION),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=-18.0,
                        max=10.0,
                        step=0.5,
                        unit_of_measurement="°",
                        mode=selector.NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Optional(
                    CONF_MAX_ELEVATION,
                    default=current.get(CONF_MAX_ELEVATION, DEFAULT_MAX_ELEVATION),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=10.0,
                        max=75.0,
                        step=0.5,
                        unit_of_measurement="°",
                        mode=selector.NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Optional(
                    CONF_WINTER_HOLD_ENABLE,
                    default=current.get(
                        CONF_WINTER_HOLD_ENABLE, DEFAULT_WINTER_HOLD_ENABLE
                    ),
                ): selector.BooleanSelector(),
                vol.Optional(
                    CONF_WINTER_SEASON_ENTITY,
                    description={
                        "suggested_value": current.get(CONF_WINTER_SEASON_ENTITY)
                    },
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=WINTER_SEASON_DOMAINS)
                ),
                vol.Optional(
                    CONF_UPDATE_INTERVAL_SECONDS,
                    default=current.get(
                        CONF_UPDATE_INTERVAL_SECONDS, DEFAULT_UPDATE_INTERVAL_SECONDS
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=10,
                        max=600,
                        step=10,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="schedule_solar", data_schema=schema, errors=errors
        )

    async def async_step_sleep_mode(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure sleep entity binding, color mode, RGB color, transition, non-RGB policy, and exclusions."""
        current = self._current_merged()
        if user_input is not None:
            updated = {
                **self.config_entry.options,
                CONF_SLEEP_ENTITY: user_input.get(CONF_SLEEP_ENTITY),
                CONF_SLEEP_STATES: _normalize_states_list(
                    user_input.get(CONF_SLEEP_STATES)
                ),
                CONF_SLEEP_COLOR_MODE: user_input[CONF_SLEEP_COLOR_MODE],
                CONF_SLEEP_RGB_COLOR: list(user_input[CONF_SLEEP_RGB_COLOR]),
                CONF_SLEEP_TURN_ON_TRANSITION_SECONDS: float(
                    user_input[CONF_SLEEP_TURN_ON_TRANSITION_SECONDS]
                ),
                CONF_SLEEP_NON_RGB_POLICY: user_input[CONF_SLEEP_NON_RGB_POLICY],
                CONF_SLEEP_EXCLUDE_TARGET: dict(
                    user_input.get(CONF_SLEEP_EXCLUDE_TARGET) or {}
                ),
            }
            return self.async_create_entry(title="", data=updated)

        current_sleep_states = _normalize_states_list(
            current.get(CONF_SLEEP_STATES), DEFAULT_SLEEP_STATES
        )
        sleep_state_options = _build_state_options(
            self.hass,
            current.get(CONF_SLEEP_ENTITY),
            current_sleep_states,
            DEFAULT_SLEEP_STATES,
        )

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_SLEEP_ENTITY,
                    description={"suggested_value": current.get(CONF_SLEEP_ENTITY)},
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=TRIGGER_ENTITY_DOMAINS)
                ),
                vol.Optional(
                    CONF_SLEEP_STATES,
                    default=current_sleep_states,
                ): _states_select_selector(sleep_state_options),
                vol.Required(
                    CONF_SLEEP_COLOR_MODE,
                    default=current.get(CONF_SLEEP_COLOR_MODE, DEFAULT_SLEEP_COLOR_MODE),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=SLEEP_COLOR_MODES,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                        translation_key="sleep_color_mode",
                    )
                ),
                vol.Required(
                    CONF_SLEEP_RGB_COLOR,
                    default=list(
                        current.get(CONF_SLEEP_RGB_COLOR, DEFAULT_SLEEP_RGB_COLOR)
                    ),
                ): selector.ColorRGBSelector(),
                vol.Required(
                    CONF_SLEEP_TURN_ON_TRANSITION_SECONDS,
                    default=current.get(
                        CONF_SLEEP_TURN_ON_TRANSITION_SECONDS,
                        DEFAULT_SLEEP_TURN_ON_TRANSITION_SECONDS,
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0.0,
                        max=10.0,
                        step=0.5,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Required(
                    CONF_SLEEP_NON_RGB_POLICY,
                    default=current.get(
                        CONF_SLEEP_NON_RGB_POLICY, DEFAULT_SLEEP_NON_RGB_POLICY
                    ),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=SLEEP_NON_RGB_POLICIES,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                        translation_key="sleep_non_rgb_policy",
                    )
                ),
                vol.Optional(
                    CONF_SLEEP_EXCLUDE_TARGET,
                    default=current.get(CONF_SLEEP_EXCLUDE_TARGET, {}),
                ): _light_target_selector(),
            }
        )
        return self.async_show_form(step_id="sleep_mode", data_schema=schema)

    async def async_step_overrides_transitions(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure turn-on policy, transition enable flag, tolerances, and manual override policies."""
        current = self._current_merged()
        if user_input is not None:
            updated = {
                **self.config_entry.options,
                CONF_TURN_ON_ATTRIBUTE_POLICY: user_input[CONF_TURN_ON_ATTRIBUTE_POLICY],
                CONF_TURN_ON_TRANSITION_ENABLE: bool(
                    user_input[CONF_TURN_ON_TRANSITION_ENABLE]
                ),
                CONF_MANUAL_OVERRIDE_DETECTION: bool(
                    user_input[CONF_MANUAL_OVERRIDE_DETECTION]
                ),
                CONF_BRIGHTNESS_TOLERANCE_PCT: int(
                    user_input[CONF_BRIGHTNESS_TOLERANCE_PCT]
                ),
                CONF_KELVIN_TOLERANCE: int(user_input[CONF_KELVIN_TOLERANCE]),
                CONF_MANUAL_OVERRIDE_POLICY: user_input[CONF_MANUAL_OVERRIDE_POLICY],
                CONF_OFF_CLEAR_DELAY_SECONDS: float(
                    user_input[CONF_OFF_CLEAR_DELAY_SECONDS]
                ),
                CONF_RELOAD_PRESERVE_RGB: bool(user_input[CONF_RELOAD_PRESERVE_RGB]),
                CONF_CUSTOM_TRIGGER_BYPASS_OVERRIDE: bool(
                    user_input[CONF_CUSTOM_TRIGGER_BYPASS_OVERRIDE]
                ),
            }
            return self.async_create_entry(title="", data=updated)

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_TURN_ON_ATTRIBUTE_POLICY,
                    default=current.get(
                        CONF_TURN_ON_ATTRIBUTE_POLICY, DEFAULT_TURN_ON_ATTRIBUTE_POLICY
                    ),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=TURN_ON_POLICIES,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                        translation_key="turn_on_attribute_policy",
                    )
                ),
                vol.Required(
                    CONF_TURN_ON_TRANSITION_ENABLE,
                    default=current.get(
                        CONF_TURN_ON_TRANSITION_ENABLE, DEFAULT_TURN_ON_TRANSITION_ENABLE
                    ),
                ): selector.BooleanSelector(),
                vol.Required(
                    CONF_MANUAL_OVERRIDE_DETECTION,
                    default=current.get(
                        CONF_MANUAL_OVERRIDE_DETECTION, DEFAULT_MANUAL_OVERRIDE_DETECTION
                    ),
                ): selector.BooleanSelector(),
                vol.Required(
                    CONF_BRIGHTNESS_TOLERANCE_PCT,
                    default=current.get(
                        CONF_BRIGHTNESS_TOLERANCE_PCT, DEFAULT_BRIGHTNESS_TOLERANCE_PCT
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=50,
                        step=1,
                        unit_of_measurement="%",
                        mode=selector.NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Required(
                    CONF_KELVIN_TOLERANCE,
                    default=current.get(CONF_KELVIN_TOLERANCE, DEFAULT_KELVIN_TOLERANCE),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=100,
                        max=1000,
                        step=25,
                        unit_of_measurement="K",
                        mode=selector.NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Required(
                    CONF_MANUAL_OVERRIDE_POLICY,
                    default=current.get(
                        CONF_MANUAL_OVERRIDE_POLICY, DEFAULT_MANUAL_OVERRIDE_POLICY
                    ),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=MANUAL_OVERRIDE_POLICIES,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                        translation_key="manual_override_policy",
                    )
                ),
                vol.Required(
                    CONF_OFF_CLEAR_DELAY_SECONDS,
                    default=current.get(
                        CONF_OFF_CLEAR_DELAY_SECONDS, DEFAULT_OFF_CLEAR_DELAY_SECONDS
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0.0,
                        max=30.0,
                        step=0.5,
                        unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Required(
                    CONF_RELOAD_PRESERVE_RGB,
                    default=current.get(
                        CONF_RELOAD_PRESERVE_RGB, DEFAULT_RELOAD_PRESERVE_RGB
                    ),
                ): selector.BooleanSelector(),
                vol.Required(
                    CONF_CUSTOM_TRIGGER_BYPASS_OVERRIDE,
                    default=current.get(
                        CONF_CUSTOM_TRIGGER_BYPASS_OVERRIDE,
                        DEFAULT_CUSTOM_TRIGGER_BYPASS_OVERRIDE,
                    ),
                ): selector.BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="overrides_transitions", data_schema=schema)

    async def async_step_gating_pause(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure bound pause entity and optional periodic presence gating."""
        current = self._current_merged()
        if user_input is not None:
            updated = {
                **self.config_entry.options,
                CONF_PAUSE_ENTITY: user_input.get(CONF_PAUSE_ENTITY),
                CONF_PAUSE_STATES: _normalize_states_list(
                    user_input.get(CONF_PAUSE_STATES)
                ),
                CONF_PRESENCE_ENTITY: user_input.get(CONF_PRESENCE_ENTITY),
            }
            return self.async_create_entry(title="", data=updated)

        current_pause_states = _normalize_states_list(
            current.get(CONF_PAUSE_STATES), DEFAULT_PAUSE_STATES
        )
        pause_state_options = _build_state_options(
            self.hass,
            current.get(CONF_PAUSE_ENTITY),
            current_pause_states,
            DEFAULT_PAUSE_STATES,
        )

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_PAUSE_ENTITY,
                    description={"suggested_value": current.get(CONF_PAUSE_ENTITY)},
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=TRIGGER_ENTITY_DOMAINS)
                ),
                vol.Optional(
                    CONF_PAUSE_STATES,
                    default=current_pause_states,
                ): _states_select_selector(pause_state_options),
                vol.Optional(
                    CONF_PRESENCE_ENTITY,
                    description={"suggested_value": current.get(CONF_PRESENCE_ENTITY)},
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=PRESENCE_ENTITY_DOMAINS)
                ),
            }
        )
        return self.async_show_form(step_id="gating_pause", data_schema=schema)


def _scene_target_selector() -> selector.TargetSelector:
    """Return a Home Assistant TargetSelector restricted to scene entities."""
    return selector.TargetSelector(
        selector.TargetSelectorConfig(
            entity=selector.EntityFilterSelectorConfig(domain="scene")
        )
    )


def _build_dynamic_scene_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Build setup and reconfigure schema for a Dynamic Scene subentry."""
    return vol.Schema(
        {
            vol.Required(
                CONF_NAME,
                default=defaults.get(CONF_NAME, DEFAULT_SCENE_NAME),
            ): selector.TextSelector(),
            vol.Required(
                CONF_SCENE_TARGET,
                default=defaults.get(CONF_SCENE_TARGET, {}),
            ): _scene_target_selector(),
            vol.Optional(
                CONF_SCENE_EXCLUDE_TARGET,
                default=defaults.get(CONF_SCENE_EXCLUDE_TARGET, {}),
            ): _light_target_selector(),
            vol.Required(
                CONF_SCENE_ANIMATION_MODE,
                default=defaults.get(
                    CONF_SCENE_ANIMATION_MODE, DEFAULT_SCENE_ANIMATION_MODE
                ),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=SCENE_MODES,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key="scene_animation_mode",
                )
            ),
            vol.Required(
                CONF_SCENE_DIRECTION,
                default=defaults.get(CONF_SCENE_DIRECTION, DEFAULT_SCENE_DIRECTION),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=SCENE_DIRECTIONS,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key="scene_direction",
                )
            ),
            vol.Required(
                CONF_SCENE_STEP_INTERVAL_SECONDS,
                default=defaults.get(
                    CONF_SCENE_STEP_INTERVAL_SECONDS,
                    DEFAULT_SCENE_STEP_INTERVAL_SECONDS,
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1.0,
                    max=300.0,
                    step=1.0,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_SCENE_TRANSITION_SECONDS,
                default=defaults.get(
                    CONF_SCENE_TRANSITION_SECONDS, DEFAULT_SCENE_TRANSITION_SECONDS
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0.0,
                    max=60.0,
                    step=0.5,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_SCENE_SETTLE_DELAY_SECONDS,
                default=defaults.get(
                    CONF_SCENE_SETTLE_DELAY_SECONDS, DEFAULT_SCENE_SETTLE_DELAY_SECONDS
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0.0,
                    max=15.0,
                    step=0.5,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SCENE_BRIGHTNESS_VARIATION,
                default=defaults.get(
                    CONF_SCENE_BRIGHTNESS_VARIATION, DEFAULT_SCENE_BRIGHTNESS_VARIATION
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=50,
                    step=1,
                    unit_of_measurement="%",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SCENE_HUE_VARIATION,
                default=defaults.get(
                    CONF_SCENE_HUE_VARIATION, DEFAULT_SCENE_HUE_VARIATION
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=180,
                    step=1,
                    unit_of_measurement="°",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SCENE_SATURATION_VARIATION,
                default=defaults.get(
                    CONF_SCENE_SATURATION_VARIATION, DEFAULT_SCENE_SATURATION_VARIATION
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=50,
                    step=1,
                    unit_of_measurement="%",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SCENE_KELVIN_VARIATION,
                default=defaults.get(
                    CONF_SCENE_KELVIN_VARIATION, DEFAULT_SCENE_KELVIN_VARIATION
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=1500,
                    step=25,
                    unit_of_measurement="K",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SCENE_MIN_BRIGHTNESS_PCT,
                default=defaults.get(
                    CONF_SCENE_MIN_BRIGHTNESS_PCT, DEFAULT_SCENE_MIN_BRIGHTNESS_PCT
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1,
                    max=100,
                    step=1,
                    unit_of_measurement="%",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SCENE_MAX_BRIGHTNESS_PCT,
                default=defaults.get(
                    CONF_SCENE_MAX_BRIGHTNESS_PCT, DEFAULT_SCENE_MAX_BRIGHTNESS_PCT
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1,
                    max=100,
                    step=1,
                    unit_of_measurement="%",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SCENE_ADJUST_BRIGHTNESS,
                default=defaults.get(
                    CONF_SCENE_ADJUST_BRIGHTNESS, DEFAULT_SCENE_ADJUST_BRIGHTNESS
                ),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_SCENE_ADJUST_COLOR,
                default=defaults.get(
                    CONF_SCENE_ADJUST_COLOR, DEFAULT_SCENE_ADJUST_COLOR
                ),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_SCENE_SOFTWARE_TRANSITION_ENABLE,
                default=defaults.get(
                    CONF_SCENE_SOFTWARE_TRANSITION_ENABLE,
                    DEFAULT_SCENE_SOFTWARE_TRANSITION_ENABLE,
                ),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_SCENE_SOFTWARE_TRANSITION_STEPS,
                default=defaults.get(
                    CONF_SCENE_SOFTWARE_TRANSITION_STEPS,
                    DEFAULT_SCENE_SOFTWARE_TRANSITION_STEPS,
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1,
                    max=12,
                    step=1,
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SCENE_MANUAL_OVERRIDE_DETECTION,
                default=defaults.get(
                    CONF_SCENE_MANUAL_OVERRIDE_DETECTION,
                    DEFAULT_SCENE_MANUAL_OVERRIDE_DETECTION,
                ),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_SCENE_MANUAL_OVERRIDE_POLICY,
                default=defaults.get(
                    CONF_SCENE_MANUAL_OVERRIDE_POLICY,
                    DEFAULT_SCENE_MANUAL_OVERRIDE_POLICY,
                ),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=SCENE_OVERRIDE_POLICIES,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key="scene_manual_override_policy",
                )
            ),
            vol.Required(
                CONF_SCENE_BRIGHTNESS_TOLERANCE_PCT,
                default=defaults.get(
                    CONF_SCENE_BRIGHTNESS_TOLERANCE_PCT,
                    DEFAULT_SCENE_BRIGHTNESS_TOLERANCE_PCT,
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1,
                    max=50,
                    step=1,
                    unit_of_measurement="%",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SCENE_HUE_TOLERANCE,
                default=defaults.get(
                    CONF_SCENE_HUE_TOLERANCE, DEFAULT_SCENE_HUE_TOLERANCE
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=5,
                    max=90,
                    step=1,
                    unit_of_measurement="°",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SCENE_SATURATION_TOLERANCE,
                default=defaults.get(
                    CONF_SCENE_SATURATION_TOLERANCE, DEFAULT_SCENE_SATURATION_TOLERANCE
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=5,
                    max=50,
                    step=1,
                    unit_of_measurement="%",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SCENE_KELVIN_TOLERANCE,
                default=defaults.get(
                    CONF_SCENE_KELVIN_TOLERANCE, DEFAULT_SCENE_KELVIN_TOLERANCE
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=50,
                    max=1000,
                    step=25,
                    unit_of_measurement="K",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Required(
                CONF_SCENE_LIGHT_STEP_DELAY_MS,
                default=defaults.get(
                    CONF_SCENE_LIGHT_STEP_DELAY_MS, DEFAULT_SCENE_LIGHT_STEP_DELAY_MS
                ),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=500,
                    step=25,
                    unit_of_measurement="ms",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
        }
    )


def _normalize_dynamic_scene_input(user_input: dict[str, Any]) -> dict[str, Any]:
    """Normalize validated Dynamic Scene subentry form input into storage dict."""
    return {
        CONF_NAME: str(user_input.get(CONF_NAME, DEFAULT_SCENE_NAME)).strip(),
        CONF_SCENE_TARGET: dict(user_input.get(CONF_SCENE_TARGET) or {}),
        CONF_SCENE_EXCLUDE_TARGET: dict(user_input.get(CONF_SCENE_EXCLUDE_TARGET) or {}),
        CONF_SCENE_ANIMATION_MODE: str(
            user_input.get(CONF_SCENE_ANIMATION_MODE, DEFAULT_SCENE_ANIMATION_MODE)
        ),
        CONF_SCENE_DIRECTION: str(
            user_input.get(CONF_SCENE_DIRECTION, DEFAULT_SCENE_DIRECTION)
        ),
        CONF_SCENE_STEP_INTERVAL_SECONDS: float(
            user_input.get(
                CONF_SCENE_STEP_INTERVAL_SECONDS, DEFAULT_SCENE_STEP_INTERVAL_SECONDS
            )
        ),
        CONF_SCENE_TRANSITION_SECONDS: float(
            user_input.get(
                CONF_SCENE_TRANSITION_SECONDS, DEFAULT_SCENE_TRANSITION_SECONDS
            )
        ),
        CONF_SCENE_SETTLE_DELAY_SECONDS: float(
            user_input.get(
                CONF_SCENE_SETTLE_DELAY_SECONDS, DEFAULT_SCENE_SETTLE_DELAY_SECONDS
            )
        ),
        CONF_SCENE_BRIGHTNESS_VARIATION: int(
            user_input.get(
                CONF_SCENE_BRIGHTNESS_VARIATION, DEFAULT_SCENE_BRIGHTNESS_VARIATION
            )
        ),
        CONF_SCENE_HUE_VARIATION: int(
            user_input.get(CONF_SCENE_HUE_VARIATION, DEFAULT_SCENE_HUE_VARIATION)
        ),
        CONF_SCENE_SATURATION_VARIATION: int(
            user_input.get(
                CONF_SCENE_SATURATION_VARIATION, DEFAULT_SCENE_SATURATION_VARIATION
            )
        ),
        CONF_SCENE_KELVIN_VARIATION: int(
            user_input.get(CONF_SCENE_KELVIN_VARIATION, DEFAULT_SCENE_KELVIN_VARIATION)
        ),
        CONF_SCENE_MIN_BRIGHTNESS_PCT: int(
            user_input.get(
                CONF_SCENE_MIN_BRIGHTNESS_PCT, DEFAULT_SCENE_MIN_BRIGHTNESS_PCT
            )
        ),
        CONF_SCENE_MAX_BRIGHTNESS_PCT: int(
            user_input.get(
                CONF_SCENE_MAX_BRIGHTNESS_PCT, DEFAULT_SCENE_MAX_BRIGHTNESS_PCT
            )
        ),
        CONF_SCENE_ADJUST_BRIGHTNESS: bool(
            user_input.get(
                CONF_SCENE_ADJUST_BRIGHTNESS, DEFAULT_SCENE_ADJUST_BRIGHTNESS
            )
        ),
        CONF_SCENE_ADJUST_COLOR: bool(
            user_input.get(CONF_SCENE_ADJUST_COLOR, DEFAULT_SCENE_ADJUST_COLOR)
        ),
        CONF_SCENE_SOFTWARE_TRANSITION_ENABLE: bool(
            user_input.get(
                CONF_SCENE_SOFTWARE_TRANSITION_ENABLE,
                DEFAULT_SCENE_SOFTWARE_TRANSITION_ENABLE,
            )
        ),
        CONF_SCENE_SOFTWARE_TRANSITION_STEPS: int(
            user_input.get(
                CONF_SCENE_SOFTWARE_TRANSITION_STEPS,
                DEFAULT_SCENE_SOFTWARE_TRANSITION_STEPS,
            )
        ),
        CONF_SCENE_MANUAL_OVERRIDE_DETECTION: bool(
            user_input.get(
                CONF_SCENE_MANUAL_OVERRIDE_DETECTION,
                DEFAULT_SCENE_MANUAL_OVERRIDE_DETECTION,
            )
        ),
        CONF_SCENE_MANUAL_OVERRIDE_POLICY: str(
            user_input.get(
                CONF_SCENE_MANUAL_OVERRIDE_POLICY,
                DEFAULT_SCENE_MANUAL_OVERRIDE_POLICY,
            )
        ),
        CONF_SCENE_BRIGHTNESS_TOLERANCE_PCT: int(
            user_input.get(
                CONF_SCENE_BRIGHTNESS_TOLERANCE_PCT,
                DEFAULT_SCENE_BRIGHTNESS_TOLERANCE_PCT,
            )
        ),
        CONF_SCENE_HUE_TOLERANCE: int(
            user_input.get(CONF_SCENE_HUE_TOLERANCE, DEFAULT_SCENE_HUE_TOLERANCE)
        ),
        CONF_SCENE_SATURATION_TOLERANCE: int(
            user_input.get(
                CONF_SCENE_SATURATION_TOLERANCE, DEFAULT_SCENE_SATURATION_TOLERANCE
            )
        ),
        CONF_SCENE_KELVIN_TOLERANCE: int(
            user_input.get(CONF_SCENE_KELVIN_TOLERANCE, DEFAULT_SCENE_KELVIN_TOLERANCE)
        ),
        CONF_SCENE_LIGHT_STEP_DELAY_MS: int(
            user_input.get(
                CONF_SCENE_LIGHT_STEP_DELAY_MS, DEFAULT_SCENE_LIGHT_STEP_DELAY_MS
            )
        ),
    }


def _validate_dynamic_scene_input(user_input: dict[str, Any]) -> dict[str, str]:
    """Validate Dynamic Scene subentry form fields."""
    errors: dict[str, str] = {}
    if not str(user_input.get(CONF_NAME, "")).strip():
        errors[CONF_NAME] = "name_required"
    raw_target = user_input.get(CONF_SCENE_TARGET)
    has_any_target = isinstance(raw_target, dict) and any(
        bool(raw_target.get(key))
        for key in ("entity_id", "device_id", "area_id", "floor_id", "label_id")
    )
    if not has_any_target:
        errors[CONF_SCENE_TARGET] = "scene_target_required"
    if int(
        user_input.get(CONF_SCENE_MIN_BRIGHTNESS_PCT, DEFAULT_SCENE_MIN_BRIGHTNESS_PCT)
    ) > int(
        user_input.get(CONF_SCENE_MAX_BRIGHTNESS_PCT, DEFAULT_SCENE_MAX_BRIGHTNESS_PCT)
    ):
        errors[CONF_SCENE_MIN_BRIGHTNESS_PCT] = "brightness_range_invalid"
    return errors


class DynamicSceneSubentryFlow(ConfigSubentryFlow):
    """Add or reconfigure a Dynamic Scene animation subentry under a profile."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Create a new Dynamic Scene subentry."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_dynamic_scene_input(user_input)
            if not errors:
                normalized = _normalize_dynamic_scene_input(user_input)
                return self.async_create_entry(
                    title=normalized[CONF_NAME],
                    data=normalized,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_build_dynamic_scene_schema(user_input or {}),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Reconfigure an existing Dynamic Scene subentry."""
        entry = self._get_entry()
        subentry = self._get_reconfigure_subentry()
        current = {CONF_NAME: subentry.title, **(subentry.data or {})}
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = _validate_dynamic_scene_input(user_input)
            if not errors:
                normalized = _normalize_dynamic_scene_input(user_input)
                return self.async_update_and_abort(
                    entry,
                    subentry,
                    title=normalized[CONF_NAME],
                    data=normalized,
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_build_dynamic_scene_schema(user_input or current),
            errors=errors,
        )
