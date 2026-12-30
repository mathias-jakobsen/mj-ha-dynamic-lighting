"""Lightweight Home Assistant runtime stubs for standalone unit testing."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
import sys
import types
from typing import Any
import uuid


class StubHomeAssistantError(Exception):
    """Stub for HomeAssistantError."""

    def __init__(
        self,
        message: str = "",
        *,
        translation_domain: str | None = None,
        translation_key: str | None = None,
        translation_placeholders: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message or translation_key or "")
        self.translation_domain = translation_domain
        self.translation_key = translation_key
        self.translation_placeholders = translation_placeholders or {}


class StubServiceValidationError(StubHomeAssistantError):
    """Stub for ServiceValidationError."""


@dataclass
class StubContext:
    """Minimal Home Assistant Context stub."""

    user_id: str | None = None
    parent_id: str | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex)


@dataclass
class StubState:
    """Minimal Home Assistant State stub."""

    entity_id: str
    state: str
    attributes: dict[str, Any] = field(default_factory=dict)
    context: StubContext = field(default_factory=StubContext)


@dataclass
class StubEvent:
    """Minimal Home Assistant Event stub."""

    event_type: str
    data: dict[str, Any] = field(default_factory=dict)
    context: StubContext = field(default_factory=StubContext)


@dataclass
class StubServiceCall:
    """Minimal Home Assistant ServiceCall stub."""

    hass: Any
    domain: str
    service: str
    data: dict[str, Any] = field(default_factory=dict)
    context: StubContext = field(default_factory=StubContext)


@dataclass
class StubHassJob:
    """Minimal HassJob wrapper."""

    target: Callable[..., Any]


@dataclass
class StubService:
    """Minimal Service registry entry."""

    func: Callable[..., Any]
    schema: Any = None
    supports_response: Any = None

    @property
    def job(self) -> StubHassJob:
        return StubHassJob(target=self.func)


@dataclass
class StubConfigSubentry:
    """Minimal Home Assistant ConfigSubentry stub."""

    subentry_id: str
    subentry_type: str
    title: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class StubConfigEntry:
    """Minimal ConfigEntry stub with live options and subentry persistence."""

    entry_id: str
    title: str = "Dynamic lighting"
    data: dict[str, Any] = field(default_factory=dict)
    options: dict[str, Any] = field(default_factory=dict)
    subentries: dict[str, StubConfigSubentry] = field(default_factory=dict)
    unique_id: str | None = None
    runtime_data: Any = None


class StubConfigEntries:
    """Minimal ConfigEntries manager supporting async_update_entry and subentries."""

    def async_update_entry(
        self,
        entry: StubConfigEntry,
        *,
        data: dict[str, Any] | None = None,
        options: dict[str, Any] | None = None,
        title: str | None = None,
    ) -> bool:
        if data is not None:
            entry.data = dict(data)
        if options is not None:
            entry.options = dict(options)
        if title is not None:
            entry.title = title
        return True

    def async_update_subentry(
        self,
        entry: StubConfigEntry,
        subentry: StubConfigSubentry,
        *,
        data: dict[str, Any] | None = None,
        title: str | None = None,
    ) -> bool:
        if data is not None:
            subentry.data = dict(data)
        if title is not None:
            subentry.title = title
        return True

    async def async_reload(self, entry_id: str) -> bool:
        return True


class StubStateMachine:
    """In-memory Home Assistant state machine."""

    def __init__(self, bus: StubEventBus) -> None:
        self._states: dict[str, StubState] = {}
        self._bus = bus

    def get(self, entity_id: str) -> StubState | None:
        return self._states.get(entity_id)

    def async_all(self, domain: str | None = None) -> list[StubState]:
        if domain is None:
            return list(self._states.values())
        prefix = f"{domain}."
        return [st for eid, st in self._states.items() if eid.startswith(prefix)]

    def async_set(
        self,
        entity_id: str,
        state: str,
        attributes: dict[str, Any] | None = None,
        *,
        context: StubContext | None = None,
        fire_event: bool = True,
    ) -> None:
        old_state = self._states.get(entity_id)
        ctx = context or StubContext()
        new_state = StubState(
            entity_id=entity_id,
            state=state,
            attributes=dict(attributes or {}),
            context=ctx,
        )
        self._states[entity_id] = new_state
        if fire_event:
            self._bus.async_fire(
                "state_changed",
                {
                    "entity_id": entity_id,
                    "old_state": old_state,
                    "new_state": new_state,
                },
                context=ctx,
            )


class StubEventBus:
    """Synchronous/async event bus stub."""

    def __init__(self) -> None:
        self._listeners: dict[str, list[Callable[[StubEvent], Any]]] = {}

    def async_listen(
        self, event_type: str, listener: Callable[[StubEvent], Any]
    ) -> Callable[[], None]:
        self._listeners.setdefault(event_type, []).append(listener)

        def _unsub() -> None:
            listeners = self._listeners.get(event_type, [])
            if listener in listeners:
                listeners.remove(listener)

        return _unsub

    def async_listen_once(
        self, event_type: str, listener: Callable[[StubEvent], Any]
    ) -> Callable[[], None]:
        def _once(event: StubEvent) -> Any:
            unsub()
            return listener(event)

        unsub = self.async_listen(event_type, _once)
        return unsub

    def async_fire(
        self,
        event_type: str,
        event_data: dict[str, Any] | None = None,
        *,
        context: StubContext | None = None,
    ) -> None:
        event = StubEvent(
            event_type=event_type,
            data=dict(event_data or {}),
            context=context or StubContext(),
        )
        for listener in list(self._listeners.get(event_type, [])):
            res = listener(event)
            if asyncio.iscoroutine(res):
                asyncio.get_running_loop().create_task(res)


class StubServiceRegistry:
    """In-memory service registry mimicking Home Assistant's _services map."""

    def __init__(self, hass: StubHomeAssistant) -> None:
        self._hass = hass
        self._services: dict[str, dict[str, StubService]] = {}

    def async_register(
        self,
        domain: str,
        service: str,
        service_func: Callable[..., Any],
        schema: Any = None,
        supports_response: Any = None,
    ) -> None:
        self._services.setdefault(domain, {})[service] = StubService(
            func=service_func, schema=schema, supports_response=supports_response
        )

    def has_service(self, domain: str, service: str) -> bool:
        return service in self._services.get(domain, {})

    async def async_call(
        self,
        domain: str,
        service: str,
        service_data: dict[str, Any] | None = None,
        *,
        blocking: bool = False,
        context: StubContext | None = None,
    ) -> Any:
        svc = self._services[domain][service]
        data = dict(service_data or {})
        if callable(svc.schema):
            data = svc.schema(data)
        call = StubServiceCall(
            hass=self._hass,
            domain=domain,
            service=service,
            data=data,
            context=context or StubContext(),
        )
        res = svc.func(call)
        if asyncio.iscoroutine(res):
            return await res
        return res


@dataclass
class StubEntityEntry:
    entity_id: str
    device_id: str | None = None
    area_id: str | None = None
    labels: set[str] = field(default_factory=set)
    hidden_by: str | None = None
    disabled_by: str | None = None
    platform: str | None = None


@dataclass
class StubDeviceEntry:
    id: str
    area_id: str | None = None
    labels: set[str] = field(default_factory=set)
    model: str | None = None
    identifiers: set[tuple[str, str]] = field(default_factory=set)


@dataclass
class StubAreaEntry:
    id: str
    name: str
    floor_id: str | None = None
    labels: set[str] = field(default_factory=set)


class StubEntityRegistry:
    def __init__(self) -> None:
        self.entities: dict[str, StubEntityEntry] = {}

    def add(self, entry: StubEntityEntry) -> None:
        self.entities[entry.entity_id] = entry

    def async_get(self, entity_id: str) -> StubEntityEntry | None:
        return self.entities.get(entity_id)


class StubDeviceRegistry:
    def __init__(self) -> None:
        self.devices: dict[str, StubDeviceEntry] = {}

    def add(self, device: StubDeviceEntry) -> None:
        self.devices[device.id] = device

    def async_get(self, device_id: str) -> StubDeviceEntry | None:
        return self.devices.get(device_id)

    def async_get_or_create(
        self,
        *,
        config_entry_id: str,
        identifiers: set[tuple[str, str]] | None = None,
        name: str | None = None,
        manufacturer: str | None = None,
        model: str | None = None,
        entry_type: Any = None,
        via_device_id: str | None = None,
        **_kwargs: Any,
    ) -> StubDeviceEntry:
        ident_set = set(identifiers or ())
        for existing in self.devices.values():
            if existing.identifiers & ident_set:
                return existing
        new_id = f"device_{len(self.devices) + 1}"
        entry = StubDeviceEntry(
            id=new_id,
            model=model,
            identifiers=ident_set,
        )
        self.devices[new_id] = entry
        return entry


class StubAreaRegistry:
    def __init__(self) -> None:
        self.areas: dict[str, StubAreaEntry] = {}

    def add(self, area: StubAreaEntry) -> None:
        self.areas[area.id] = area

    def async_list_areas(self) -> list[StubAreaEntry]:
        return list(self.areas.values())


class StubHomeAssistant:
    """Minimal HomeAssistant instance for async unit tests."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.bus = StubEventBus()
        self.states = StubStateMachine(self.bus)
        self.services = StubServiceRegistry(self)
        self.config_entries = StubConfigEntries()
        self.entity_registry = StubEntityRegistry()
        self.device_registry = StubDeviceRegistry()
        self.area_registry = StubAreaRegistry()
        self.is_running: bool = True
        self.is_stopping: bool = False
        self.scheduled_callbacks: list[tuple[float, Callable[[Any], Any], bool]] = []
        self.periodic_callbacks: list[Callable[[Any], Any]] = []

    def async_create_task(self, coro: Any) -> asyncio.Task[Any]:
        return asyncio.get_running_loop().create_task(coro)

    def async_run_hass_job(self, job: StubHassJob, *args: Any) -> Any:
        return job.target(*args)


_NOW_OVERRIDE: datetime | None = None


def set_stub_now(dt_value: datetime | None) -> None:
    """Override stub dt_util.now() return value for deterministic tests."""
    global _NOW_OVERRIDE  # noqa: PLW0603
    _NOW_OVERRIDE = dt_value


def install_ha_stubs() -> None:
    """Install minimal homeassistant and voluptuous stub modules into sys.modules."""
    if "homeassistant.core" in sys.modules:
        return

    # Minimal voluptuous stub if not installed in environment
    try:
        import voluptuous  # noqa: F401
    except ImportError:
        vol_mod = types.ModuleType("voluptuous")

        class _Marker:
            def __init__(self, key: Any, default: Any = None, description: Any = None) -> None:
                self.schema = key
                self.default = default
                self.description = description

        class _Schema:
            def __init__(self, schema: Any) -> None:
                self.schema = schema

            def __call__(self, data: Any) -> Any:
                return data

        vol_mod.Optional = _Marker  # type: ignore[attr-defined]
        vol_mod.Required = _Marker  # type: ignore[attr-defined]
        vol_mod.Schema = _Schema  # type: ignore[attr-defined]
        vol_mod.All = lambda *args: (lambda v: v)  # type: ignore[attr-defined]
        vol_mod.Coerce = lambda t: t  # type: ignore[attr-defined]
        vol_mod.Range = lambda **kwargs: (lambda v: v)  # type: ignore[attr-defined]
        sys.modules["voluptuous"] = vol_mod

    ha = types.ModuleType("homeassistant")
    sys.modules["homeassistant"] = ha

    # homeassistant.const
    const_mod = types.ModuleType("homeassistant.const")

    class Platform:
        SWITCH = "switch"
        SENSOR = "sensor"
        BINARY_SENSOR = "binary_sensor"
        BUTTON = "button"
        NUMBER = "number"
        SELECT = "select"
        TIME = "time"

    class EntityCategory:
        CONFIG = "config"
        DIAGNOSTIC = "diagnostic"

    class UnitOfTime:
        SECONDS = "s"

    const_mod.Platform = Platform  # type: ignore[attr-defined]
    const_mod.EntityCategory = EntityCategory  # type: ignore[attr-defined]
    const_mod.UnitOfTime = UnitOfTime  # type: ignore[attr-defined]
    const_mod.PERCENTAGE = "%"  # type: ignore[attr-defined]
    const_mod.STATE_ON = "on"  # type: ignore[attr-defined]
    const_mod.STATE_OFF = "off"  # type: ignore[attr-defined]
    const_mod.ATTR_ENTITY_ID = "entity_id"  # type: ignore[attr-defined]
    const_mod.EVENT_CALL_SERVICE = "call_service"  # type: ignore[attr-defined]
    const_mod.EVENT_STATE_CHANGED = "state_changed"  # type: ignore[attr-defined]
    const_mod.EVENT_HOMEASSISTANT_STARTED = "homeassistant_started"  # type: ignore[attr-defined]
    const_mod.EVENT_HOMEASSISTANT_STOP = "homeassistant_stop"  # type: ignore[attr-defined]
    const_mod.SERVICE_TURN_ON = "turn_on"  # type: ignore[attr-defined]
    const_mod.SERVICE_TURN_OFF = "turn_off"  # type: ignore[attr-defined]
    const_mod.SERVICE_TOGGLE = "toggle"  # type: ignore[attr-defined]
    sys.modules["homeassistant.const"] = const_mod

    # homeassistant.core
    core_mod = types.ModuleType("homeassistant.core")
    core_mod.HomeAssistant = StubHomeAssistant  # type: ignore[attr-defined]
    core_mod.Context = StubContext  # type: ignore[attr-defined]
    core_mod.Event = StubEvent  # type: ignore[attr-defined]
    core_mod.State = StubState  # type: ignore[attr-defined]
    core_mod.ServiceCall = StubServiceCall  # type: ignore[attr-defined]
    core_mod.callback = lambda fn: fn  # type: ignore[attr-defined]
    sys.modules["homeassistant.core"] = core_mod

    # homeassistant.exceptions
    exc_mod = types.ModuleType("homeassistant.exceptions")
    exc_mod.HomeAssistantError = StubHomeAssistantError  # type: ignore[attr-defined]
    exc_mod.ServiceValidationError = StubServiceValidationError  # type: ignore[attr-defined]
    sys.modules["homeassistant.exceptions"] = exc_mod

    # homeassistant.util.dt
    util_mod = types.ModuleType("homeassistant.util")
    dt_mod = types.ModuleType("homeassistant.util.dt")
    dt_mod.now = lambda: _NOW_OVERRIDE or datetime.now(timezone.utc)  # type: ignore[attr-defined]
    util_mod.dt = dt_mod  # type: ignore[attr-defined]
    sys.modules["homeassistant.util"] = util_mod
    sys.modules["homeassistant.util.dt"] = dt_mod

    # homeassistant.config_entries
    ce_mod = types.ModuleType("homeassistant.config_entries")

    class ConfigEntry:
        def __class_getitem__(cls, item: Any) -> type:
            return cls

    class ConfigFlow:
        def __init_subclass__(cls, **kwargs: Any) -> None:
            pass

    class OptionsFlow:
        pass

    class ConfigSubentryFlow:
        _parent_entry: StubConfigEntry
        _reconfigure_subentry: StubConfigSubentry

        def _get_entry(self) -> StubConfigEntry:
            return self._parent_entry

        def _get_reconfigure_subentry(self) -> StubConfigSubentry:
            return self._reconfigure_subentry

        def async_show_form(
            self,
            *,
            step_id: str,
            data_schema: Any = None,
            errors: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
            }

        def async_create_entry(
            self, *, title: str, data: dict[str, Any]
        ) -> dict[str, Any]:
            return {"type": "create_entry", "title": title, "data": data}

        def async_update_and_abort(
            self,
            entry: StubConfigEntry,
            subentry: StubConfigSubentry,
            *,
            title: str | None = None,
            data: dict[str, Any] | None = None,
        ) -> dict[str, Any]:
            if title is not None:
                subentry.title = title
            if data is not None:
                subentry.data = dict(data)
            return {"type": "abort", "reason": "reconfigure_successful"}

    ce_mod.ConfigEntry = ConfigEntry  # type: ignore[attr-defined]
    ce_mod.ConfigFlow = ConfigFlow  # type: ignore[attr-defined]
    ce_mod.OptionsFlow = OptionsFlow  # type: ignore[attr-defined]
    ce_mod.ConfigSubentryFlow = ConfigSubentryFlow  # type: ignore[attr-defined]
    ce_mod.ConfigFlowResult = dict  # type: ignore[attr-defined]
    ce_mod.SubentryFlowResult = dict  # type: ignore[attr-defined]
    sys.modules["homeassistant.config_entries"] = ce_mod

    # homeassistant.helpers
    helpers_mod = types.ModuleType("homeassistant.helpers")
    sys.modules["homeassistant.helpers"] = helpers_mod

    cv_mod = types.ModuleType("homeassistant.helpers.config_validation")
    cv_mod.config_entry_only_config_schema = lambda domain: (lambda cfg: cfg)  # type: ignore[attr-defined]
    cv_mod.string = str  # type: ignore[attr-defined]
    cv_mod.boolean = bool  # type: ignore[attr-defined]
    cv_mod.entity_id = str  # type: ignore[attr-defined]
    cv_mod.entity_ids = lambda v: [v] if isinstance(v, str) else list(v)  # type: ignore[attr-defined]
    sys.modules["homeassistant.helpers.config_validation"] = cv_mod
    helpers_mod.config_validation = cv_mod  # type: ignore[attr-defined]

    typing_mod = types.ModuleType("homeassistant.helpers.typing")
    typing_mod.ConfigType = dict  # type: ignore[attr-defined]
    sys.modules["homeassistant.helpers.typing"] = typing_mod

    er_mod = types.ModuleType("homeassistant.helpers.entity_registry")
    er_mod.EVENT_ENTITY_REGISTRY_UPDATED = "entity_registry_updated"  # type: ignore[attr-defined]
    er_mod.async_get = lambda hass: hass.entity_registry  # type: ignore[attr-defined]
    sys.modules["homeassistant.helpers.entity_registry"] = er_mod
    helpers_mod.entity_registry = er_mod  # type: ignore[attr-defined]

    dr_mod = types.ModuleType("homeassistant.helpers.device_registry")
    dr_mod.EVENT_DEVICE_REGISTRY_UPDATED = "device_registry_updated"  # type: ignore[attr-defined]
    dr_mod.async_get = lambda hass: hass.device_registry  # type: ignore[attr-defined]
    dr_mod.DeviceInfo = dict  # type: ignore[attr-defined]

    class DeviceEntryType:
        SERVICE = "service"

    dr_mod.DeviceEntryType = DeviceEntryType  # type: ignore[attr-defined]
    sys.modules["homeassistant.helpers.device_registry"] = dr_mod
    helpers_mod.device_registry = dr_mod  # type: ignore[attr-defined]

    ar_mod = types.ModuleType("homeassistant.helpers.area_registry")
    ar_mod.EVENT_AREA_REGISTRY_UPDATED = "area_registry_updated"  # type: ignore[attr-defined]
    ar_mod.async_get = lambda hass: hass.area_registry  # type: ignore[attr-defined]
    sys.modules["homeassistant.helpers.area_registry"] = ar_mod
    helpers_mod.area_registry = ar_mod  # type: ignore[attr-defined]

    entity_mod = types.ModuleType("homeassistant.helpers.entity")

    class StubEntity:
        def __init__(self) -> None:
            self._on_remove: list[Callable[[], None]] = []

        def async_on_remove(self, func: Callable[[], None]) -> None:
            self._on_remove.append(func)

        def async_write_ha_state(self) -> None:
            pass

    entity_mod.Entity = StubEntity  # type: ignore[attr-defined]
    sys.modules["homeassistant.helpers.entity"] = entity_mod
    helpers_mod.entity = entity_mod  # type: ignore[attr-defined]

    ep_mod = types.ModuleType("homeassistant.helpers.entity_platform")
    ep_mod.AddEntitiesCallback = Any  # type: ignore[attr-defined]
    sys.modules["homeassistant.helpers.entity_platform"] = ep_mod
    helpers_mod.entity_platform = ep_mod  # type: ignore[attr-defined]

    rs_mod = types.ModuleType("homeassistant.helpers.restore_state")

    class RestoreEntity(StubEntity):
        async def async_get_last_state(self) -> Any:
            return None

    rs_mod.RestoreEntity = RestoreEntity  # type: ignore[attr-defined]
    sys.modules["homeassistant.helpers.restore_state"] = rs_mod
    helpers_mod.restore_state = rs_mod  # type: ignore[attr-defined]

    sel_helper_mod = types.ModuleType("homeassistant.helpers.selector")

    class _DummySelector:
        def __init__(self, config: Any = None) -> None:
            self.config = config

    class _DummyConfig:
        def __init__(self, **kwargs: Any) -> None:
            self.__dict__.update(kwargs)

    class _DummyMode:
        DROPDOWN = "dropdown"
        SLIDER = "slider"
        BOX = "box"

    class _DummyUnit:
        KELVIN = "kelvin"

    for name in (
        "TargetSelector",
        "EntitySelector",
        "SelectSelector",
        "TextSelector",
        "BooleanSelector",
        "NumberSelector",
        "ColorTempSelector",
        "ColorRGBSelector",
        "TimeSelector",
    ):
        setattr(sel_helper_mod, name, _DummySelector)
    for name in (
        "TargetSelectorConfig",
        "EntityFilterSelectorConfig",
        "EntitySelectorConfig",
        "SelectSelectorConfig",
        "NumberSelectorConfig",
        "ColorTempSelectorConfig",
    ):
        setattr(sel_helper_mod, name, _DummyConfig)
    sel_helper_mod.SelectSelectorMode = _DummyMode  # type: ignore[attr-defined]
    sel_helper_mod.NumberSelectorMode = _DummyMode  # type: ignore[attr-defined]
    sel_helper_mod.ColorTempSelectorUnit = _DummyUnit  # type: ignore[attr-defined]
    sys.modules["homeassistant.helpers.selector"] = sel_helper_mod
    helpers_mod.selector = sel_helper_mod  # type: ignore[attr-defined]

    event_mod = types.ModuleType("homeassistant.helpers.event")

    def _async_call_later(
        hass: StubHomeAssistant, delay: float, action: Callable[[Any], Any]
    ) -> Callable[[], None]:
        entry = [delay, action, False]
        hass.scheduled_callbacks.append(entry)  # type: ignore[arg-type]

        def _cancel() -> None:
            entry[2] = True

        return _cancel

    def _async_track_time_interval(
        hass: StubHomeAssistant, action: Callable[[Any], Any], interval: Any
    ) -> Callable[[], None]:
        hass.periodic_callbacks.append(action)

        def _cancel() -> None:
            if action in hass.periodic_callbacks:
                hass.periodic_callbacks.remove(action)

        return _cancel

    event_mod.async_call_later = _async_call_later  # type: ignore[attr-defined]
    event_mod.async_track_time_interval = _async_track_time_interval  # type: ignore[attr-defined]
    sys.modules["homeassistant.helpers.event"] = event_mod
    helpers_mod.event = event_mod  # type: ignore[attr-defined]

    # homeassistant.components.* entity base classes
    comp_mod = types.ModuleType("homeassistant.components")
    sys.modules["homeassistant.components"] = comp_mod

    num_mod = types.ModuleType("homeassistant.components.number")

    class NumberMode:
        SLIDER = "slider"
        BOX = "box"

    class NumberEntity(StubEntity):
        pass

    num_mod.NumberEntity = NumberEntity  # type: ignore[attr-defined]
    num_mod.NumberMode = NumberMode  # type: ignore[attr-defined]
    sys.modules["homeassistant.components.number"] = num_mod
    comp_mod.number = num_mod  # type: ignore[attr-defined]

    sel_mod = types.ModuleType("homeassistant.components.select")

    class SelectEntity(StubEntity):
        pass

    sel_mod.SelectEntity = SelectEntity  # type: ignore[attr-defined]
    sys.modules["homeassistant.components.select"] = sel_mod
    comp_mod.select = sel_mod  # type: ignore[attr-defined]

    time_mod = types.ModuleType("homeassistant.components.time")

    class TimeEntity(StubEntity):
        pass

    time_mod.TimeEntity = TimeEntity  # type: ignore[attr-defined]
    sys.modules["homeassistant.components.time"] = time_mod
    comp_mod.time = time_mod  # type: ignore[attr-defined]

    sensor_mod = types.ModuleType("homeassistant.components.sensor")

    class SensorStateClass:
        MEASUREMENT = "measurement"

    class SensorEntity(StubEntity):
        pass

    sensor_mod.SensorEntity = SensorEntity  # type: ignore[attr-defined]
    sensor_mod.SensorStateClass = SensorStateClass  # type: ignore[attr-defined]
    sys.modules["homeassistant.components.sensor"] = sensor_mod
    comp_mod.sensor = sensor_mod  # type: ignore[attr-defined]

    switch_mod = types.ModuleType("homeassistant.components.switch")

    class SwitchEntity(StubEntity):
        pass

    switch_mod.SwitchEntity = SwitchEntity  # type: ignore[attr-defined]
    sys.modules["homeassistant.components.switch"] = switch_mod
    comp_mod.switch = switch_mod  # type: ignore[attr-defined]

    bs_mod = types.ModuleType("homeassistant.components.binary_sensor")

    class BinarySensorEntity(StubEntity):
        pass

    bs_mod.BinarySensorEntity = BinarySensorEntity  # type: ignore[attr-defined]
    sys.modules["homeassistant.components.binary_sensor"] = bs_mod
    comp_mod.binary_sensor = bs_mod  # type: ignore[attr-defined]

    btn_mod = types.ModuleType("homeassistant.components.button")

    class ButtonEntity(StubEntity):
        pass

    btn_mod.ButtonEntity = ButtonEntity  # type: ignore[attr-defined]
    sys.modules["homeassistant.components.button"] = btn_mod
    comp_mod.button = btn_mod  # type: ignore[attr-defined]
