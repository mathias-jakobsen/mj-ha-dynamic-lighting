"""Unit tests for Dynamic Scenes math engine, drift detection, subentry flow, entities, and circadian handoff."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import unittest
from typing import Any

from tests.ha_stubs import (
    StubConfigEntry,
    StubConfigSubentry,
    StubEntityEntry,
    StubHomeAssistant,
    StubServiceValidationError,
    install_ha_stubs,
    set_stub_now,
)

install_ha_stubs()

from custom_components.dynamic_lighting.binary_sensor import (  # noqa: E402
    DynamicSceneActiveBinarySensor,
)
from custom_components.dynamic_lighting.button import (  # noqa: E402
    DynamicSceneStopButton,
)
from custom_components.dynamic_lighting.config_flow import (  # noqa: E402
    DynamicSceneSubentryFlow,
)
from custom_components.dynamic_lighting.const import (  # noqa: E402
    CONF_NAME,
    CONF_NO_TRANSITION_TARGET,
    CONF_SCENE_ANIMATION_MODE,
    CONF_SCENE_DIRECTION,
    CONF_SCENE_SETTLE_DELAY_SECONDS,
    CONF_SCENE_STEP_INTERVAL_SECONDS,
    CONF_SCENE_TARGET,
    CONF_SCENE_TRANSITION_SECONDS,
    CONF_SPLIT_DELAY_MS,
    CONF_SPLIT_TARGET,
    CONF_TARGET,
    DOMAIN,
    SCENE_DIRECTION_PING_PONG,
    SCENE_DIRECTION_REVERSE,
    SCENE_MODE_EMBER_FLICKER,
    SCENE_MODE_ORGANIC_DRIFT,
    SCENE_MODE_PALETTE_ROTATION,
    SCENE_MODE_PALETTE_SHUFFLE,
    SCENE_MODE_PHASE_WAVE,
    SERVICE_START_SCENE,
    SERVICE_STOP_SCENE,
    SUBENTRY_TYPE_DYNAMIC_SCENE,
)
from custom_components.dynamic_lighting.dynamic_scenes import (  # noqa: E402
    DynamicSceneConfig,
    calculate_dynamic_scene_step,
    capture_scene_baseline,
    evaluate_light_drift,
)
from custom_components.dynamic_lighting.interceptor import get_hub  # noqa: E402
from custom_components.dynamic_lighting.manager import (  # noqa: E402
    DynamicLightingConfig,
    DynamicLightingManager,
)
from custom_components.dynamic_lighting.number import (  # noqa: E402
    SCENE_NUMBER_SPECS,
    DynamicSceneConfigNumber,
)
from custom_components.dynamic_lighting.select import (  # noqa: E402
    SCENE_SELECT_SPECS,
    DynamicSceneConfigSelect,
)
from custom_components.dynamic_lighting.services import (  # noqa: E402
    async_register_services,
)
from custom_components.dynamic_lighting.switch import (  # noqa: E402
    DynamicSceneEnabledSwitch,
)


class TestDynamicScenesEngine(unittest.IsolatedAsyncioTestCase):
    """Verify Dynamic Scene math, sub-stepping, drift detection, subentry flow, and circadian handoff."""

    async def asyncSetUp(self) -> None:
        set_stub_now(datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc))
        self.hass = StubHomeAssistant()
        self.light_calls: list[dict[str, Any]] = []

        async def _fake_turn_on(call: Any) -> None:
            self.light_calls.append(dict(call.data))

        async def _fake_toggle(call: Any) -> None:
            self.light_calls.append({"_toggle": True, **dict(call.data)})

        self.hass.services.async_register("light", "turn_on", _fake_turn_on)
        self.hass.services.async_register("light", "toggle", _fake_toggle)
        async_register_services(self.hass)

        # Register 3 lights: standard HS light, Govee no-transition HS light, IKEA split CT light
        self.hass.entity_registry.add(StubEntityEntry(entity_id="light.hue_strip"))
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.govee_lamp", labels={"no_transition"})
        )
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.ikea_bulb", labels={"split"})
        )
        self.hass.entity_registry.add(StubEntityEntry(entity_id="light.candle_relay"))

        self.hass.states.async_set(
            "light.hue_strip",
            "on",
            {
                "supported_color_modes": ["hs", "color_temp"],
                "color_mode": "hs",
                "supported_features": 32,
                "brightness": 153,  # 60%
                "hs_color": (210.0, 80.0),
                "min_color_temp_kelvin": 2000,
                "max_color_temp_kelvin": 6500,
            },
            fire_event=False,
        )
        self.hass.states.async_set(
            "light.govee_lamp",
            "on",
            {
                "supported_color_modes": ["hs"],
                "color_mode": "hs",
                "supported_features": 32,  # overridden by no_transition label
                "brightness": 128,  # 50%
                "hs_color": (300.0, 75.0),
            },
            fire_event=False,
        )
        self.hass.states.async_set(
            "light.ikea_bulb",
            "on",
            {
                "supported_color_modes": ["color_temp"],
                "color_mode": "color_temp",
                "supported_features": 32,
                "brightness": 204,  # 80%
                "color_temp_kelvin": 2700,
                "min_color_temp_kelvin": 2200,
                "max_color_temp_kelvin": 4000,
            },
            fire_event=False,
        )
        self.hass.states.async_set(
            "light.candle_relay",
            "on",
            {
                "supported_color_modes": ["onoff"],
                "color_mode": "onoff",
                "supported_features": 0,
            },
            fire_event=False,
        )
        self.hass.states.async_set(
            "scene.gaming",
            "2026-12-30T12:00:00+00:00",
            {
                "entity_id": [
                    "light.hue_strip",
                    "light.govee_lamp",
                    "light.ikea_bulb",
                    "light.candle_relay",
                ]
            },
            fire_event=False,
        )

        self.subentry = StubConfigSubentry(
            subentry_id="scene_sub_1",
            subentry_type=SUBENTRY_TYPE_DYNAMIC_SCENE,
            title="Gaming scene",
            data={
                CONF_NAME: "Gaming scene",
                CONF_SCENE_TARGET: {"entity_id": ["scene.gaming"]},
                CONF_SCENE_ANIMATION_MODE: SCENE_MODE_ORGANIC_DRIFT,
                CONF_SCENE_DIRECTION: SCENE_DIRECTION_PING_PONG,
                CONF_SCENE_STEP_INTERVAL_SECONDS: 2.0,
                CONF_SCENE_TRANSITION_SECONDS: 1.0,
                CONF_SCENE_SETTLE_DELAY_SECONDS: 0.0,
            },
        )
        self.entry = StubConfigEntry(
            entry_id="dl_profile_1",
            title="Main house",
            data={
                CONF_NAME: "Main house",
                CONF_TARGET: {
                    "entity_id": [
                        "light.hue_strip",
                        "light.govee_lamp",
                        "light.ikea_bulb",
                    ]
                },
                CONF_SPLIT_TARGET: {"label_id": ["split"]},
                CONF_SPLIT_DELAY_MS: 0,
                CONF_NO_TRANSITION_TARGET: {"label_id": ["no_transition"]},
            },
            subentries={"scene_sub_1": self.subentry},
        )
        self.hub = get_hub(self.hass)
        self.manager = DynamicLightingManager(
            hass=self.hass,
            entry_id=self.entry.entry_id,
            config=DynamicLightingConfig.from_mappings(
                self.entry.data, self.entry.options
            ),
            hub=self.hub,
            entry=self.entry,
        )
        self.manager.profile_device_id = "profile_dev_1"
        await self.manager.async_start()

    async def asyncTearDown(self) -> None:
        await self.manager.async_shutdown()

    def test_baseline_capture_modes_software_substeps_and_split_lights(self) -> None:
        resolved = self.manager.resolved_targets
        baseline = capture_scene_baseline(
            self.hass,
            "scene.gaming",
            split_lights=resolved.split_lights,
            no_transition_lights=resolved.no_transition_lights,
        )
        # On/off candle relay is excluded; 3 modulatable lights remain in scene order
        self.assertEqual(
            baseline.active_light_entities,
            ["light.hue_strip", "light.govee_lamp", "light.ikea_bulb"],
        )
        self.assertFalse(baseline.lights["light.govee_lamp"].supports_transition)
        self.assertTrue(baseline.lights["light.hue_strip"].supports_transition)
        self.assertTrue(baseline.lights["light.ikea_bulb"].is_split_light)
        self.assertEqual(len(baseline.color_palette), 2)

        # Test all 5 mathematical modes and software sub-stepping
        for mode in (
            SCENE_MODE_ORGANIC_DRIFT,
            SCENE_MODE_PALETTE_ROTATION,
            SCENE_MODE_PALETTE_SHUFFLE,
            SCENE_MODE_PHASE_WAVE,
            SCENE_MODE_EMBER_FLICKER,
        ):
            cfg = DynamicSceneConfig(
                animation_mode=mode,
                direction=SCENE_DIRECTION_REVERSE,
                transition_seconds=8.0,
                software_transition_enable=True,
                software_transition_steps=4,
            )
            plan = calculate_dynamic_scene_step(
                baseline=baseline,
                active_light_entities=baseline.active_light_entities,
                step_index=1,
                config=cfg,
            )
            self.assertEqual(plan.total_sub_steps, 4)
            self.assertEqual(len(plan.frames), 4)
            # Frame 1 includes hardware lights + govee; frames 2..4 only include govee (no-transition)
            frame1_ids = {cmd.entity_id for cmd in plan.frames[0].commands}
            self.assertEqual(
                frame1_ids,
                {"light.govee_lamp", "light.hue_strip", "light.ikea_bulb"},
            )
            frame2_ids = {cmd.entity_id for cmd in plan.frames[1].commands}
            self.assertEqual(frame2_ids, {"light.govee_lamp"})
            ikea_cmd = next(
                cmd for cmd in plan.frames[0].commands if cmd.entity_id == "light.ikea_bulb"
            )
            self.assertTrue(ikea_cmd.is_split_light)
            self.assertIn("color_temp_kelvin", ikea_cmd.split_color_data)
            self.assertIn("brightness_pct", ikea_cmd.split_brightness_data)

    def test_drift_detection_handles_brightness_hue_mode_and_off(self) -> None:
        baseline = capture_scene_baseline(self.hass, "scene.gaming")
        hue_base = baseline.lights["light.hue_strip"]

        # Within tolerance -> None
        self.assertIsNone(
            evaluate_light_drift(
                light_state=self.hass.states.get("light.hue_strip"),
                baseline=hue_base,
                manual_override_detection=True,
                brightness_tolerance_pct=15,
                hue_tolerance=25,
                saturation_tolerance=20,
                kelvin_tolerance=250,
            )
        )
        # Switched to white mode -> detected
        self.hass.states.async_set(
            "light.hue_strip",
            "on",
            {"color_mode": "color_temp", "brightness": 153, "color_temp_kelvin": 3000},
            fire_event=False,
        )
        self.assertEqual(
            evaluate_light_drift(
                light_state=self.hass.states.get("light.hue_strip"),
                baseline=hue_base,
                manual_override_detection=True,
                brightness_tolerance_pct=15,
                hue_tolerance=25,
                saturation_tolerance=20,
                kelvin_tolerance=250,
            ),
            "manual_mode_change_to_white",
        )
        # Turned off -> turned_off
        self.hass.states.async_set("light.hue_strip", "off", {}, fire_event=False)
        self.assertEqual(
            evaluate_light_drift(
                light_state=self.hass.states.get("light.hue_strip"),
                baseline=hue_base,
                manual_override_detection=True,
                brightness_tolerance_pct=15,
                hue_tolerance=25,
                saturation_tolerance=20,
                kelvin_tolerance=250,
            ),
            "turned_off",
        )

    async def test_scene_lifecycle_circadian_handoff_entities_and_services(self) -> None:
        controller = self.manager.scene_controllers["scene_sub_1"]
        sw = DynamicSceneEnabledSwitch(controller)
        active_bs = DynamicSceneActiveBinarySensor(controller)
        stop_btn = DynamicSceneStopButton(controller)
        mode_sel = DynamicSceneConfigSelect(controller, SCENE_SELECT_SPECS[0])
        interval_num = DynamicSceneConfigNumber(controller, SCENE_NUMBER_SPECS[0])

        # Verify via_device_id links cleanly to parent profile device without via_device
        self.assertNotIn("via_device", active_bs._attr_device_info)
        self.assertEqual(
            active_bs._attr_device_info.get("via_device_id"),
            "profile_dev_1",
        )

        # Live CONFIG entity updates persist directly to subentry.data
        await mode_sel.async_select_option(SCENE_MODE_PHASE_WAVE)
        await interval_num.async_set_native_value(15.0)
        self.assertEqual(controller.config.animation_mode, SCENE_MODE_PHASE_WAVE)
        self.assertEqual(controller.config.step_interval_seconds, 15.0)
        self.assertEqual(self.subentry.data[CONF_SCENE_ANIMATION_MODE], SCENE_MODE_PHASE_WAVE)

        # Start scene via service action -> claims lights and blocks circadian updates
        await self.hass.services.async_call(
            DOMAIN,
            SERVICE_START_SCENE,
            {"scene_entity_id": "scene.gaming", "skip_settle": True},
            blocking=True,
        )
        await asyncio.sleep(0.05)

        self.assertTrue(sw.is_on)
        self.assertTrue(active_bs.is_on)
        self.assertTrue(self.hub.is_light_owned_by_dynamic_scene("light.hue_strip"))

        # Circadian async_apply MUST skip all scene-owned lights
        adjusted_while_scene = await self.manager.async_apply(is_periodic=True)
        self.assertEqual(adjusted_while_scene, 0)

        # Stop scene with apply_circadian=True -> releases lights and restores circadian immediately
        self.light_calls.clear()
        await self.hass.services.async_call(
            DOMAIN,
            SERVICE_STOP_SCENE,
            {"scene_entity_id": "scene.gaming", "apply_circadian": True},
            blocking=True,
        )
        self.assertFalse(active_bs.is_on)
        self.assertFalse(self.hub.is_light_owned_by_dynamic_scene("light.hue_strip"))
        self.assertGreater(len(self.light_calls), 0)

        # Stop button also works cleanly
        await controller.async_start_scene("scene.gaming", skip_settle=True)
        await asyncio.sleep(0.02)
        await stop_btn.async_press()
        self.assertFalse(controller.is_active)

        # Invalid scene entity raises translated ServiceValidationError
        with self.assertRaises(StubServiceValidationError) as ctx:
            await self.hass.services.async_call(
                DOMAIN,
                SERVICE_START_SCENE,
                {"scene_entity_id": "light.hue_strip"},
                blocking=True,
            )
        self.assertEqual(ctx.exception.translation_key, "invalid_scene_entity")

    async def test_dynamic_scene_subentry_flow_user_and_reconfigure(self) -> None:
        flow = DynamicSceneSubentryFlow()
        flow._parent_entry = self.entry

        # Validation rejects empty target
        bad = await flow.async_step_user(
            {CONF_NAME: "Test", CONF_SCENE_TARGET: {}}
        )
        self.assertEqual(bad["type"], "form")
        self.assertIn(CONF_SCENE_TARGET, bad["errors"])

        # Valid creation succeeds
        created = await flow.async_step_user(
            {
                CONF_NAME: "Cozy evening",
                CONF_SCENE_TARGET: {"entity_id": ["scene.gaming"]},
                CONF_SCENE_ANIMATION_MODE: SCENE_MODE_EMBER_FLICKER,
            }
        )
        self.assertEqual(created["type"], "create_entry")
        self.assertEqual(created["title"], "Cozy evening")
        self.assertEqual(
            created["data"][CONF_SCENE_ANIMATION_MODE], SCENE_MODE_EMBER_FLICKER
        )

        # Reconfigure updates subentry cleanly
        flow._reconfigure_subentry = self.subentry
        updated = await flow.async_step_reconfigure(
            {
                CONF_NAME: "Gaming updated",
                CONF_SCENE_TARGET: {"entity_id": ["scene.gaming"]},
                CONF_SCENE_ANIMATION_MODE: SCENE_MODE_PALETTE_ROTATION,
            }
        )
        self.assertEqual(updated["type"], "abort")
        self.assertEqual(updated["reason"], "reconfigure_successful")
        self.assertEqual(self.subentry.title, "Gaming updated")


if __name__ == "__main__":
    unittest.main()
