<img src="custom_components/dynamic_lighting/brand/icon.png" alt="Dynamic Lighting icon" width="64" height="64">

# Dynamic Lighting

[![Latest release](https://img.shields.io/github/v/release/mathias-jakobsen/mj-ha-dynamic-lighting)](https://github.com/mathias-jakobsen/mj-ha-dynamic-lighting/releases)
[![Validate](https://github.com/mathias-jakobsen/mj-ha-dynamic-lighting/actions/workflows/validate.yaml/badge.svg)](https://github.com/mathias-jakobsen/mj-ha-dynamic-lighting/actions/workflows/validate.yaml)
[![License](https://img.shields.io/github/license/mathias-jakobsen/mj-ha-dynamic-lighting)](LICENSE)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mathias-jakobsen&repository=mj-ha-dynamic-lighting&category=integration)

Automatically adjust your lights' brightness and color temperature throughout the day to match natural daylight — warm and calm in the evening, bright and crisp during the day, and gentle during sleep mode. Lights turn on at the exact right color and brightness right away with zero flash, while still respecting manual adjustments you make yourself.

## Features

- **Zero-flash turn-on**: Intercepts `light.turn_on` and `light.toggle` so lights turn on directly at the right brightness, Kelvin, or sleep RGB color in one step, with automatic reactive fallback for physical wall switches.
- **Respects manual control**: Tracks manual brightness or color adjustments per light so your choices are never overwritten, while ignoring normal in-progress transitions.
- **Smart light group handling**: Expands software Light Groups cleanly for per-bulb overrides while preserving native Zigbee/Hue/deCONZ/Zigbee2MQTT hardware multicast groups — automatically falling back to non-overridden siblings if a single bulb is adjusted manually.
- **Smooth, traffic-friendly updates**: Batches lights with identical target payloads into a single command and clamps periodic transitions to at most 80 % of the update interval to avoid Zigbee congestion.
- **Live dashboard controls**: Tune Kelvin limits, brightness limits, sleep settings, transition durations, curve shape, and schedule times live via configuration entities without reloading.
- **Flexible schedules and sleep mode**: Choose between `time`, `sun`, or `hybrid_winter` schedules with five curve shapes (`sinusoidal`, `sigmoid`, `linear`, `logarithmic`, `quintic`), plus warm Kelvin or RGB sleep mode.
- **Multi-profile and pause/presence support**: Run separate profiles for different zones (such as main house and bedrooms) with automatic overlap resolution, plus optional pause (e.g. cleaning mode) and presence gating.
- **Hardware quirk support**: Dedicated selectors for split-command bulbs (such as IKEA fixtures) and no-transition bulbs (such as Matter or Govee fixtures with transition bugs).
- **Optional Dynamic Scenes subentries**: Animate any Home Assistant `scene` automatically when activated across 5 mathematical modes (`organic_drift`, `palette_rotation`, `palette_shuffle`, `phase_wave`, `ember_flicker`) with software transition sub-stepping, per-light drift release, and conflict-free circadian lighting handoff.

## Supported devices

Works with any Home Assistant `light` entity across ZHA, Zigbee2MQTT, Matter, Hue, deCONZ, Govee, ESPHome, LIFX, WLED, and Home Assistant light groups. Capabilities (`brightness`, `color_temp`, `hs`/`rgb`/`xy`, `min_color_temp_kelvin`, `max_color_temp_kelvin`) are detected automatically per fixture.

## Installation

### Install with HACS (recommended)

1. Click the **Open in HACS** button above (or open **HACS -> Custom repositories** and add `https://github.com/mathias-jakobsen/mj-ha-dynamic-lighting` with category **Integration**).
2. Search for **Dynamic Lighting** in HACS and click **Download**.
3. Restart Home Assistant.
4. Go to **Settings -> Devices & services -> Add integration** and search for **Dynamic Lighting**.

<details>
<summary>Manual installation</summary>

1. Copy `custom_components/dynamic_lighting/` into your Home Assistant `/config/custom_components/` directory.
2. Restart Home Assistant.
3. Go to **Settings -> Devices & services -> Add integration** and search for **Dynamic Lighting**.

</details>

## Configuration

### Initial setup

1. Open **Settings -> Devices & services -> Add integration -> Dynamic Lighting**.
2. **Profile and targets**: Give the profile a name (for example `Main house`) and select target lights, areas, floors, or labels along with any exclusions.
3. **Schedule and curve**: Choose the calculation mode (`time`, `hybrid_winter`, or `sun`), curve shape, minimum/maximum Kelvin, minimum/maximum brightness, and schedule times.
4. Adjust everyday values (Kelvin, brightness, sleep targets, transitions, schedule times) live from the profile's **Configuration** entities on the device page or in dashboards.

<details>
<summary>Advanced options (Configure and Reconfigure)</summary>

Open **Settings -> Devices & services -> Dynamic Lighting -> Configure** to fine-tune structural and advanced settings:

- **Targets and hardware quirks**: Manage targets, zero-flash interception, split-command lights and delay, and no-transition lights.
- **Solar elevation, winter hold, and interval**: Adjust solar elevation thresholds, winter afternoon daylight hold, optional winter season entity, and periodic update interval (default `60 s`).
- **Sleep mode**: Bind an optional sleep trigger entity and states, choose Kelvin or RGB sleep color, sleep turn-on transition, non-RGB fixture policy (`fallback_kelvin`, `brightness_only`, `skip`), and sleep-excluded targets.
- **Transitions and manual overrides**: Configure turn-on attribute policy (`keep_explicit`, `strict_preserve`, `overwrite_all`, `ignore_turn_on`), turn-on transition toggle, drift tolerances, override policy (`stop_all`, `adapt_remaining`), off-clear delay, and RGB preservation on reload.
- **Pause and presence gating**: Bind an optional pause entity and states plus an optional presence entity (pauses periodic background ticks only without blocking active turn-on events).

Use **Reconfigure** on the integration entry to rename a profile or change its core target selection without recreating entities.

</details>

### Adding dynamic scenes (optional)

1. Open **Settings -> Devices & services -> Dynamic Lighting** and click **Add dynamic scene** on any profile entry.
2. Name the dynamic scene (for example `Living room gaming`) and select the target scenes, areas, floors, or labels to animate when turned on.
3. Choose the animation mode (`organic_drift`, `palette_rotation`, `palette_shuffle`, `phase_wave`, or `ember_flicker`), direction, timing, and variation limits. Hardware quirks (`split_target`, `split_delay_ms`, `no_transition_target`) are inherited automatically from the parent profile.
4. Fine-tune animation mode, direction, step interval, transition duration, and brightness/hue/saturation/Kelvin variation live via the subentry's configuration entities.

## Entities

Each profile creates everyday operational controls and diagnostic sensors, plus live configuration entities:

### Operational and diagnostic entities

| Platform | Entity | Category | Purpose |
| :--- | :--- | :--- | :--- |
| `switch` | Profile name (main entity) | Operational | Master on/off toggle for the profile (independent of bound pause state). |
| `switch` | Adapt brightness | Operational | Toggle adaptive brightness adjustments. |
| `switch` | Adapt color | Operational | Toggle adaptive color temperature and sleep RGB adjustments. |
| `switch` | Sleep mode | Operational | Toggle sleep lighting mode (last-writer-wins with bound sleep entity). |
| `sensor` | Color temperature | Operational | Target color temperature rounded to nearest 5 K (`exact_kelvin` and sleep RGB in attributes). |
| `sensor` | Brightness | Operational | Current target brightness percentage (`%`) and 8-bit `brightness_255`. |
| `button` | Apply now | Operational | Immediately adapt all currently active managed lights. |
| `sensor` | Circadian progress | Diagnostic | Current circadian curve progress (`0–100 %`). |
| `sensor` | Manual overrides | Diagnostic | Count of manually overridden lights with per-light overrides, targets, and hardware group maps. |
| `binary_sensor` | Paused | Diagnostic | Reflects whether the bound pause entity is currently active. |

<details>
<summary>Live configuration entities (16 entities)</summary>

| Platform | Entity | Purpose |
| :--- | :--- | :--- |
| `button` | Reset manual overrides | Clear all manual overrides in this profile and re-adapt active lights. |
| `number` | Minimum color temperature | Live minimum circadian Kelvin limit (`1500–4000 K`). |
| `number` | Maximum color temperature | Live maximum circadian Kelvin limit (`3000–6500 K`). |
| `number` | Minimum brightness | Live minimum circadian brightness limit (`1–100 %`). |
| `number` | Maximum brightness | Live maximum circadian brightness limit (`1–100 %`). |
| `number` | Sleep color temperature | Live sleep color temperature in Kelvin (`1500–2700 K`). |
| `number` | Sleep brightness | Live sleep brightness percentage (`1–30 %`). |
| `number` | Turn-on transition | Live turn-on transition duration in seconds (`0–10 s`). |
| `number` | Adaptation transition | Live periodic adaptation transition duration in seconds (`0–300 s`, clamped to 80 % of interval). |
| `select` | Calculation mode | Live calculation mode (`time`, `hybrid_winter`, `sun`). |
| `select` | Curve shape | Live mathematical curve shape (`sinusoidal`, `sigmoid`, `linear`, `logarithmic`, `quintic`). |
| `time` | Morning start time | Live morning rise start time (`HH:MM:SS`). |
| `time` | Morning peak time | Live morning daylight peak time (`HH:MM:SS`). |
| `time` | Evening wind-down start | Live evening wind-down start time (`HH:MM:SS`). |
| `time` | Evening wind-down end | Live evening wind-down end time (`HH:MM:SS`). |
| `time` | Winter hold until | Live winter afternoon daylight hold cutoff time (`HH:MM:SS`). |

</details>

<details>
<summary>Dynamic scene subentry entities (11 entities per subentry)</summary>

| Platform | Entity | Category | Purpose |
| :--- | :--- | :--- | :--- |
| `switch` | Subentry name (main entity) | Operational | Master toggle enabling automatic animation when target scenes turn on. |
| `binary_sensor` | Active | Operational | `on` while a scene is animating, with `active_scenes`, `active_lights`, `animation_mode`, and `step_index` attributes. |
| `button` | Stop animation | Operational | Immediately stop active scene animations for this subentry. |
| `select` | Animation mode | Configuration | Live animation mode (`organic_drift`, `palette_rotation`, `palette_shuffle`, `phase_wave`, `ember_flicker`). |
| `select` | Direction | Configuration | Live animation direction (`forward`, `reverse`, `ping_pong`). |
| `number` | Step interval | Configuration | Live animation interval in seconds (`1–300 s`). |
| `number` | Transition duration | Configuration | Live transition duration in seconds (`0–60 s`). |
| `number` | Brightness variation | Configuration | Live maximum brightness deviation (`0–50 %`). |
| `number` | Hue variation | Configuration | Live maximum hue shift (`0–180°`). |
| `number` | Saturation variation | Configuration | Live maximum saturation deviation (`0–50 %`). |
| `number` | Color temperature variation | Configuration | Live maximum Kelvin deviation (`0–1500 K`). |

</details>

## Actions and examples

### `dynamic_lighting.apply`

Immediately adapt active managed lights for one profile, specific lights, or all profiles.

| Parameter | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `config_entry_id` | No | All profiles | Optional Dynamic Lighting profile entry ID to target. |
| `entity_id` | No | All managed lights | Optional list of specific `light` entities to adapt. |
| `reset_overrides` | No | `true` | Clear tracked manual overrides before adapting. |
| `transition` | No | Profile default | Optional transition duration in seconds (`0`–`600`, step `0.5`). |
| `adapt_brightness` | No | Profile setting | Optionally force brightness adaptation `true` or `false` for this call. |
| `adapt_color` | No | Profile setting | Optionally force color temperature or sleep RGB adaptation `true` or `false` for this call. |

```yaml
action: dynamic_lighting.apply
data:
  entity_id:
    - light.living_room_lamp
  reset_overrides: true
  transition: 2
```

### `dynamic_lighting.reset_manual_control`

Clear manual overrides for specific lights or an entire profile and optionally re-adapt immediately.

| Parameter | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `config_entry_id` | No | All profiles | Optional Dynamic Lighting profile entry ID to clear. |
| `entity_id` | No | All managed lights | Optional list of specific `light` entities to clear. |
| `apply_after_reset` | No | `true` | Immediately re-adapt active lights after clearing manual overrides. |

```yaml
action: dynamic_lighting.reset_manual_control
data:
  entity_id:
    - light.living_room_lamp
  apply_after_reset: true
```

### `dynamic_lighting.set_manual_control`

Programmatically lock (`true`) or unlock (`false`) brightness and/or color adaptation for specific managed lights. At least one of `brightness` or `color` must be provided.

| Parameter | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `config_entry_id` | No | All profiles | Optional Dynamic Lighting profile entry ID to target. |
| `entity_id` | No | All managed lights | Optional list of specific `light` entities to lock or unlock. |
| `brightness` | No | — | Set `true` to pause brightness adaptation or `false` to resume it. |
| `color` | No | — | Set `true` to pause color adaptation or `false` to resume it. |

```yaml
action: dynamic_lighting.set_manual_control
data:
  entity_id:
    - light.living_room_lamp
  brightness: true
  color: true
```

### `dynamic_lighting.start_scene`

Start or restart dynamic animation for a Home Assistant scene using a matching dynamic scene subentry.

| Parameter | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `scene_entity_id` | Yes | — | Target `scene.*` entity ID to animate. |
| `config_entry_id` | No | Auto-matched | Optional Dynamic Lighting profile entry ID. |
| `subentry_id` | No | Auto-matched | Optional specific dynamic scene subentry ID. |
| `skip_settle` | No | `false` | Skip the settle delay and begin animating immediately. |

```yaml
action: dynamic_lighting.start_scene
data:
  scene_entity_id: scene.living_room_evening
  skip_settle: false
```

### `dynamic_lighting.stop_scene`

Stop one or all active dynamic scene animations and optionally hand released lights directly back to circadian lighting.

| Parameter | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `scene_entity_id` | No | All active scenes | Optional `scene.*` entity ID to stop. Omit to stop all active scenes. |
| `config_entry_id` | No | All profiles | Optional Dynamic Lighting profile entry ID. |
| `subentry_id` | No | All subentries | Optional specific dynamic scene subentry ID. |
| `apply_circadian` | No | `false` | Immediately re-apply circadian brightness and color on lights released by the stopped scene. |

```yaml
action: dynamic_lighting.stop_scene
data:
  scene_entity_id: scene.living_room_evening
  apply_circadian: true
```

## Data updates

Dynamic Lighting runs entirely locally (`local_push`) with zero cloud calls:

- Target lights adapt immediately on intercepted `light.turn_on` / `light.toggle` calls or reactive `off` -> `on` state changes.
- Periodic curve updates run on the configured interval (default `60 seconds`), batch identical payloads, and only transmit when a light deviates by more than `1 %` brightness or `25 K`.
- Target lists are cached in memory and refreshed automatically whenever Home Assistant's entity, device, or area registries change.

## Known limitations

- Zero-flash service interception wraps Home Assistant's `light.turn_on` and `light.toggle` service registry entries. If an upstream Home Assistant Core release changes the internal service registry structure, the integration logs a warning once and degrades gracefully to reactive `state_changed` adaptation.
- Lights switched on via direct hardware bindings (such as Zigbee Touchlink or physical dimmers bypassing Home Assistant) cannot be intercepted prior to illumination; they adapt immediately when Home Assistant receives the `off` -> `on` state change.
- Zigbee2MQTT hardware groups do not expose member entity lists on their Home Assistant state by default; they are managed as single multicast entities unless member relationships are exposed explicitly.

## Troubleshooting

- **Light does not adapt when turned on**: Verify that the profile's master switch is `on`, `Paused` is `off`, the light appears under `managed_lights` in the `Manual overrides` sensor attributes, and the light is not owned by a more specific overlapping profile.
- **IKEA or Matter bulb color/brightness glitches**: Add the fixture (or its label) to **Split command lights** or **No-transition lights** under **Configure -> Targets and hardware quirks**.
- **Download diagnostics**: Open **Settings -> Devices & services -> Dynamic Lighting** (three-dot menu -> **Download diagnostics**) to inspect resolved targets, hardware multicast groups, overlap warnings, active overrides, interceptor status, and the current circadian snapshot.

## Removal

1. Go to **Settings -> Devices & services -> Dynamic Lighting** and delete each configured profile entry (this automatically restores Home Assistant's original light services).
2. Uninstall the integration in HACS (or delete `/config/custom_components/dynamic_lighting/`) and restart Home Assistant.

## License

Licensed under the [MIT License](LICENSE).
