# Changelog

All notable changes to Dynamic Lighting are documented in this file.

## [v2.2.0] - 2026-12-30

### Added
- **Native Dynamic Scenes subentries:** Added optional **Dynamic scene** config subentries under any Dynamic Lighting profile to automatically animate activated Home Assistant scenes across five mathematical modes (`organic_drift`, `palette_rotation`, `palette_shuffle`, `phase_wave`, and `ember_flicker`) with `forward`, `reverse`, and `ping_pong` directions.
- **Software transition sub-stepping and inherited hardware quirks:** Automatically interpolates color and brightness sub-steps for lights lacking hardware transitions (such as Govee or Matter fixtures), deduplicates unchanged brightness calls, and inherits split-command settings and light-group deduplication directly from the parent profile.
- **Conflict-free circadian handoff:** Tracks actively animated scene lights at the hub level so circadian periodic updates and turn-on interception never conflict with active scenes, with per-light drift release (`release_light` or `stop_scene`) and automatic conflicting-scene detection.
- **Live Dynamic Scene controls and actions:** Added operational entities (`switch`, `binary_sensor`, `button`), live `CONFIG` entities (`animation_mode`, `direction`, `step_interval_seconds`, `transition_seconds`, and brightness/hue/saturation/Kelvin variations), and native `dynamic_lighting.start_scene` / `dynamic_lighting.stop_scene` service actions (with optional `apply_circadian: true` restoration).

## [v2.1.0] - 2026-12-29

### Added
- **Dynamic Areas smart light group compatibility:** Recognized synthetic Dynamic Areas smart light groups during target resolution so they are skipped in area/floor/label scans, expanded cleanly when targeted explicitly or via `dynamic_lighting.*` actions, and passed through intact on outer `light.turn_on`/`light.toggle` calls so Dynamic Areas applies active-only filtering before inner zero-flash interception.

### Improved
- **Home Assistant Marketplace categories and documentation:** Added official Home Assistant integration categories (`lighting`, `helpers`) to `manifest.json` and standardized GitHub and service action documentation.

### Fixed
- **Hardware group member service resolution:** Fixed profile resolution when calling actions against an individual member bulb of a managed hardware multicast group.
- **Hassfest translation compliance:** Removed single quotes around placeholders in translated exception messages across English and Danish translations.

## [v2.1.0-beta01] - 2026-12-29

### Added
- **Dynamic Areas smart light group compatibility:** Recognized synthetic `dynamic_areas` smart light groups during target resolution (skipping them in area/floor/label scans, expanding them cleanly when targeted explicitly or via `dynamic_lighting.*` services, and passing outer `light.turn_on`/`light.toggle` calls through intact so Dynamic Areas applies active-only filtering before inner zero-flash interception).

### Fixed
- **Hardware group member service resolution:** Fixed tuple unpacking in `services.py` when resolving the owning profile for an individual member bulb of a managed hardware multicast group.

## [v2.0.2] - 2026-12-28

### Changed
- Upgraded `sleep_states` and `pause_states` in the Options Flow from comma-separated text fields to multi-select chip dropdowns (`SelectSelector` with `multiple=True` and `custom_value=True`) dynamically populated from the bound entity's available states.
- Added domain filtering to `EntitySelector` fields (`winter_season_entity`, `sleep_entity`, `pause_entity`, and `presence_entity`) for cleaner entity picking.

## [v2.0.1] - 2026-12-27

### Fixed
- Prevented double-unsubscribe errors on one-shot `EVENT_HOMEASSISTANT_STARTED` and `EVENT_HOMEASSISTANT_STOP` listeners when unloading or removing a config entry after the event has already fired.

## [v2.0.0] - 2026-12-27

### Changed
- **Breaking**: Renamed the integration, domain, and repository from **MJ Adaptive Lighting** (`mj_adaptive_lighting` / `mj-ha-adaptive-lighting`) to **Dynamic Lighting** (`dynamic_lighting` / `mj-ha-dynamic-lighting`). Existing users upgrading from `v1.x` should remove the old `mj_adaptive_lighting` entry, update service calls to `dynamic_lighting.*`, and add **Dynamic Lighting** fresh.

## [v1.1.2] - 2026-12-27

### Fixed
- Added `EVENT_HOMEASSISTANT_STOP` and `hass.is_stopping` shutdown guards to halt periodic ticks, state reactions, and light commands immediately when Home Assistant shuts down, preventing transient ZHA/bridge warnings during restarts.

## [v1.1.1] - 2026-12-27

### Changed
- Made the master profile enable switch the device's main feature entity (`_attr_name = None`, inheriting the profile device name cleanly in Home Assistant UI and voice assistants).
- Used a responsive transition (`<= 1.0 s`) when live-editing `EntityCategory.CONFIG` entities or pressing **Apply now** so adjustments take visible effect immediately instead of waiting for the long periodic `adaptation_transition_seconds` ramp.

### Fixed
- Replaced invalid `mdi:snowflake-clock` icon on `Winter hold until` with valid `mdi:snowflake`.

## [v1.1.0] - 2026-12-27

### Added
- Smart hardware vs. software light-group intelligence distinguishing native hardware multicast groups (ZHA, Hue, deCONZ, Zigbee2MQTT) from Home Assistant software Light Groups (`platform == "group"`). Software groups are recursively expanded to individual members; complete hardware groups are preserved and auto-promoted when all members match with uniform quirks and no exclusions.
- Dynamic multicast to non-overridden sibling unicast fallback: manually adjusting a single member bulb of a managed hardware group protects that bulb while non-overridden siblings keep adapting, automatically returning to single-packet multicast once the member override clears.
- Redundant child suppression when an intercepted `light.turn_on` or `light.toggle` call targets both a hardware multicast group and its member entities (for example via an `area_id`).
- Dynamic payload batching that groups active lights sharing an identical computed payload into a single `light.turn_on(entity_id=[...])` call per bucket across both standard and split commands.
- Fifteen `EntityCategory.CONFIG` entities per profile (`8` `number`, `2` `select`, and `5` `time`) providing live dashboard and automation control over Kelvin/brightness limits, sleep Kelvin/brightness, transition durations, calculation mode, curve shape, and circadian schedule times with instant persistence and cross-bound `ServiceValidationError` validation.
- Post-startup target refresh and active light synchronization on `EVENT_HOMEASSISTANT_STARTED`, plus automatic late-loading hardware group discovery when ZHA `group_entities` populate after startup.
- Diagnostics reporting for `hardware_groups`, `group_to_members`, and active transition ranges.

### Changed
- Range-aware transition and drift protection: periodic background transition durations are clamped to at most `80 %` of `update_interval_seconds`, and active start/target bounds prevent false overrides mid-transition while immediately detecting out-of-range manual jumps.
- Recorder-friendly sensor state quantization: `Color temperature` rounds its primary state to the nearest `5 K` (retaining `exact_kelvin` in attributes) and `Circadian progress` rounds to integer `0–100 %`.
- Streamlined Options Flow (`schedule_solar`, `sleep_mode`, `overrides_transitions`) with zero duplication against the live `EntityCategory.CONFIG` entities.

## [v1.0.0] - 2026-12-27

### Added
- Initial Platinum-tier release of `mj_adaptive_lighting`.
- Zero-flash `light.turn_on` and `light.toggle` service interception with automatic fallback to reactive `state_changed` (`off` -> `on`) adaptation.
- Circadian engine supporting `time` (including overnight evening wind-down), `sun`, and `hybrid_winter` modes across 5 curve shapes (`sinusoidal`, `sigmoid`, `linear`, `logarithmic`, `quintic`) plus RGB sleep mode with configurable non-RGB fallback policies.
- Event-cached Home Assistant target resolution supporting floors, areas, devices, entities, and labels with exclusion targets, hidden entity filtering, light group deduplication, and deterministic multi-profile overlap ownership.
- Hardware quirk handling for `split` command fixtures (with configurable delay), `no_transition` fixtures, and per-fixture hardware Kelvin clamping.
- In-memory per-light manual override state machine with transition-window drift suppression, individual off-clear timers, bare turn-on reset, and independent pause and presence gating (periodic ticks only).
- Full 2-step Config Flow, menu-driven Options Flow, Reconfigure Flow, diagnostics, EN/DA translations, local brand icons, service actions (`apply`, `reset_manual_control`, `set_manual_control`), and unit test suite.
