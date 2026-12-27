"""Unit tests for the circadian calculation engine."""

from __future__ import annotations

from datetime import datetime, timezone
import unittest

from tests.ha_stubs import install_ha_stubs

install_ha_stubs()

from custom_components.mj_adaptive_lighting.circadian import (  # noqa: E402
    CircadianParameters,
    apply_curve,
    calculate_circadian_snapshot,
    clamp_kelvin,
    is_rgb_color_matching,
)
from custom_components.mj_adaptive_lighting.const import (  # noqa: E402
    CURVE_LINEAR,
    CURVE_LOGARITHMIC,
    CURVE_QUINTIC,
    CURVE_SIGMOID,
    CURVE_SINUSOIDAL,
    MODE_HYBRID_WINTER,
    MODE_SUN,
    MODE_TIME,
    SLEEP_RGB_COLOR,
)


class TestCircadianEngine(unittest.TestCase):
    """Verify circadian curves, schedules, solar modes, sleep mode, and clamping."""

    def test_time_schedule_boundaries_and_midpoint(self) -> None:
        params = CircadianParameters(
            mode=MODE_TIME,
            curve=CURVE_LINEAR,
            min_kelvin=2200,
            max_kelvin=4000,
            min_brightness_pct=10,
            max_brightness_pct=100,
            time_morning_start="06:00:00",
            time_peak_start="08:00:00",
            time_peak_end="20:00:00",
            time_evening_end="22:00:00",
        )
        # Before morning start -> minimum
        snap_night = calculate_circadian_snapshot(
            now=datetime(2026, 6, 15, 5, 0, tzinfo=timezone.utc), params=params
        )
        self.assertEqual(snap_night.color_temp_kelvin, 2200)
        self.assertEqual(snap_night.brightness_pct, 10)
        self.assertEqual(snap_night.progress_factor, 0.0)

        # Midpoint of morning ramp (07:00) -> 50%
        snap_mid = calculate_circadian_snapshot(
            now=datetime(2026, 6, 15, 7, 0, tzinfo=timezone.utc), params=params
        )
        self.assertEqual(snap_mid.color_temp_kelvin, 3100)
        self.assertEqual(snap_mid.brightness_pct, 55)
        self.assertAlmostEqual(snap_mid.progress_factor, 0.5, places=4)

        # Midday peak -> maximum
        snap_peak = calculate_circadian_snapshot(
            now=datetime(2026, 6, 15, 13, 0, tzinfo=timezone.utc), params=params
        )
        self.assertEqual(snap_peak.color_temp_kelvin, 4000)
        self.assertEqual(snap_peak.brightness_pct, 100)

        # Evening midpoint (21:00) -> 50%
        snap_eve = calculate_circadian_snapshot(
            now=datetime(2026, 6, 15, 21, 0, tzinfo=timezone.utc), params=params
        )
        self.assertEqual(snap_eve.color_temp_kelvin, 3100)
        self.assertEqual(snap_eve.brightness_pct, 55)

    def test_time_schedule_overnight_evening_winddown(self) -> None:
        params = CircadianParameters(
            mode=MODE_TIME,
            curve=CURVE_LINEAR,
            min_kelvin=2000,
            max_kelvin=4000,
            min_brightness_pct=10,
            max_brightness_pct=100,
            time_morning_start="06:00:00",
            time_peak_start="08:00:00",
            time_peak_end="22:00:00",
            time_evening_end="02:00:00",
        )
        # 00:00 is halfway between 22:00 and 02:00
        snap_midnight = calculate_circadian_snapshot(
            now=datetime(2026, 6, 15, 0, 0, tzinfo=timezone.utc), params=params
        )
        self.assertAlmostEqual(snap_midnight.progress_factor, 0.5, places=4)
        self.assertEqual(snap_midnight.color_temp_kelvin, 3000)

    def test_all_five_curves_endpoints_and_monotonicity(self) -> None:
        for curve in (
            CURVE_SINUSOIDAL,
            CURVE_SIGMOID,
            CURVE_LINEAR,
            CURVE_LOGARITHMIC,
            CURVE_QUINTIC,
        ):
            self.assertAlmostEqual(apply_curve(0.0, curve), 0.0, places=6)
            self.assertAlmostEqual(apply_curve(1.0, curve), 1.0, places=6)
            samples = [apply_curve(i / 10.0, curve) for i in range(11)]
            for idx in range(10):
                self.assertLessEqual(samples[idx], samples[idx + 1] + 1e-9)

        # Logarithmic rises faster than linear at p=0.25
        self.assertGreater(
            apply_curve(0.25, CURVE_LOGARITHMIC), apply_curve(0.25, CURVE_LINEAR)
        )

    def test_sun_and_hybrid_winter_hold(self) -> None:
        params = CircadianParameters(
            mode=MODE_HYBRID_WINTER,
            curve=CURVE_LINEAR,
            min_kelvin=2200,
            max_kelvin=4200,
            min_brightness_pct=10,
            max_brightness_pct=100,
            min_elevation=-6.0,
            max_elevation=44.0,
            winter_hold_enable=True,
            winter_hold_until="17:30:00",
        )
        # Sun is already set (-8 deg) at 16:30 in winter, but winter hold keeps peak 1.0
        snap_hold = calculate_circadian_snapshot(
            now=datetime(2026, 12, 21, 16, 30, tzinfo=timezone.utc),
            params=params,
            sun_elevation=-8.0,
            winter_hold_active=True,
        )
        self.assertEqual(snap_hold.color_temp_kelvin, 4200)
        self.assertEqual(snap_hold.brightness_pct, 100)

        # Pure sun mode without winter hold drops to min at -8 deg
        sun_params = CircadianParameters(
            mode=MODE_SUN,
            curve=CURVE_LINEAR,
            min_kelvin=2200,
            max_kelvin=4200,
            min_brightness_pct=10,
            max_brightness_pct=100,
            min_elevation=-6.0,
            max_elevation=44.0,
            winter_hold_enable=False,
        )
        snap_sun = calculate_circadian_snapshot(
            now=datetime(2026, 12, 21, 16, 30, tzinfo=timezone.utc),
            params=sun_params,
            sun_elevation=-8.0,
            winter_hold_active=False,
        )
        self.assertEqual(snap_sun.color_temp_kelvin, 2200)
        self.assertEqual(snap_sun.brightness_pct, 10)

    def test_sleep_mode_rgb_and_kelvin_clamping(self) -> None:
        params = CircadianParameters(
            sleep_color_mode=SLEEP_RGB_COLOR,
            sleep_kelvin=1800,
            sleep_rgb_color=(255, 0, 0),
            sleep_brightness_pct=5,
        )
        snap = calculate_circadian_snapshot(
            now=datetime(2026, 12, 27, 23, 30, tzinfo=timezone.utc),
            params=params,
            sleep_active=True,
        )
        self.assertTrue(snap.is_sleep_active)
        self.assertTrue(snap.is_sleep_rgb_active)
        self.assertEqual(snap.rgb_color, (255, 0, 0))
        self.assertEqual(snap.color_temp_kelvin, 1800)
        self.assertEqual(snap.brightness_pct, 5)

        self.assertEqual(clamp_kelvin(1800, 2200, 6500), 2200)
        self.assertEqual(clamp_kelvin(7000, 2200, 6500), 6500)
        self.assertEqual(clamp_kelvin(3000, 2200, 6500), 3000)

        self.assertTrue(
            is_rgb_color_matching(
                current_hs=(358.0, 95.0), current_rgb=None, target_rgb=(255, 0, 0)
            )
        )
        self.assertFalse(
            is_rgb_color_matching(
                current_hs=(210.0, 95.0), current_rgb=None, target_rgb=(255, 0, 0)
            )
        )


if __name__ == "__main__":
    unittest.main()
