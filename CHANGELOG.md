# Changelog

All notable changes to MJ Adaptive Lighting are documented in this file.

## [v1.0.0] - 2026-12-27

### Added
- Initial Platinum-tier release of `mj_adaptive_lighting`.
- Zero-flash `light.turn_on` and `light.toggle` service interception with automatic fallback to reactive `state_changed` (`off` -> `on`) adaptation.
- Circadian engine supporting `time` (including overnight evening wind-down), `sun`, and `hybrid_winter` modes across 5 curve shapes (`sinusoidal`, `sigmoid`, `linear`, `logarithmic`, `quintic`) plus RGB sleep mode with configurable non-RGB fallback policies.
- Event-cached Home Assistant target resolution supporting floors, areas, devices, entities, and labels with exclusion targets, hidden entity filtering, light group deduplication, and deterministic multi-profile overlap ownership.
- Hardware quirk handling for `split` command fixtures (with configurable delay), `no_transition` fixtures, and per-fixture hardware Kelvin clamping.
- In-memory per-light manual override state machine with transition-window drift suppression, individual off-clear timers, bare turn-on reset, and independent pause and presence gating (periodic ticks only).
- Full 2-step Config Flow, menu-driven Options Flow, Reconfigure Flow, diagnostics, EN/DA translations, local brand icons, service actions (`apply`, `reset_manual_control`, `set_manual_control`), and unit test suite.
