"""Unit tests for target resolution, group deduplication, and multi-profile overlap."""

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

from custom_components.mj_adaptive_lighting.interceptor import AdaptiveLightingHub  # noqa: E402
from custom_components.mj_adaptive_lighting.manager import (  # noqa: E402
    AdaptiveLightingConfig,
    AdaptiveLightingManager,
)
from custom_components.mj_adaptive_lighting.targets import (  # noqa: E402
    resolve_profile_targets,
)


class TestTargetsAndOverlap(unittest.IsolatedAsyncioTestCase):
    """Verify target resolution, hidden filtering, group dedup, and overlap ownership."""

    def setUp(self) -> None:
        self.hass = StubHomeAssistant()
        self.hass.area_registry.add(
            StubAreaEntry(id="living_room", name="Living room", floor_id="ground")
        )
        self.hass.area_registry.add(
            StubAreaEntry(id="bedroom", name="Bedroom", floor_id="upper")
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

        # Light entities + light group covering hidden spots
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.table_down", device_id="dev_1")
        )
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.table_lamp", device_id="dev_2")
        )
        self.hass.entity_registry.add(
            StubEntityEntry(entity_id="light.bedroom_ceiling", device_id="dev_3")
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.spot_1",
                area_id="living_room",
                labels={"adaptive"},
                hidden_by="user",
            )
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.spot_group",
                area_id="living_room",
                labels={"adaptive"},
            )
        )
        self.hass.entity_registry.add(
            StubEntityEntry(
                entity_id="light.spot_member_visible",
                area_id="living_room",
                labels={"adaptive"},
            )
        )

        self.hass.states.async_set(
            "light.spot_group",
            "off",
            {"entity_id": ["light.spot_1", "light.spot_member_visible"]},
            fire_event=False,
        )

    def test_resolve_profile_targets_hidden_dedup_and_quirks(self) -> None:
        resolved = resolve_profile_targets(
            self.hass,
            target={"label_id": ["adaptive"]},
            exclude_target={},
            exclude_hidden=True,
            split_target={"label_id": ["split"]},
            no_transition_target={"label_id": ["no_transition"]},
            sleep_exclude_target={"area_id": ["bedroom"]},
        )

        # spot_1 excluded by hidden_by; spot_member_visible deduplicated by spot_group
        self.assertEqual(
            set(resolved.managed_lights),
            {
                "light.table_down",
                "light.table_lamp",
                "light.bedroom_ceiling",
                "light.spot_group",
            },
        )
        self.assertEqual(resolved.split_lights, frozenset({"light.bedroom_ceiling"}))
        self.assertEqual(
            resolved.no_transition_lights, frozenset({"light.table_lamp"})
        )
        self.assertEqual(
            resolved.sleep_excluded_lights, frozenset({"light.bedroom_ceiling"})
        )

    async def test_multi_profile_overlap_specificity_ownership(self) -> None:
        hub = AdaptiveLightingHub(self.hass)

        # Broad label profile
        house_mgr = AdaptiveLightingManager(
            self.hass,
            "entry_house",
            AdaptiveLightingConfig(
                name="House",
                target={"label_id": ["adaptive"]},
                intercept_turn_on=False,
            ),
            hub,
        )
        # More specific area profile for bedroom
        bedroom_mgr = AdaptiveLightingManager(
            self.hass,
            "entry_bedroom",
            AdaptiveLightingConfig(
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


if __name__ == "__main__":
    unittest.main()
