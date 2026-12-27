"""Circadian curve and color calculation engine for MJ Adaptive Lighting."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
import math

from .const import (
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

WINTER_RAMP_START_OFFSET_SECONDS = 25200.0  # 7 hours before hold_until
WINTER_RAMP_END_OFFSET_SECONDS = 18000.0  # 5 hours before hold_until
WINTER_RAMP_DURATION_SECONDS = 7200.0  # 2-hour smooth ramp
WINTER_DECAY_DURATION_SECONDS = 9000.0  # 2.5-hour smooth wind-down


@dataclass(frozen=True, slots=True)
class CircadianParameters:
    """Parameters governing circadian brightness and color calculation."""

    mode: str = MODE_TIME
    curve: str = CURVE_SINUSOIDAL
    min_kelvin: int = 2200
    max_kelvin: int = 4000
    min_brightness_pct: int = 10
    max_brightness_pct: int = 100
    time_morning_start: str = "06:00:00"
    time_peak_start: str = "07:30:00"
    time_peak_end: str = "20:00:00"
    time_evening_end: str = "22:30:00"
    min_elevation: float = -6.0
    max_elevation: float = 45.0
    winter_hold_enable: bool = True
    winter_hold_until: str = "17:30:00"
    sleep_color_mode: str = "color_temp"
    sleep_kelvin: int = 1800
    sleep_rgb_color: tuple[int, int, int] = (255, 0, 0)
    sleep_brightness_pct: int = 5


@dataclass(frozen=True, slots=True)
class CircadianSnapshot:
    """Calculated circadian lighting targets at a point in time."""

    color_temp_kelvin: int
    brightness_pct: int
    brightness_255: int
    progress_factor: float
    is_sleep_active: bool
    is_sleep_rgb_active: bool
    rgb_color: tuple[int, int, int]


def parse_time_string(raw_time: str, fallback: str = "00:00:00") -> time:
    """Parse an HH:MM or HH:MM:SS string safely into a datetime.time object."""
    text = str(raw_time or fallback).strip()
    parts = text.split(":")
    try:
        hour = int(parts[0])
        minute = int(parts[1]) if len(parts) > 1 else 0
        second = int(float(parts[2])) if len(parts) > 2 else 0
        return time(hour=hour % 24, minute=minute % 60, second=second % 60)
    except (ValueError, IndexError):
        fb_parts = fallback.split(":")
        return time(
            hour=int(fb_parts[0]),
            minute=int(fb_parts[1]),
            second=int(fb_parts[2]) if len(fb_parts) > 2 else 0,
        )


def _today_timestamp(now: datetime, raw_time: str, fallback: str) -> float:
    """Return POSIX timestamp for raw_time on the local calendar day of now."""
    parsed = parse_time_string(raw_time, fallback)
    combined = now.replace(
        hour=parsed.hour,
        minute=parsed.minute,
        second=parsed.second,
        microsecond=0,
    )
    return combined.timestamp()


def apply_curve(progress: float, curve: str) -> float:
    """Transform linear progress in [0.0, 1.0] using the selected mathematical curve."""
    p = max(0.0, min(1.0, progress))
    if curve == CURVE_LINEAR:
        return p
    if curve == CURVE_SIGMOID:
        return p * p * (3.0 - 2.0 * p)
    if curve == CURVE_LOGARITHMIC:
        return math.log(1.0 + 9.0 * p) / math.log(10.0)
    if curve == CURVE_QUINTIC:
        return 6.0 * (p**5) - 15.0 * (p**4) + 10.0 * (p**3)
    # Default: sinusoidal cosine smooth curve
    return (1.0 - math.cos(p * math.pi)) / 2.0


def _calculate_time_progress(now: datetime, params: CircadianParameters) -> float:
    """Compute linear progress in [0.0, 1.0] for time-schedule mode."""
    current_ts = now.timestamp()
    ts_morning = _today_timestamp(now, params.time_morning_start, "06:00:00")
    ts_peak_start = _today_timestamp(now, params.time_peak_start, "07:30:00")
    ts_peak_end = _today_timestamp(now, params.time_peak_end, "20:00:00")
    ts_evening_raw = _today_timestamp(now, params.time_evening_end, "22:30:00")
    is_overnight_evening = ts_evening_raw < ts_peak_end

    if is_overnight_evening and current_ts < ts_evening_raw:
        decay_start = ts_peak_end - timedelta(days=1).total_seconds()
        decay_span = max(ts_evening_raw - decay_start, 1.0)
        return 1.0 - ((current_ts - decay_start) / decay_span)

    if current_ts < ts_morning:
        return 0.0

    if current_ts < ts_peak_start:
        rise_span = max(ts_peak_start - ts_morning, 1.0)
        return (current_ts - ts_morning) / rise_span

    if current_ts <= ts_peak_end:
        return 1.0

    ts_evening = (
        ts_evening_raw + timedelta(days=1).total_seconds()
        if is_overnight_evening
        else ts_evening_raw
    )
    if current_ts <= ts_evening:
        decay_span = max(ts_evening - ts_peak_end, 1.0)
        return 1.0 - ((current_ts - ts_peak_end) / decay_span)

    return 0.0


def _calculate_sun_progress(
    now: datetime,
    sun_elevation: float,
    winter_hold_active: bool,
    params: CircadianParameters,
) -> float:
    """Compute linear progress in [0.0, 1.0] for sun and hybrid_winter modes."""
    min_elev = float(params.min_elevation)
    max_elev = float(params.max_elevation)
    clamped = max(min_elev, min(max_elev, float(sun_elevation)))
    span = max(max_elev - min_elev, 0.01)
    sun_progress = (clamped - min_elev) / span

    if params.mode == MODE_HYBRID_WINTER or (
        params.mode == MODE_SUN and winter_hold_active
    ):
        current_ts = now.timestamp()
        ts_hold_until = _today_timestamp(now, params.winter_hold_until, "17:30:00")
        ts_ramp_start = ts_hold_until - WINTER_RAMP_START_OFFSET_SECONDS
        ts_ramp_end = ts_hold_until - WINTER_RAMP_END_OFFSET_SECONDS
        ts_decay_end = ts_hold_until + WINTER_DECAY_DURATION_SECONDS

        if current_ts < ts_ramp_start:
            return sun_progress
        if current_ts < ts_ramp_end:
            ramp_progress = (current_ts - ts_ramp_start) / WINTER_RAMP_DURATION_SECONDS
            return max(sun_progress, ramp_progress)
        if current_ts <= ts_hold_until:
            return 1.0
        if current_ts < ts_decay_end:
            decay_factor = 1.0 - (
                (current_ts - ts_hold_until) / WINTER_DECAY_DURATION_SECONDS
            )
            blended = sun_progress + decay_factor * (1.0 - sun_progress)
            return max(sun_progress, blended)
        return sun_progress

    return sun_progress


def calculate_circadian_snapshot(
    *,
    now: datetime,
    params: CircadianParameters,
    sun_elevation: float = 0.0,
    sleep_active: bool = False,
    winter_hold_active: bool = False,
) -> CircadianSnapshot:
    """Compute the circadian Kelvin, brightness, RGB, and progress snapshot."""
    if sleep_active:
        brightness_pct = max(1, min(100, int(params.sleep_brightness_pct)))
        brightness_255 = max(1, min(255, round((brightness_pct / 100.0) * 255.0)))
        return CircadianSnapshot(
            color_temp_kelvin=int(params.sleep_kelvin),
            brightness_pct=brightness_pct,
            brightness_255=brightness_255,
            progress_factor=0.0,
            is_sleep_active=True,
            is_sleep_rgb_active=params.sleep_color_mode == SLEEP_RGB_COLOR,
            rgb_color=params.sleep_rgb_color,
        )

    if params.mode == MODE_TIME:
        raw_progress = _calculate_time_progress(now, params)
    else:
        raw_progress = _calculate_sun_progress(
            now, sun_elevation, winter_hold_active, params
        )

    clamped_progress = max(0.0, min(1.0, raw_progress))
    factor = apply_curve(clamped_progress, params.curve)

    kelvin = round(
        params.min_kelvin + factor * (params.max_kelvin - params.min_kelvin)
    )
    brightness_pct = round(
        params.min_brightness_pct
        + factor * (params.max_brightness_pct - params.min_brightness_pct)
    )
    brightness_pct = max(1, min(100, brightness_pct))
    brightness_255 = max(1, min(255, round((brightness_pct / 100.0) * 255.0)))

    return CircadianSnapshot(
        color_temp_kelvin=int(kelvin),
        brightness_pct=int(brightness_pct),
        brightness_255=int(brightness_255),
        progress_factor=factor,
        is_sleep_active=False,
        is_sleep_rgb_active=False,
        rgb_color=params.sleep_rgb_color,
    )


def clamp_kelvin(
    target_kelvin: int,
    hardware_min_kelvin: int | float | None,
    hardware_max_kelvin: int | float | None,
) -> int:
    """Clamp target Kelvin to a fixture's supported hardware limits."""
    clamped = int(target_kelvin)
    if hardware_min_kelvin is not None:
        clamped = max(clamped, int(hardware_min_kelvin))
    if hardware_max_kelvin is not None:
        clamped = min(clamped, int(hardware_max_kelvin))
    return clamped


def rgb_to_hs(rgb: Sequence[int]) -> tuple[float, float]:
    """Convert an (R, G, B) tuple in 0..255 to (hue 0..360, saturation 0..100)."""
    if len(rgb) < 3:
        return (0.0, 0.0)
    red = float(rgb[0]) / 255.0
    green = float(rgb[1]) / 255.0
    blue = float(rgb[2]) / 255.0
    c_max = max(red, green, blue)
    c_min = min(red, green, blue)
    delta = c_max - c_min
    saturation = (delta / c_max) * 100.0 if c_max > 0.0 else 0.0
    if delta == 0.0:
        hue = 0.0
    elif c_max == red:
        hue = (60.0 * (((green - blue) / delta) % 6.0)) % 360.0
    elif c_max == green:
        hue = (60.0 * (((blue - red) / delta) + 2.0)) % 360.0
    else:
        hue = (60.0 * (((red - green) / delta) + 4.0)) % 360.0
    return (hue, saturation)


def is_rgb_color_matching(
    *,
    current_hs: Sequence[float] | None,
    current_rgb: Sequence[int] | None,
    target_rgb: tuple[int, int, int],
) -> bool:
    """Check whether a light's reported HS or RGB color matches target_rgb within gamut tolerance."""
    target_hue, target_sat = rgb_to_hs(target_rgb)
    if target_sat > 10.0 and current_hs is not None and len(current_hs) >= 2:
        raw_hue_diff = abs(float(current_hs[0]) - target_hue)
        angular_hue_diff = min(raw_hue_diff, abs(360.0 - raw_hue_diff))
        sat_diff = abs(float(current_hs[1]) - target_sat)
        return angular_hue_diff <= 15.0 and sat_diff <= 20.0

    if current_rgb is not None and len(current_rgb) >= 3:
        return (
            abs(int(current_rgb[0]) - int(target_rgb[0])) <= 25
            and abs(int(current_rgb[1]) - int(target_rgb[1])) <= 25
            and abs(int(current_rgb[2]) - int(target_rgb[2])) <= 25
        )
    return False
