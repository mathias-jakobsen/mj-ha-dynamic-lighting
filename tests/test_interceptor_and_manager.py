"""Unit tests for zero-flash interception, override state machine, bindings, and services."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any
import unittest

from tests.ha_stubs import (
    StubContext,
    StubEntityEntry,
    StubHomeAssistant,
    StubServiceCall,
    StubServiceValidationError,
    install_ha_stubs,
    set_stub_now,
)

install_ha_stubs()

from custom_components.mj_adaptive_lighting.const import (  # noqa: E402
    DOMAIN,
    SERVICE_APPLY,
    SERVICE_RESET_MANUAL_CONTROL,
    SERVICE_SET_MANUAL_CONTROL,
    SLEEP_RGB_COLOR,
)
from custom_components.mj_adaptive_lighting.interceptor import get_hub  # noqa: E402
from custom_components.mj_adaptive_lighting.manager import (  # noqa: E402
    AdaptiveLightingConfig,
    AdaptiveLightingManager,
)
from custom_components.mj_adaptive_lighting.services import (  # noqa: E402
    async_register_services,
)


class TestInterceptorAndManager(unittest.IsolatedAsyncioTestCase):
    """End-to-end async tests for interception, quirks, overrides, bindings, and services."""

    async def asyncSetUp(self) -> None:
        # Midday peak: 13:00 UTC -> 4000K, 100%
        set_stub_now(datetime(2026, 12, 27, 13, 0, tzinfo=timezone.utc))
        self.hass = StubHomeAssistant()
        self.recorded_light_calls: list[tuple[str, dict[str, Any], str]] = []

        async def _orig_turn_on(call: StubServiceCall) -> None:
            self.recorded_light_calls.append(
                ("turn_on", dict(call.data), call.context.id)
            )
            eids = call.data.get("entity_id", [])
            if isinstance(eids, str):
                eids = [eids]
            for eid in eids:
                prev = self.hass.states.get(eid)
                attrs = dict(prev.attributes) if prev else {}
                if "brightness_pct" in call.data:
                    attrs["brightness"] = round(float(call.data["brightness_pct"]) * 2.55)
                if "color_temp_kelvin" in call.data:
                    attrs["color_temp_kelvin"] = int(call.data["color_temp_kelvin"])
                    attrs["color_mode"] = "color_temp"
                if "rgb_color" in call.data:
                    attrs["rgb_color"] = tuple(call.data["rgb_color"])
                    attrs["color_mode"] = "rgb"
                self.hass.states.async_set(eid, "on", attrs, context=call.context)

        async def _orig_turn_off(call: StubServiceCall) -> None:
            self.recorded_light_calls.append(
                ("turn_off", dict(call.data), call.context.id)
            )
            eids = call.data.get("entity_id", [])
            if isinstance(eids, str):
                eids = [eids]
            for eid in eids:
                prev = self.hass.states.get(eid)
                attrs = dict(prev.attributes) if prev else {}
                self.hass.states.async_set(eid, "off", attrs, context=call.context)

        async def _orig_toggle(call: StubServiceCall) -> None:
            self.recorded_light_calls.append(
                ("toggle", dict(call.data), call.context.id)
            )

        self.hass.services.async_register("light", "turn_on", _orig_turn_on)
        self.hass.services.async_register("light", "turn_off", _orig_turn_off)
        self.hass.services.async_register("light", "toggle", _orig_toggle)

        # Register test lights
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.dining_up", labels={"adaptive"})
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.matter_lamp", labels={"adaptive", "no_transition"}
            )
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.ikea_ceiling", labels={"adaptive", "split"}
            )
        )
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.unmanaged_candle", labels=set())
        )

        self.hass.states.async_set(
            "light.dining_up",
            "off",
            {
                "supported_color_modes": ["color_temp", "xy"],
                "min_color_temp_kelvin": 2000,
                "max_color_temp_kelvin": 6500,
            },
            fire_event=False,
        )
        self.hass.states.async_set(
            "light.matter_lamp",
            "off",
            {
                "supported_color_modes": ["color_temp", "hs"],
                "min_color_temp_kelvin": 2700,
                "max_color_temp_kelvin": 6500,
            },
            fire_event=False,
        )
        self.hass.states.async_set(
            "light.ikea_ceiling",
            "off",
            {
                "supported_color_modes": ["color_temp"],
                "min_color_temp_kelvin": 2200,
                "max_color_temp_kelvin": 4000,
            },
            fire_event=False,
        )
        self.hass.states.async_set(
            "light.unmanaged_candle",
            "off",
            {"supported_color_modes": ["onoff"]},
            fire_event=False,
        )
        self.hass.states.async_set("input_select.house_mode", "Day", fire_event=False)
        self.hass.states.async_set("zone.home", "0", fire_event=False)

        self.hub = get_hub(self.hass)
        self.config = AdaptiveLightingConfig(
            name="House",
            target={"label_id": ["adaptive"]},
            split_target={"label_id": ["split"]},
            split_delay_ms=10,
            no_transition_target={"label_id": ["no_transition"]},
            intercept_turn_on=True,
            min_kelvin=2200,
            max_kelvin=4000,
            min_brightness_pct=10,
            max_brightness_pct=100,
            time_morning_start="05:30:00",
            time_peak_start="07:30:00",
            time_peak_end="20:00:00",
            time_evening_end="22:30:00",
            sleep_entity="input_select.house_mode",
            sleep_states=("Night",),
            sleep_color_mode=SLEEP_RGB_COLOR,
            sleep_kelvin=1800,
            sleep_rgb_color=(255, 0, 0),
            sleep_brightness_pct=5,
            pause_entity="input_select.house_mode",
            pause_states=("Cleaning", "Vacation"),
            presence_entity="zone.home",
            turn_on_transition_seconds=0.4,
            adaptation_transition_seconds=60.0,
            off_clear_delay_seconds=2.0,
        )
        self.manager = AdaptiveLightingManager(
            self.hass, "entry_house", self.config, self.hub
        )
        await self.manager.async_start()
        async_register_services(self.hass)

    async def asyncTearDown(self) -> None:
        await self.manager.async_shutdown()
        set_stub_now(None)

    async def test_zero_flash_turn_on_works_even_when_zone_home_is_zero(self) -> None:
        """Presence gating must NEVER block active light.turn_on calls."""
        self.assertTrue(self.hub.interceptor_active)
        await self.hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": ["light.dining_up", "light.matter_lamp", "light.unmanaged_candle"]},
            blocking=True,
        )

        # Expect 3 single-shot calls: unmanaged passthrough, dining_up with transition, matter_lamp without transition
        by_entity = {
            tuple(data["entity_id"]): data
            for svc, data, _ in self.recorded_light_calls
            if svc == "turn_on"
        }
        self.assertIn(("light.unmanaged_candle",), by_entity)
        self.assertNotIn("brightness_pct", by_entity[("light.unmanaged_candle",)])

        dining_call = by_entity[("light.dining_up",)]
        self.assertEqual(dining_call["brightness_pct"], 100)
        self.assertEqual(dining_call["color_temp_kelvin"], 4000)
        self.assertEqual(dining_call["transition"], 0.4)

        matter_call = by_entity[("light.matter_lamp",)]
        self.assertEqual(matter_call["brightness_pct"], 100)
        self.assertEqual(matter_call["color_temp_kelvin"], 4000)
        self.assertNotIn("transition", matter_call)

    async def test_split_light_sends_color_then_brightness(self) -> None:
        await self.hass.services.async_call(
            "light", "turn_on", {"entity_id": "light.ikea_ceiling"}, blocking=True
        )
        ikea_calls = [
            data
            for svc, data, _ in self.recorded_light_calls
            if svc == "turn_on" and data.get("entity_id") == ["light.ikea_ceiling"]
        ]
        self.assertEqual(len(ikea_calls), 2)
        self.assertEqual(ikea_calls[0]["color_temp_kelvin"], 4000)
        self.assertNotIn("brightness_pct", ikea_calls[0])
        self.assertEqual(ikea_calls[1]["brightness_pct"], 100)
        self.assertEqual(ikea_calls[1]["transition"], 0.4)

    async def test_toggle_interception_splits_on_and_off_lights(self) -> None:
        self.hass.states.async_set("light.dining_up", "on", {"brightness": 255}, fire_event=False)
        self.hass.states.async_set("light.matter_lamp", "off", {"supported_color_modes": ["color_temp"]}, fire_event=False)
        await self.hass.services.async_call(
            "light",
            "toggle",
            {"entity_id": ["light.dining_up", "light.matter_lamp"]},
            blocking=True,
        )
        off_calls = [d for s, d, _ in self.recorded_light_calls if s == "turn_off"]
        on_calls = [d for s, d, _ in self.recorded_light_calls if s == "turn_on"]
        self.assertEqual(off_calls[0]["entity_id"], ["light.dining_up"])
        self.assertEqual(on_calls[0]["entity_id"], ["light.matter_lamp"])
        self.assertEqual(on_calls[0]["color_temp_kelvin"], 4000)

    async def test_periodic_tick_respects_presence_gating(self) -> None:
        self.hass.states.async_set(
            "light.dining_up",
            "on",
            {"brightness": 255, "color_temp_kelvin": 3900, "supported_color_modes": ["color_temp"]},
            fire_event=False,
        )
        # zone.home is 0 -> periodic tick should not send light commands
        await self.manager._async_handle_periodic_tick(None)
        self.assertEqual(len(self.recorded_light_calls), 0)

        # zone.home becomes 1 -> periodic tick adapts
        self.hass.states.async_set("zone.home", "1", fire_event=False)
        await self.manager._async_handle_periodic_tick(None)
        self.assertEqual(len(self.recorded_light_calls), 1)

    async def test_external_turn_on_adapts_immediately_without_false_override(self) -> None:
        # Simulate physical Zigbee switch turning on light.dining_up at stale night setting
        self.hass.states.async_set(
            "light.dining_up",
            "on",
            {
                "brightness": 30,
                "color_temp_kelvin": 2200,
                "supported_color_modes": ["color_temp", "xy"],
            },
            context=StubContext(),
            fire_event=True,
        )
        await asyncio.sleep(0.02)
        self.assertEqual(len(self.recorded_light_calls), 1)
        self.assertEqual(self.recorded_light_calls[0][1]["brightness_pct"], 100)
        self.assertEqual(self.manager.get_overrides_map(), {})

    async def test_manual_override_and_per_light_off_clear_timer(self) -> None:
        # Turn on with explicit brightness -> keep_explicit locks brightness, adapts Kelvin
        await self.hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": "light.dining_up", "brightness_pct": 40},
            blocking=True,
        )
        overrides = self.manager.get_overrides_map()
        self.assertEqual(
            overrides, {"light.dining_up": {"brightness": True, "color": False}}
        )

        # Turn light off -> schedules individual 2s timer
        self.hass.states.async_set("light.dining_up", "off", {}, fire_event=True)
        self.assertEqual(len(self.hass.scheduled_callbacks), 1)
        delay, cb, cancelled = self.hass.scheduled_callbacks[0]
        self.assertEqual(delay, 2.0)
        self.assertFalse(cancelled)

        # Fire timer while still off -> clears override
        cb(None)
        self.assertEqual(self.manager.get_overrides_map(), {})

    async def test_sleep_last_writer_wins_and_independent_pause(self) -> None:
        # Turn on dining_up (RGB) and ikea_ceiling (Kelvin-only)
        self.hass.states.async_set(
            "light.dining_up",
            "on",
            {"supported_color_modes": ["color_temp", "xy"], "brightness": 255},
            fire_event=False,
        )
        self.hass.states.async_set(
            "light.ikea_ceiling",
            "on",
            {
                "supported_color_modes": ["color_temp"],
                "min_color_temp_kelvin": 2200,
                "max_color_temp_kelvin": 4000,
                "brightness": 255,
            },
            fire_event=False,
        )

        # House mode -> Night activates sleep mode
        self.hass.states.async_set("input_select.house_mode", "Night", fire_event=True)
        await asyncio.sleep(0.05)
        self.assertTrue(self.manager.sleep_mode)
        self.assertTrue(self.manager.snapshot.is_sleep_rgb_active)

        # Manual toggle off stays off until next Night transition
        await self.manager.async_set_sleep_mode(False, apply_now=False)
        self.assertFalse(self.manager.sleep_mode)

        # Disable master switch manually, then enter and exit Cleaning pause
        await self.manager.async_set_enabled(False, apply_now=False)
        self.hass.states.async_set("input_select.house_mode", "Cleaning", fire_event=True)
        self.assertTrue(self.manager.is_paused)
        self.assertEqual(self.manager.pause_reason, "Cleaning")
        self.hass.states.async_set("input_select.house_mode", "Day", fire_event=True)
        self.assertFalse(self.manager.is_paused)
        # Master switch MUST remain disabled after Cleaning ends!
        self.assertFalse(self.manager.enabled)

    async def test_services_validation_and_unload_restores_interceptor(self) -> None:
        with self.assertRaises(StubServiceValidationError):
            await self.hass.services.async_call(
                DOMAIN, SERVICE_SET_MANUAL_CONTROL, {"entity_id": "light.dining_up"}, blocking=True
            )

        await self.hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {"entity_id": "light.dining_up", "brightness": True},
            blocking=True,
        )
        self.assertTrue(self.manager.get_overrides_map()["light.dining_up"]["brightness"])

        await self.hass.services.async_call(
            DOMAIN,
            SERVICE_RESET_MANUAL_CONTROL,
            {"entity_id": "light.dining_up", "apply_after_reset": False},
            blocking=True,
        )
        self.assertEqual(self.manager.get_overrides_map(), {})

        self.hass.states.async_set(
            "light.dining_up",
            "on",
            {"supported_color_modes": ["color_temp"], "brightness": 100, "color_temp_kelvin": 2700},
            fire_event=False,
        )
        self.recorded_light_calls.clear()
        await self.hass.services.async_call(
            DOMAIN, SERVICE_APPLY, {"reset_overrides": True, "transition": 1.0}, blocking=True
        )
        self.assertEqual(len(self.recorded_light_calls), 1)
        self.assertEqual(self.recorded_light_calls[0][1]["transition"], 1.0)

        # Shutting down last entry cleanly uninstalls interceptor
        await self.manager.async_shutdown()
        self.assertFalse(self.hub.interceptor_active)

    async def test_ha_2026_params_schema_wrapping_roundtrip(self) -> None:
        """Verify HA 2026 entity-service schema that nests non-target keys under 'params'."""
        await self.manager.async_shutdown()
        self.recorded_light_calls.clear()

        def _ha_2026_turn_on_schema(data: dict[str, Any]) -> dict[str, Any]:
            if "params" in data:
                raise ValueError("not a valid option at 'params'")
            out: dict[str, Any] = {}
            params: dict[str, Any] = {}
            for key, val in data.items():
                if key == "entity_id":
                    out[key] = [val] if isinstance(val, str) else list(val)
                else:
                    params[key] = val
            out["params"] = params
            return out

        async def _ha_2026_orig_turn_on(call: StubServiceCall) -> None:
            self.assertIn("params", call.data)
            self.recorded_light_calls.append(
                ("turn_on", dict(call.data), call.context.id)
            )

        self.hass.services.async_register(
            "light", "turn_on", _ha_2026_orig_turn_on, schema=_ha_2026_turn_on_schema
        )

        self.manager = AdaptiveLightingManager(
            self.hass, "entry_house", self.config, self.hub
        )
        await self.manager.async_start()

        # 1. Bare turn-on -> injects circadian brightness_pct + color_temp_kelvin into params
        await self.hass.services.async_call(
            "light", "turn_on", {"entity_id": "light.dining_up"}, blocking=True
        )
        self.assertEqual(len(self.recorded_light_calls), 1)
        params = self.recorded_light_calls[0][1]["params"]
        self.assertEqual(params["brightness_pct"], 100)
        self.assertEqual(params["color_temp_kelvin"], 4000)

        # 2. Explicit brightness dim -> detects brightness inside params, sets override
        self.recorded_light_calls.clear()
        await self.hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": "light.dining_up", "brightness_pct": 46},
            blocking=True,
        )
        self.assertEqual(
            self.manager.get_overrides_map(),
            {"light.dining_up": {"brightness": True, "color": False}},
        )
        dim_params = self.recorded_light_calls[0][1]["params"]
        self.assertEqual(dim_params["brightness_pct"], 46)
        # Default manual_override_policy is stop_all, so color is left untouched when brightness is overridden
        self.assertNotIn("color_temp_kelvin", dim_params)

        # 3. Unmanaged light passthrough -> does not double-validate params
        self.recorded_light_calls.clear()
        await self.hass.services.async_call(
            "light", "turn_on", {"entity_id": "light.unmanaged_candle"}, blocking=True
        )
        self.assertEqual(len(self.recorded_light_calls), 1)
        self.assertEqual(self.recorded_light_calls[0][1]["params"], {})


if __name__ == "__main__":
    unittest.main()
