"""Unit tests for CONFIG entities (number, select, time) and recorder-friendly sensors."""

from __future__ import annotations

from datetime import datetime, time, timezone
import unittest

from tests.ha_stubs import (
    StubConfigEntry,
    StubEntityEntry,
    StubHomeAssistant,
    StubServiceValidationError,
    install_ha_stubs,
    set_stub_now,
)

install_ha_stubs()

from custom_components.dynamic_lighting.circadian import CircadianSnapshot  # noqa: E402
from custom_components.dynamic_lighting.config_flow import (  # noqa: E402
    _build_state_options,
    _normalize_states_list,
)
from custom_components.dynamic_lighting.const import (  # noqa: E402
    CONF_CALCULATION_MODE,
    CONF_CURVE_SHAPE,
    CONF_MAX_KELVIN,
    CONF_MIN_KELVIN,
    CONF_TIME_MORNING_START,
    CONF_TURN_ON_TRANSITION_SECONDS,
)
from custom_components.dynamic_lighting.interceptor import get_hub  # noqa: E402
from custom_components.dynamic_lighting.manager import (  # noqa: E402
    DynamicLightingConfig,
    DynamicLightingManager,
)
from custom_components.dynamic_lighting.number import (  # noqa: E402
    DynamicLightingConfigNumber,
    NUMBER_SPECS,
)
from custom_components.dynamic_lighting.select import (  # noqa: E402
    DynamicLightingConfigSelect,
    SELECT_SPECS,
)
from custom_components.dynamic_lighting.sensor import (  # noqa: E402
    DynamicLightingColorTempSensor,
    DynamicLightingManualOverridesSensor,
    DynamicLightingProgressSensor,
)
from custom_components.dynamic_lighting.switch import (  # noqa: E402
    DynamicLightingEnabledSwitch,
)
from custom_components.dynamic_lighting.time import (  # noqa: E402
    DynamicLightingConfigTime,
    TIME_SPECS,
)


class TestConfigEntitiesAndSensors(unittest.IsolatedAsyncioTestCase):
    """Verify live CONFIG entities, cross-bound validation, and quantized sensor states."""

    async def asyncSetUp(self) -> None:
        set_stub_now(datetime(2026, 12, 27, 13, 0, tzinfo=timezone.utc))
        self.hass = StubHomeAssistant()
        self.entry = StubConfigEntry(
            entry_id="entry_cfg",
            title="House",
            data={"name": "House", "target": {"label_id": ["adaptive"]}},
            options={
                CONF_MIN_KELVIN: 2200,
                CONF_MAX_KELVIN: 4000,
                CONF_CALCULATION_MODE: "time",
                CONF_CURVE_SHAPE: "sinusoidal",
                CONF_TIME_MORNING_START: "06:00:00",
            },
        )
        self.hub = get_hub(self.hass)
        config = DynamicLightingConfig.from_mappings(self.entry.data, self.entry.options)
        self.manager = DynamicLightingManager(
            self.hass,
            self.entry.entry_id,
            config,
            self.hub,
            entry=self.entry,
        )
        await self.manager.async_start()

    async def asyncTearDown(self) -> None:
        await self.manager.async_shutdown()
        set_stub_now(None)

    async def test_number_entities_persist_live_and_validate_bounds(self) -> None:
        self.assertEqual(len(NUMBER_SPECS), 8)
        entities = {
            spec.key: DynamicLightingConfigNumber(self.manager, spec)
            for spec in NUMBER_SPECS
        }

        self.assertEqual(entities["min_kelvin"].native_value, 2200.0)
        self.assertEqual(entities["max_kelvin"].native_value, 4000.0)

        # Valid update persists directly to ConfigEntry.options and updates snapshot
        await entities["max_kelvin"].async_set_native_value(4500.0)
        self.assertEqual(self.entry.options[CONF_MAX_KELVIN], 4500)
        self.assertEqual(self.manager.config.max_kelvin, 4500)
        self.assertEqual(self.manager.snapshot.color_temp_kelvin, 4500)

        # Float transition update
        await entities["turn_on_transition_seconds"].async_set_native_value(1.2)
        self.assertEqual(self.entry.options[CONF_TURN_ON_TRANSITION_SECONDS], 1.2)
        self.assertEqual(self.manager.config.turn_on_transition_seconds, 1.2)

        # Cross-bound Kelvin validation raises translated ServiceValidationError
        with self.assertRaises(StubServiceValidationError) as ctx_min:
            await entities["min_kelvin"].async_set_native_value(4500.0)
        self.assertEqual(ctx_min.exception.translation_key, "kelvin_range_invalid")

        with self.assertRaises(StubServiceValidationError) as ctx_max:
            await entities["max_kelvin"].async_set_native_value(2000.0)
        self.assertEqual(ctx_max.exception.translation_key, "kelvin_range_invalid")

        # Cross-bound brightness validation
        with self.assertRaises(StubServiceValidationError) as ctx_bmin:
            await entities["min_brightness_pct"].async_set_native_value(101.0)
        self.assertEqual(ctx_bmin.exception.translation_key, "brightness_range_invalid")

        await entities["min_brightness_pct"].async_set_native_value(40.0)
        with self.assertRaises(StubServiceValidationError) as ctx_bmax:
            await entities["max_brightness_pct"].async_set_native_value(30.0)
        self.assertEqual(ctx_bmax.exception.translation_key, "brightness_range_invalid")

    async def test_select_entities_persist_mode_and_curve_live(self) -> None:
        self.assertEqual(len(SELECT_SPECS), 2)
        entities = {
            spec.key: DynamicLightingConfigSelect(self.manager, spec)
            for spec in SELECT_SPECS
        }
        self.assertEqual(entities["calculation_mode"].current_option, "time")
        self.assertEqual(entities["curve_shape"].current_option, "sinusoidal")

        await entities["calculation_mode"].async_select_option("hybrid_winter")
        await entities["curve_shape"].async_select_option("quintic")

        self.assertEqual(self.entry.options[CONF_CALCULATION_MODE], "hybrid_winter")
        self.assertEqual(self.entry.options[CONF_CURVE_SHAPE], "quintic")
        self.assertEqual(self.manager.config.calculation_mode, "hybrid_winter")
        self.assertEqual(self.manager.config.curve_shape, "quintic")

    async def test_time_entities_persist_hh_mm_ss_live(self) -> None:
        self.assertEqual(len(TIME_SPECS), 5)
        entities = {
            spec.key: DynamicLightingConfigTime(self.manager, spec)
            for spec in TIME_SPECS
        }
        self.assertEqual(entities["time_morning_start"].native_value, time(6, 0, 0))
        self.assertEqual(entities["winter_hold_until"]._attr_icon, "mdi:snowflake")

        await entities["time_morning_start"].async_set_value(time(5, 45, 0))
        self.assertEqual(self.entry.options[CONF_TIME_MORNING_START], "05:45:00")
        self.assertEqual(self.manager.config.time_morning_start, "05:45:00")
        self.assertEqual(entities["time_morning_start"].native_value, time(5, 45, 0))

    async def test_main_entity_switch_and_fast_live_config_transition(self) -> None:
        main_sw = DynamicLightingEnabledSwitch(self.manager)
        self.assertIsNone(main_sw._attr_name)
        self.assertIsNone(main_sw._attr_translation_key)
        self.assertTrue(main_sw._attr_has_entity_name)

        sent_calls: list[dict[str, object]] = []

        async def _capture_turn_on(call: object) -> None:
            sent_calls.append(dict(getattr(call, "data", {})))

        self.hass.services.async_register("light", "turn_on", _capture_turn_on)
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.demo_lamp", labels={"adaptive"})
        )
        self.hass.states.async_set(
            "light.demo_lamp",
            "on",
            {
                "supported_color_modes": ["color_temp"],
                "min_color_temp_kelvin": 2000,
                "max_color_temp_kelvin": 6500,
                "brightness": 255,
                "color_temp_kelvin": 4000,
            },
            fire_event=False,
        )
        self.manager.refresh_targets()

        # Default adaptation_transition_seconds is 60.0, but live CONFIG edit uses <= 1.0s
        max_k_ent = DynamicLightingConfigNumber(
            self.manager,
            next(s for s in NUMBER_SPECS if s.key == "max_kelvin"),
        )
        await max_k_ent.async_set_native_value(4500.0)
        self.assertEqual(len(sent_calls), 1)
        self.assertEqual(sent_calls[0]["color_temp_kelvin"], 4500)
        self.assertEqual(sent_calls[0]["transition"], 1.0)

    def test_recorder_friendly_sensor_rounding_and_hardware_group_attributes(self) -> None:
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.kitchen_spots", labels={"adaptive"}, platform="zha"
            )
        )
        self.hass.states.async_set(
            "light.kitchen_spots",
            "off",
            {"group_entities": ["light.kitchen_1", "light.kitchen_2"]},
            fire_event=False,
        )
        self.manager.refresh_targets()

        # Inject a non-rounded snapshot to verify exact 5K and 1% rounding
        self.manager._snapshot = CircadianSnapshot(
            progress_factor=0.6789,
            color_temp_kelvin=3423,
            brightness_pct=72,
            brightness_255=184,
            rgb_color=(255, 0, 0),
            is_sleep_active=False,
            is_sleep_rgb_active=False,
        )

        ct_sensor = DynamicLightingColorTempSensor(self.manager)
        self.assertEqual(ct_sensor.native_value, 3425)
        self.assertEqual(ct_sensor.extra_state_attributes["exact_kelvin"], 3423)

        prog_sensor = DynamicLightingProgressSensor(self.manager)
        self.assertEqual(prog_sensor.native_value, 68)
        self.assertIsInstance(prog_sensor.native_value, int)

        ov_sensor = DynamicLightingManualOverridesSensor(self.manager)
        self.assertEqual(
            ov_sensor.extra_state_attributes["hardware_groups"],
            ["light.kitchen_spots"],
        )

    def test_options_flow_dynamic_state_selector_helpers(self) -> None:
        # input_select entity exposes its explicit options cleanly without injecting unrelated defaults
        self.hass.states.async_set(
            "input_select.house_mode",
            "Day",
            {"options": ["Morning", "Day", "Evening", "Night", "Cleaning", "Vacation"]},
            fire_event=False,
        )
        opts = _build_state_options(
            self.hass,
            "input_select.house_mode",
            ["Night"],
            ["Night", "on"],
        )
        self.assertEqual(
            opts, ["Morning", "Day", "Evening", "Night", "Cleaning", "Vacation"]
        )

        # input_boolean exposes canonical on/off options
        self.hass.states.async_set("input_boolean.sleep_toggle", "off", {}, fire_event=False)
        bool_opts = _build_state_options(
            self.hass,
            "input_boolean.sleep_toggle",
            ["on"],
            ["Night", "on"],
        )
        self.assertIn("on", bool_opts)
        self.assertIn("off", bool_opts)

        # Normalizer handles both new list values and legacy CSV strings
        self.assertEqual(
            _normalize_states_list("Cleaning, Vacation, Cleaning"),
            ["Cleaning", "Vacation"],
        )
        self.assertEqual(_normalize_states_list(["Night", "Night"]), ["Night"])


if __name__ == "__main__":
    unittest.main()
