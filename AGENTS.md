# MJ Adaptive Lighting Guidelines (Master Rulebook)

All AI interactions, Python modules, translations, workflows, tests, and documentation in this repository MUST strictly adhere to this Master Rulebook.

---

## 1. Core mandates (Mandatory across all files)

### 1.1 Casing: Sentence case everywhere
- All documentation, README text, UI labels, config flow titles, descriptions, service fields, option labels, changelog entries, and comments MUST use **Sentence case**.
- **Exceptions**: Proper nouns, brand names (`Home Assistant`, `HACS`, `Zigbee`, `ZHA`, `Matter`, `Govee`, `IKEA`, `RGB`, `Kelvin`, `GitHub`), and integration display names in `manifest.json` (`MJ Adaptive Lighting`) follow standard capitalization.

### 1.2 Strict prohibition of emojis (NO EMOJIS)
- Do NOT use emojis anywhere in Python, YAML, JSON, Markdown, commit messages, release notes, or code comments. Use Material Design Icons (`mdi:`) for all UI icons.

### 1.3 100% generic and shareable (Zero personal data)
- NEVER hardcode personal entity IDs, device IDs, area names, private addresses, coordinates, or installation-specific identifiers anywhere in code, docs, tests, or `services.yaml` examples.

### 1.4 Architectural soundness and anti-patch mandate
- **Zero symptom treatment**: Fix root causes cleanly (service interception lifecycle, per-light override state machine, transition window protection, registry cache invalidation, overlap ownership); never add ad-hoc fallback patches.

---

## 2. Home Assistant Platinum Quality Scale and brand assets

This integration targets Home Assistant **Integration Quality Scale Platinum** (`quality_scale: "platinum"` in `manifest.json` and documented in `custom_components/mj_adaptive_lighting/quality_scale.yaml`).

- **Local brand icons (mandatory)**: Maintain transparent lossless PNGs in `custom_components/mj_adaptive_lighting/brand/icon.png` (`256x256`) and `brand/icon@2x.png` (`512x512`).
- **Pure async I/O (`async-dependency`)**: Zero blocking calls on the Home Assistant event loop.
- **Strict typing (`strict-typing`)**: Every Python module MUST start with `from __future__ import annotations` and include complete type annotations including typed `ConfigEntry.runtime_data`.
- **Service action standards (`action-setup`, `action-exceptions`, `exception-translations`)**: Register actions in `async_setup`, validate inputs strictly, and raise translated `ServiceValidationError` / `HomeAssistantError` exceptions.
- **Full EN + DA translation parity**: Keep `strings.json`, `translations/en.json`, and `translations/da.json` 100 % aligned on every key.

---

## 3. Validation, SemVer, and HACS release workflow

- **Mandatory local validation before every commit**:
  ```bash
  python3 scripts/validate.py
  python3 -m unittest discover -s tests -v
  ```
- **Release**: Use `python3 scripts/release.py` (`patch|minor|major [--beta]`, `beta`, `rc`, `stable`) with matching entries in `CHANGELOG.md`.
