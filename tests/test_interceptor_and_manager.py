"""Unit tests for zero-flash interception, hardware groups, batching, transitions, and services."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any
import unittest

from tests.ha_stubs import (
    StubAreaEntry,
    StubContext,
    StubEntityEntry,
    StubHomeAssistant,
    StubServiceCall,
    StubServiceValidationError,
    install_ha_stubs,
    set_stub_now,
)

install_ha_stubs()

from custom_components.dynamic_lighting.const import (  # noqa: E402
    DOMAIN,
    SERVICE_APPLY,
    SERVICE_RESET_MANUAL_CONTROL,
    SERVICE_SET_MANUAL_CONTROL,
    SLEEP_RGB_COLOR,
)
from custom_components.dynamic_lighting.interceptor import get_hub  # noqa: E402
from custom_components.dynamic_lighting.manager import (  # noqa: E402
    DynamicLightingConfig,
    DynamicLightingManager,
)
from custom_components.dynamic_lighting.services import (  # noqa: E402
    async_register_services,
)


class TestInterceptorAndManager(unittest.IsolatedAsyncioTestCase):
    """End-to-end async tests for interception, smart groups, batching, transitions, and services."""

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
        self.config = DynamicLightingConfig(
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
        self.manager = DynamicLightingManager(
            self.hass, "entry_house", self.config, self.hub
        )
        await self.manager.async_start()
        async_register_services(self.hass)

    async def asyncTearDown(self) -> None:
        await self.manager.async_shutdown()
        set_stub_now(None)

    def _register_zha_bathroom_group(self) -> None:
        """Helper to add a 3-spot ZHA hardware multicast group to the test hass."""
        self.hass.area_registry.add(StubAreaEntry(id="bathroom", name="Bathroom"))
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.bath_spots",
                area_id="bathroom",
                labels={"adaptive"},
                platform="zha",
            )
        )
        for idx in (1, 2, 3):
            eid = f"light.bath_{idx}"
            self.hass.entity_registry.add(
                StubEntityEntry(
                    entity_id=eid,
                    area_id="bathroom",
                    labels={"adaptive"},
                    platform="zha",
                )
            )
            self.hass.states.async_set(
                eid,
                "off",
                {
                    "supported_color_modes": ["color_temp"],
                    "min_color_temp_kelvin": 2000,
                    "max_color_temp_kelvin": 6500,
                },
                fire_event=False,
            )
        self.hass.states.async_set(
            "light.bath_spots",
            "off",
            {
                "supported_color_modes": ["color_temp"],
                "min_color_temp_kelvin": 2000,
                "max_color_temp_kelvin": 6500,
                "group_entities": ["light.bath_1", "light.bath_2", "light.bath_3"],
            },
            fire_event=False,
        )
        self.manager.refresh_targets()

    async def test_zero_flash_turn_on_works_even_when_zone_home_is_zero(self) -> None:
        """Presence gating must NEVER block active light.turn_on calls."""
        self.assertTrue(self.hub.interceptor_active)
        await self.hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": ["light.dining_up", "light.matter_lamp", "light.unmanaged_candle"]},
            blocking=True,
        )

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

    async def test_redundant_hardware_group_child_suppression_on_mixed_turn_on(self) -> None:
        """Calling turn_on with both a ZHA group and its members sends only 1 multicast call."""
        self._register_zha_bathroom_group()
        await self.hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": ["light.bath_spots", "light.bath_1", "light.bath_2", "light.bath_3"]},
            blocking=True,
        )
        turn_on_calls = [d for s, d, _ in self.recorded_light_calls if s == "turn_on"]
        self.assertEqual(len(turn_on_calls), 1)
        self.assertEqual(turn_on_calls[0]["entity_id"], ["light.bath_spots"])
        self.assertEqual(turn_on_calls[0]["brightness_pct"], 100)
        self.assertEqual(turn_on_calls[0]["color_temp_kelvin"], 4000)

    async def test_single_member_bare_turn_on_adapts_member(self) -> None:
        """Turning on a single hardware-group member bulb adapts it cleanly."""
        self._register_zha_bathroom_group()
        await self.hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": "light.bath_1"},
            blocking=True,
        )
        turn_on_calls = [d for s, d, _ in self.recorded_light_calls if s == "turn_on"]
        self.assertEqual(len(turn_on_calls), 1)
        self.assertEqual(turn_on_calls[0]["entity_id"], ["light.bath_1"])
        self.assertEqual(turn_on_calls[0]["brightness_pct"], 100)
        self.assertEqual(turn_on_calls[0]["color_temp_kelvin"], 4000)

    async def test_dynamic_multicast_to_sibling_unicast_fallback_and_recovery(self) -> None:
        """Overriding 1 member switches group adaptation to non-overridden siblings, then back."""
        self._register_zha_bathroom_group()
        self.hass.states.async_set("zone.home", "1", fire_event=False)

        # Turn on entire bathroom ZHA group at midday (4000K, 100%)
        for eid in ("light.bath_spots", "light.bath_1", "light.bath_2", "light.bath_3"):
            self.hass.states.async_set(
                eid,
                "on",
                {
                    "supported_color_modes": ["color_temp"],
                    "min_color_temp_kelvin": 2000,
                    "max_color_temp_kelvin": 6500,
                    "brightness": 255,
                    "color_temp_kelvin": 4000,
                    "group_entities": (
                        ["light.bath_1", "light.bath_2", "light.bath_3"]
                        if eid == "light.bath_spots"
                        else None
                    ),
                },
                fire_event=False,
            )

        # User manually dims bath_1 to 30%
        await self.hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": "light.bath_1", "brightness_pct": 30},
            blocking=True,
        )
        self.assertIn("light.bath_1", self.manager.get_overrides_map())
        self.assertNotIn("light.bath_spots", self.manager.get_overrides_map())

        # Evening arrives (21:15 UTC -> warmer Kelvin, dimmer brightness)
        set_stub_now(datetime(2026, 12, 27, 21, 15, tzinfo=timezone.utc))
        self.recorded_light_calls.clear()
        await self.manager._async_handle_periodic_tick(None)

        # Must NOT send multicast to light.bath_spots; must batch siblings bath_2 + bath_3
        turn_on_calls = [d for s, d, _ in self.recorded_light_calls if s == "turn_on"]
        self.assertEqual(len(turn_on_calls), 1)
        self.assertEqual(
            sorted(turn_on_calls[0]["entity_id"]), ["light.bath_2", "light.bath_3"]
        )

        # Turn bath_1 off (ZHA group state now reflects remaining on siblings bath_2 & bath_3)
        self.hass.states.async_set("light.bath_1", "off", {}, fire_event=True)
        bath_2_st = self.hass.states.get("light.bath_2")
        assert bath_2_st is not None
        self.hass.states.async_set(
            "light.bath_spots",
            "on",
            {
                **bath_2_st.attributes,
                "group_entities": ["light.bath_1", "light.bath_2", "light.bath_3"],
            },
            fire_event=False,
        )
        self.assertTrue(len(self.hass.scheduled_callbacks) >= 1)
        _, cb, _ = self.hass.scheduled_callbacks[-1]
        cb(None)
        self.assertEqual(self.manager.get_overrides_map(), {})

        # Next periodic tick (5 min later) returns to single-packet multicast on light.bath_spots!
        set_stub_now(datetime(2026, 12, 27, 21, 20, tzinfo=timezone.utc))
        self.recorded_light_calls.clear()
        await self.manager._async_handle_periodic_tick(None)
        turn_on_calls = [d for s, d, _ in self.recorded_light_calls if s == "turn_on"]
        self.assertEqual(len(turn_on_calls), 1)
        self.assertEqual(turn_on_calls[0]["entity_id"], ["light.bath_spots"])

    async def test_dynamic_payload_batching_groups_identical_commands(self) -> None:
        """Lights sharing identical target payload batch into a single light.turn_on call."""
        for eid, max_k in (
            ("light.batch_a", 6500),
            ("light.batch_b", 6500),
            ("light.clamped_warm", 3000),
        ):
            self.hass.entity_registry.add(
                StubEntityEntry(entity_id=eid, labels={"adaptive"})
            )
            self.hass.states.async_set(
                eid,
                "on",
                {
                    "supported_color_modes": ["color_temp"],
                    "min_color_temp_kelvin": 2000,
                    "max_color_temp_kelvin": max_k,
                    "brightness": 80,
                    "color_temp_kelvin": 2400,
                },
                fire_event=False,
            )
        self.hass.states.async_set(
            "light.dining_up",
            "on",
            {
                "supported_color_modes": ["color_temp"],
                "min_color_temp_kelvin": 2000,
                "max_color_temp_kelvin": 6500,
                "brightness": 80,
                "color_temp_kelvin": 2400,
            },
            fire_event=False,
        )
        self.manager.refresh_targets()
        self.recorded_light_calls.clear()

        await self.manager.async_apply(transition=2.0, is_mode_transition=True)

        turn_on_calls = [d for s, d, _ in self.recorded_light_calls if s == "turn_on"]
        self.assertEqual(len(turn_on_calls), 2)
        buckets = {tuple(sorted(call["entity_id"])): call for call in turn_on_calls}
        self.assertIn(("light.batch_a", "light.batch_b", "light.dining_up"), buckets)
        self.assertEqual(
            buckets[("light.batch_a", "light.batch_b", "light.dining_up")][
                "color_temp_kelvin"
            ],
            4000,
        )
        self.assertIn(("light.clamped_warm",), buckets)
        self.assertEqual(buckets[("light.clamped_warm",)]["color_temp_kelvin"], 3000)

    async def test_periodic_transition_clamping_and_range_aware_drift_protection(self) -> None:
        """Periodic transition clamps to 80% of interval; in-range reports do not false-override."""
        self.hass.states.async_set("zone.home", "1", fire_event=False)
        # Set evening time (21:15 UTC -> ~55% brightness, ~3100K) while light is at 100%, 4000K
        set_stub_now(datetime(2026, 12, 27, 21, 15, tzinfo=timezone.utc))
        self.hass.states.async_set(
            "light.dining_up",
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

        # update_interval_seconds=60, adaptation_transition_seconds=60.0 -> clamped to 48.0s
        await self.manager._async_handle_periodic_tick(None)
        self.assertEqual(len(self.recorded_light_calls), 1)
        sent = self.recorded_light_calls[0][1]
        self.assertEqual(sent["transition"], 48.0)
        target_pct = sent["brightness_pct"]
        target_k = sent["color_temp_kelvin"]

        # Mid-transition state report inside [target, start] must NOT trigger false override
        mid_pct = round((100 + target_pct) / 2)
        mid_k = round((4000 + target_k) / 2)
        self.hass.states.async_set(
            "light.dining_up",
            "on",
            {
                "supported_color_modes": ["color_temp"],
                "brightness": round(mid_pct * 2.55),
                "color_temp_kelvin": mid_k,
            },
            context=StubContext(),
            fire_event=True,
        )
        self.assertEqual(self.manager.get_overrides_map(), {})

        # Sudden manual jump far outside the transition range triggers override immediately!
        self.hass.states.async_set(
            "light.dining_up",
            "on",
            {
                "supported_color_modes": ["color_temp"],
                "brightness": round(10 * 2.55),
                "color_temp_kelvin": mid_k,
            },
            context=StubContext(),
            fire_event=True,
        )
        self.assertEqual(
            self.manager.get_overrides_map(),
            {"light.dining_up": {"brightness": True, "color": False}},
        )

    async def test_post_startup_sync_on_homeassistant_started(self) -> None:
        """Manager refreshes late-loading hardware groups and syncs on lights on HA start."""
        await self.manager.async_shutdown()
        self.recorded_light_calls.clear()

        self.hass.is_running = False
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.late_spots",
                labels={"adaptive"},
                platform="zha",
            )
        )
        # Before startup finishes, group_entities is not populated yet
        self.hass.states.async_set("light.late_spots", "off", {}, fire_event=False)
        self.hass.states.async_set(
            "light.dining_up",
            "on",
            {
                "supported_color_modes": ["color_temp"],
                "brightness": 50,
                "color_temp_kelvin": 2200,
            },
            fire_event=False,
        )

        self.manager = DynamicLightingManager(
            self.hass, "entry_house", self.config, self.hub
        )
        await self.manager.async_start()
        self.assertNotIn("light.late_spots", self.manager.resolved_targets.hardware_groups)

        # ZHA finishes initializing group_entities and HA fires homeassistant_started
        self.hass.states.async_set(
            "light.late_spots",
            "off",
            {"group_entities": ["light.late_1", "light.late_2"]},
            fire_event=False,
        )
        self.hass.bus.async_fire("homeassistant_started")
        await asyncio.sleep(0.05)

        self.assertIn("light.late_spots", self.manager.resolved_targets.hardware_groups)
        self.assertTrue(
            any(
                s == "turn_on" and "light.dining_up" in d.get("entity_id", [])
                for s, d, _ in self.recorded_light_calls
            )
        )

    async def test_shutdown_guard_suppresses_ticks_and_apply(self) -> None:
        """Manager halts periodic ticks and light commands immediately on HA shutdown."""
        self.hass.states.async_set("zone.home", "1", fire_event=False)
        self.hass.states.async_set(
            "light.dining_up",
            "on",
            {"supported_color_modes": ["color_temp"], "brightness": 50, "color_temp_kelvin": 2200},
            fire_event=False,
        )
        self.recorded_light_calls.clear()

        self.hass.is_stopping = True
        self.hass.bus.async_fire("homeassistant_stop")
        await self.manager._async_handle_periodic_tick(None)
        applied = await self.manager.async_apply(is_mode_transition=True)
        self.assertEqual(applied, 0)
        self.assertEqual(len(self.recorded_light_calls), 0)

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

        self.hass.states.async_set("light.dining_up", "off", {}, fire_event=True)
        self.assertEqual(len(self.hass.scheduled_callbacks), 1)
        delay, cb, cancelled = self.hass.scheduled_callbacks[0]
        self.assertEqual(delay, 2.0)
        self.assertFalse(cancelled)

        cb(None)
        self.assertEqual(self.manager.get_overrides_map(), {})

    async def test_sleep_last_writer_wins_and_independent_pause(self) -> None:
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

        self.hass.states.async_set("input_select.house_mode", "Night", fire_event=True)
        await asyncio.sleep(0.05)
        self.assertTrue(self.manager.sleep_mode)
        self.assertTrue(self.manager.snapshot.is_sleep_rgb_active)

        await self.manager.async_set_sleep_mode(False, apply_now=False)
        self.assertFalse(self.manager.sleep_mode)

        await self.manager.async_set_enabled(False, apply_now=False)
        self.hass.states.async_set("input_select.house_mode", "Cleaning", fire_event=True)
        self.assertTrue(self.manager.is_paused)
        self.assertEqual(self.manager.pause_reason, "Cleaning")
        self.hass.states.async_set("input_select.house_mode", "Day", fire_event=True)
        self.assertFalse(self.manager.is_paused)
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

        self.manager = DynamicLightingManager(
            self.hass, "entry_house", self.config, self.hub
        )
        await self.manager.async_start()

        await self.hass.services.async_call(
            "light", "turn_on", {"entity_id": "light.dining_up"}, blocking=True
        )
        self.assertEqual(len(self.recorded_light_calls), 1)
        params = self.recorded_light_calls[0][1]["params"]
        self.assertEqual(params["brightness_pct"], 100)
        self.assertEqual(params["color_temp_kelvin"], 4000)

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
        self.assertNotIn("color_temp_kelvin", dim_params)

        self.recorded_light_calls.clear()
        await self.hass.services.async_call(
            "light", "turn_on", {"entity_id": "light.unmanaged_candle"}, blocking=True
        )
        self.assertEqual(len(self.recorded_light_calls), 1)
        self.assertEqual(self.recorded_light_calls[0][1]["params"], {})

    async def test_dynamic_areas_group_passthrough_and_services_member_resolution(
        self,
    ) -> None:
        """Dynamic Areas groups pass through outer turn_on intact and expand cleanly in services."""
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.house_lights",
                platform="dynamic_areas",
            )
        )
        self.hass.states.async_set(
            "light.house_lights",
            "on",
            {
                "entity_id": ["light.dining_up", "light.matter_lamp"],
                "is_dynamic_areas_group": True,
                "group_scope": "house",
                "group_role": "all",
            },
            fire_event=False,
        )

        # Outer turn_on on Dynamic Areas group must NOT be expanded by interceptor
        # (so Dynamic Areas can apply active-only filtering before issuing inner turn_on calls)
        self.recorded_light_calls.clear()
        await self.hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": "light.house_lights", "brightness_pct": 50},
            blocking=True,
        )
        self.assertEqual(len(self.recorded_light_calls), 1)
        self.assertEqual(self.recorded_light_calls[0][1]["entity_id"], "light.house_lights")
        self.assertEqual(self.recorded_light_calls[0][1]["brightness_pct"], 50)
        self.assertEqual(self.manager.get_overrides_map(), {})

        # Calling dynamic_lighting.set_manual_control on a Dynamic Areas group expands to concrete members
        await self.hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {"entity_id": "light.house_lights", "brightness": True},
            blocking=True,
        )
        overrides = self.manager.get_overrides_map()
        self.assertTrue(overrides["light.dining_up"]["brightness"])
        self.assertTrue(overrides["light.matter_lamp"]["brightness"])

        # Hardware group child resolution in services.py (regression for get_member_parent tuple)
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.hw_spots", labels={"adaptive"}, platform="zha"
            )
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.hw_spot_1", labels={"adaptive"}, platform="zha"
            )
        )
        self.hass.states.async_set(
            "light.hw_spots",
            "off",
            {"group_entities": ["light.hw_spot_1"]},
            fire_event=False,
        )
        self.manager.refresh_targets()

        await self.hass.services.async_call(
            DOMAIN,
            SERVICE_SET_MANUAL_CONTROL,
            {"entity_id": "light.hw_spot_1", "color": True},
            blocking=True,
        )
        self.assertTrue(self.manager.get_overrides_map()["light.hw_spot_1"]["color"])


if __name__ == "__main__":
    unittest.main()
