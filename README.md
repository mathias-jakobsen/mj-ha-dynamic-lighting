# MJ Adaptive Lighting

Circadian adaptive lighting custom integration for Home Assistant featuring zero-flash turn-on interception, dynamic label and target resolution, RGB sleep mode, hardware quirk support, and per-light manual override tracking.

## Features

- **Zero-flash turn-on and toggle interception**: Wraps `light.turn_on` and `light.toggle` so managed lights receive the exact circadian brightness, color temperature, or sleep RGB color in a single command before powering on. Automatically falls back to reactive `state_changed` (`off` -> `on`) adaptation for external or physical turn-on events.
- **Multi-profile architecture**: Add one Config Entry per lighting zone or profile (for example, main house and bedrooms). Overlapping targets are detected automatically, resolved deterministically by target specificity, and reported in logs and diagnostics.
- **Circadian schedule engine**:
  - Three calculation modes: `time` (custom morning, peak, and evening hours including overnight wind-down), `sun` (direct solar elevation), and `hybrid_winter` (solar elevation with smooth winter afternoon daylight hold and optional season entity).
  - Five mathematical curve shapes: `sinusoidal`, `sigmoid`, `linear`, `logarithmic`, and `quintic`.
- **Sleep mode with RGB and Kelvin fallback**: Supports warm Kelvin or RGB sleep color with configurable non-RGB fixture policies (`fallback_kelvin`, `brightness_only`, `skip`) and sleep-excluded targets. Optional bound sleep entity uses last-writer-wins synchronization with the `Sleep mode` switch.
- **Dynamic target and hardware quirk resolution**: Uses Home Assistant `TargetSelector` (floors, areas, devices, entities, and labels) with automatic registry caching, hidden entity filtering, and light group deduplication. Includes dedicated target selectors for `split` command fixtures (such as IKEA bulbs), `no_transition` fixtures (such as Matter bulbs with transition bugs), and per-fixture hardware Kelvin clamping.
- **In-memory manual override protection**: Tracks per-light brightness and color overrides with transition-window protection (preventing false overrides mid-transition), individual off-clear timers, bare turn-on reset, and programmatic lock/unlock actions.
- **Independent pause and non-blocking presence gating**: Bind a global pause entity (such as Cleaning or Vacation mode) independently of the master `Enabled` switch, and optionally bind a presence entity that pauses periodic background ticks only without ever blocking active turn-on events.

## Supported devices

Works with any Home Assistant `light` entity across ZHA, Zigbee2MQTT, Matter, Hue, Govee, ESPHome, LIFX, WLED, and Home Assistant light groups. Capabilities (`brightness`, `color_temp`, `hs`/`rgb`/`xy`, `min_color_temp_kelvin`, `max_color_temp_kelvin`) are inspected dynamically per fixture.

## Installation

### HACS (recommended)

1. Open HACS in Home Assistant.
2. Add `https://github.com/mathias-jakobsen/mj-ha-adaptive-lighting` as a custom repository of type **Integration**.
3. Install **MJ Adaptive Lighting** and restart Home Assistant.

### Manual installation

1. Copy `custom_components/mj_adaptive_lighting/` into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.

## Configuration

1. Go to **Settings -> Devices & services -> Add integration** and search for **MJ Adaptive Lighting**.
2. **Step 1 (Profile and targets)**: Enter a unique profile name and select target lights, areas, floors, or labels along with optional exclusions and hidden entity filtering.
3. **Step 2 (Schedule and curve)**: Choose the calculation mode, curve shape, minimum/maximum Kelvin, minimum/maximum brightness, and time schedule.
4. Use **Configure** on the integration entry to open the menu-driven options flow:
   - **Targets and hardware quirks**: Manage targets, zero-flash interception, split command lights and delay, and no-transition lights.
   - **Circadian schedule and curve**: Adjust curve parameters, solar elevation thresholds, winter hold, optional winter season entity, and periodic update interval (default 60 s).
   - **Sleep mode**: Bind an optional sleep trigger entity and states, select Kelvin or RGB color mode, sleep brightness, sleep transition, non-RGB policy, and sleep-excluded targets.
   - **Transitions and manual overrides**: Configure turn-on attribute policy (`keep_explicit`, `strict_preserve`, `overwrite_all`, `ignore_turn_on`), transition durations, drift tolerances, override policy (`stop_all`, `adapt_remaining`), off-clear delay, and RGB preservation on reload.
   - **Pause and presence gating**: Bind an optional pause entity and states plus an optional presence entity (applies to periodic background ticks only).
5. Use **Reconfigure** to rename a profile or update its core target selection without recreating entities.

## Entities created per profile

| Platform | Entity | Category | Purpose |
| :--- | :--- | :--- | :--- |
| `switch` | Enabled | Operational | Master on/off toggle for the profile (independent of bound pause state). |
| `switch` | Adapt brightness | Operational | Toggle adaptive brightness adjustments. |
| `switch` | Adapt color | Operational | Toggle adaptive color temperature and sleep RGB adjustments. |
| `switch` | Sleep mode | Operational | Toggle sleep lighting mode (last-writer-wins with bound sleep entity). |
| `sensor` | Color temperature | Operational | Current target color temperature in Kelvin (`K`), with sleep RGB attributes. |
| `sensor` | Brightness | Operational | Current target brightness percentage (`%`) and 8-bit `brightness_255`. |
| `sensor` | Circadian progress | Diagnostic | Current circadian curve progress (`0–100 %`). |
| `sensor` | Manual overrides | Diagnostic | Count of manually overridden lights with per-light override and target maps. |
| `binary_sensor` | Paused | Diagnostic | Reflects whether the bound pause entity is currently in a pause state. |
| `button` | Apply now | Operational | Immediately adapt all currently active managed lights. |
| `button` | Reset manual overrides | Configuration | Clear all manual overrides in this profile and re-adapt active lights. |

## Actions

### `mj_adaptive_lighting.apply`
Immediately adapt active managed lights for one or all profiles.

```yaml
action: mj_adaptive_lighting.apply
data:
  reset_overrides: true
  transition: 2
```

### `mj_adaptive_lighting.reset_manual_control`
Clear manual overrides for specific lights or an entire profile and optionally re-adapt immediately.

```yaml
action: mj_adaptive_lighting.reset_manual_control
data:
  entity_id:
    - light.living_room_lamp
  apply_after_reset: true
```

### `mj_adaptive_lighting.set_manual_control`
Programmatically lock or unlock brightness and/or color adaptation for specific lights.

```yaml
action: mj_adaptive_lighting.set_manual_control
data:
  entity_id:
    - light.living_room_lamp
  brightness: true
  color: true
```

## Data updates

MJ Adaptive Lighting operates entirely locally (`local_push`) with zero cloud calls:
- Target lights adapt synchronously on intercepted `light.turn_on` / `light.toggle` calls or immediately on external `off` -> `on` state changes.
- Periodic curve updates run on the configured interval (default 60 seconds) and only send commands when a light deviates by more than 1 % brightness or 25 K.
- Target lists are cached in memory and refreshed automatically on Home Assistant entity, device, and area registry updates.

## Known limitations

- Zero-flash service interception wraps Home Assistant's `light.turn_on` and `light.toggle` service registry entries. If an upstream Home Assistant Core release changes the internal service registry structure, the integration logs a warning once and degrades gracefully to reactive `state_changed` adaptation.
- Lights switched on via direct hardware bindings (such as Zigbee Touchlink or physical wall dimmers bypassing Home Assistant) cannot be intercepted prior to illumination; they are adapted immediately when Home Assistant receives the `off` -> `on` state change.

## Troubleshooting

- **Download diagnostics**: Open the integration entry and select **Download diagnostics** to inspect resolved target lights, overlap warnings, active overrides, interceptor status, and the current circadian snapshot.
- **Light does not adapt when turned on**: Verify `Enabled` is `on`, `Paused` is `off`, the light appears under `managed_lights` in the `Manual overrides` sensor attributes, and the light is not owned by a more specific overlapping profile.
- **Split or Matter bulb glitches**: Add the fixture (or its label) to **Split command lights** or **No-transition lights** under **Configure -> Targets and hardware quirks**.

## Removal

1. Go to **Settings -> Devices & services -> MJ Adaptive Lighting** and delete each configured profile entry (this automatically restores original Home Assistant light services).
2. Remove the integration via HACS or delete `config/custom_components/mj_adaptive_lighting/`, then restart Home Assistant.
