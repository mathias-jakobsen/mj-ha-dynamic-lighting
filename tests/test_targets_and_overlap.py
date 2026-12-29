"""Unit tests for target resolution, smart group intelligence, and multi-profile overlap."""

from __future__ import annotations

import unittest

from tests.ha_stubs import (
    StubAreaEntry,
    StubDeviceEntry,
    StubEntityEntry,
    StubHomeAssistant,
    install_ha_stubs,
)

install_ha_stubs()

from custom_components.dynamic_lighting.interceptor import DynamicLightingHub  # noqa: E402
from custom_components.dynamic_lighting.manager import (  # noqa: E402
    DynamicLightingConfig,
    DynamicLightingManager,
)
from custom_components.dynamic_lighting.targets import (  # noqa: E402
    resolve_profile_targets,
)


class TestTargetsAndOverlap(unittest.IsolatedAsyncioTestCase):
    """Verify target resolution, smart hardware/software group handling, and overlap ownership."""

    def setUp(self) -> None:
        self.hass = StubHomeAssistant()
        self.hass.area_registry.add(
            StubAreaEntry(id="living_room", name="Living room", floor_id="ground")
        )
        self.hass.area_registry.add(
            StubAreaEntry(id="bedroom", name="Bedroom", floor_id="upper")
        )
        self.hass.area_registry.add(
            StubAreaEntry(id="bathroom", name="Bathroom", floor_id="ground")
        )
        self.hass.device_registry.add(
            StubDeviceEntry(id="dev_1", area_id="living_room", labels={"adaptive"})
        )
        self.hass.device_registry.add(
            StubDeviceEntry(
                id="dev_2", area_id="living_room", labels={"adaptive", "no_transition"}
            )
        )
        self.hass.device_registry.add(
            StubDeviceEntry(
                id="dev_3", area_id="bedroom", labels={"adaptive", "split"}
            )
        )

        # Standard lights + ZHA hardware multicast group covering hidden + visible spots
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.table_down", device_id="dev_1", platform="zha")
        )
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.table_lamp", device_id="dev_2", platform="matter")
        )
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.bedroom_ceiling", device_id="dev_3", platform="zha")
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.spot_1",
                area_id="living_room",
                labels={"adaptive"},
                hidden_by="user",
                platform="zha",
            )
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.spot_group",
                area_id="living_room",
                labels={"adaptive"},
                platform="zha",
            )
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.spot_member_visible",
                area_id="living_room",
                labels={"adaptive"},
                platform="zha",
            )
        )

        self.hass.states.async_set(
            "light.spot_group",
            "off",
            {"group_entities": ["light.spot_1", "light.spot_member_visible"]},
            fire_event=False,
        )

    def test_resolve_profile_targets_hidden_hardware_dedup_and_quirks(self) -> None:
        resolved = resolve_profile_targets(
            self.hass,
            target={"label_id": ["adaptive"]},
            exclude_target={},
            exclude_hidden=True,
            split_target={"label_id": ["split"]},
            no_transition_target={"label_id": ["no_transition"]},
            sleep_exclude_target={"area_id": ["bedroom"]},
        )

        # ZHA hardware group is preserved and deduplicates its members
        self.assertEqual(
            set(resolved.managed_lights),
            {
                "light.table_down",
                "light.table_lamp",
                "light.bedroom_ceiling",
                "light.spot_group",
            },
        )
        self.assertEqual(resolved.hardware_groups, frozenset({"light.spot_group"}))
        self.assertEqual(
            resolved.group_to_members["light.spot_group"],
            frozenset({"light.spot_1", "light.spot_member_visible"}),
        )
        self.assertEqual(
            resolved.member_to_group["light.spot_member_visible"],
            "light.spot_group",
        )
        self.assertEqual(resolved.split_lights, frozenset({"light.bedroom_ceiling"}))
        self.assertEqual(
            resolved.no_transition_lights, frozenset({"light.table_lamp"})
        )
        self.assertEqual(
            resolved.sleep_excluded_lights, frozenset({"light.bedroom_ceiling"})
        )

    def test_software_ha_light_group_expands_recursively_to_members(self) -> None:
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.sw_outer",
                area_id="living_room",
                labels={"sw_test"},
                platform="group",
            )
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.sw_inner",
                area_id="living_room",
                platform="group",
            )
        )
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.sw_bulb_a", platform="zha")
        )
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.sw_bulb_b", platform="matter")
        )
        self.hass.states.async_set(
            "light.sw_outer",
            "off",
            {"entity_id": ["light.sw_bulb_a", "light.sw_inner"]},
            fire_event=False,
        )
        self.hass.states.async_set(
            "light.sw_inner",
            "off",
            {"entity_id": ["light.sw_bulb_b"]},
            fire_event=False,
        )

        resolved = resolve_profile_targets(
            self.hass,
            target={"label_id": ["sw_test"]},
            exclude_target={},
            exclude_hidden=True,
            split_target={},
            no_transition_target={},
            sleep_exclude_target={},
        )
        self.assertEqual(
            set(resolved.managed_lights), {"light.sw_bulb_a", "light.sw_bulb_b"}
        )
        self.assertNotIn("light.sw_outer", resolved.managed_lights)
        self.assertEqual(resolved.hardware_groups, frozenset())

    def test_hardware_group_auto_promotion_and_blocking_conditions(self) -> None:
        # Only individual bulbs are labeled; ZHA group itself is NOT labeled
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.bath_spots", area_id="bathroom", platform="zha"
            )
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.bath_1",
                area_id="bathroom",
                labels={"bath_auto"},
                platform="zha",
            )
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.bath_2",
                area_id="bathroom",
                labels={"bath_auto"},
                platform="zha",
            )
        )
        self.hass.states.async_set(
            "light.bath_spots",
            "off",
            {"group_entities": ["light.bath_1", "light.bath_2"]},
            fire_event=False,
        )

        # Case 1: All members match with uniform quirks -> auto-promoted to hardware group
        promoted = resolve_profile_targets(
            self.hass,
            target={"label_id": ["bath_auto"]},
            exclude_target={},
            exclude_hidden=True,
            split_target={},
            no_transition_target={},
            sleep_exclude_target={},
        )
        self.assertEqual(promoted.managed_lights, ("light.bath_spots",))
        self.assertEqual(promoted.hardware_groups, frozenset({"light.bath_spots"}))

        # Case 2: One member excluded -> NO auto-promotion; only non-excluded member managed
        excluded = resolve_profile_targets(
            self.hass,
            target={"label_id": ["bath_auto"]},
            exclude_target={"entity_id": ["light.bath_2"]},
            exclude_hidden=True,
            split_target={},
            no_transition_target={},
            sleep_exclude_target={},
        )
        self.assertEqual(excluded.managed_lights, ("light.bath_1",))
        self.assertEqual(excluded.hardware_groups, frozenset())

        # Case 3: Mixed quirks (one bulb is split, other is not) -> NO auto-promotion
        mixed_quirks = resolve_profile_targets(
            self.hass,
            target={"label_id": ["bath_auto"]},
            exclude_target={},
            exclude_hidden=True,
            split_target={"entity_id": ["light.bath_1"]},
            no_transition_target={},
            sleep_exclude_target={},
        )
        self.assertEqual(
            set(mixed_quirks.managed_lights), {"light.bath_1", "light.bath_2"}
        )
        self.assertEqual(mixed_quirks.hardware_groups, frozenset())

    def test_zigbee2mqtt_opaque_group_recognized_as_hardware_group(self) -> None:
        self.hass.device_registry.add(
            StubDeviceEntry(id="z2m_grp_dev", model="Group", labels={"z2m_test"})
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.z2m_kitchen_group",
                device_id="z2m_grp_dev",
                platform="mqtt",
            )
        )
        self.hass.states.async_set(
            "light.z2m_kitchen_group", "off", {}, fire_event=False
        )

        resolved = resolve_profile_targets(
            self.hass,
            target={"label_id": ["z2m_test"]},
            exclude_target={},
            exclude_hidden=True,
            split_target={},
            no_transition_target={},
            sleep_exclude_target={},
        )
        self.assertEqual(resolved.managed_lights, ("light.z2m_kitchen_group",))
        self.assertEqual(
            resolved.hardware_groups, frozenset({"light.z2m_kitchen_group"})
        )

    async def test_multi_profile_overlap_specificity_ownership(self) -> None:
        hub = DynamicLightingHub(self.hass)

        # Broad label profile
        house_mgr = DynamicLightingManager(
            self.hass,
            "entry_house",
            DynamicLightingConfig(
                name="House",
                target={"label_id": ["adaptive"]},
                intercept_turn_on=False,
            ),
            hub,
        )
        # More specific area profile for bedroom
        bedroom_mgr = DynamicLightingManager(
            self.hass,
            "entry_bedroom",
            DynamicLightingConfig(
                name="Bedroom",
                target={"area_id": ["bedroom"]},
                intercept_turn_on=False,
            ),
            hub,
        )

        await house_mgr.async_start()
        await bedroom_mgr.async_start()

        # Area target (rank 3) beats label target (rank 1) on light.bedroom_ceiling
        self.assertEqual(
            hub.get_owner_entry_id("light.bedroom_ceiling"), "entry_bedroom"
        )
        self.assertEqual(hub.get_owner_entry_id("light.table_down"), "entry_house")
        self.assertIn("light.bedroom_ceiling", hub.overlaps)
        self.assertEqual(
            set(hub.overlaps["light.bedroom_ceiling"]),
            {"entry_house", "entry_bedroom"},
        )

        await bedroom_mgr.async_shutdown()
        await house_mgr.async_shutdown()

    def test_dynamic_areas_group_skipped_in_area_scan_and_expanded_when_explicit(
        self,
    ) -> None:
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.living_room_lights",
                area_id="living_room",
                labels={"adaptive"},
                platform="dynamic_areas",
            )
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.empty_area_lights",
                area_id="living_room",
                labels={"adaptive"},
                platform="dynamic_areas",
            )
        )
        self.hass.states.async_set(
            "light.living_room_lights",
            "off",
            {
                "entity_id": ["light.table_down", "light.table_lamp"],
                "is_dynamic_areas_group": True,
                "group_scope": "area",
                "group_role": "all",
            },
            fire_event=False,
        )
        self.hass.states.async_set(
            "light.empty_area_lights",
            "off",
            {
                "entity_id": [],
                "is_dynamic_areas_group": True,
                "group_scope": "area",
                "group_role": "all",
            },
            fire_event=False,
        )

        # Area scan skips Dynamic Areas synthetic groups completely
        by_area = resolve_profile_targets(
            self.hass,
            target={"area_id": ["living_room"]},
            exclude_target={},
            exclude_hidden=True,
            split_target={},
            no_transition_target={},
            sleep_exclude_target={},
        )
        self.assertNotIn("light.living_room_lights", by_area.managed_lights)
        self.assertNotIn("light.empty_area_lights", by_area.managed_lights)
        self.assertIn("light.table_down", by_area.managed_lights)
        self.assertIn("light.table_lamp", by_area.managed_lights)

        # Explicit targeting expands populated Dynamic Areas group and drops empty ones
        by_explicit = resolve_profile_targets(
            self.hass,
            target={"entity_id": ["light.living_room_lights", "light.empty_area_lights"]},
            exclude_target={},
            exclude_hidden=True,
            split_target={},
            no_transition_target={},
            sleep_exclude_target={},
        )
        self.assertEqual(
            set(by_explicit.managed_lights), {"light.table_down", "light.table_lamp"}
        )


if __name__ == "__main__":
    unittest.main()
