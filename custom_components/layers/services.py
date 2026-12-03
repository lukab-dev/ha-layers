"""The layers.set / clear / sync / get services.

Registered once in ``async_setup`` (not per entry), and routed to the loaded
entry's engine. Validation that needs no state happens in the schemas; anything
that depends on a lamp's layers (priorities, tombstones) is decided per lamp.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

import voluptuous as vol

from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.const import ATTR_ENTITY_ID, ENTITY_MATCH_ALL
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, State, SupportsResponse
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_ENTITIES,
    ATTR_HVAC_MODE,
    ATTR_LAYER,
    ATTR_MANUAL_TIMEOUT,
    ATTR_MODE,
    ATTR_OFFSET,
    ATTR_ON_EXPIRE,
    ATTR_ONLY_IF_PRESENT,
    ATTR_OWNER,
    ATTR_PRESET_MODE,
    ATTR_PRIORITY,
    ATTR_RESUME_AFTER_MANUAL,
    ATTR_SOURCE,
    ATTR_STATE,
    ATTR_STRENGTH,
    ATTR_TEMPERATURE,
    ATTR_TTL,
    ATTR_UNTIL,
    CLIMATE_DOMAIN,
    DOMAIN,
    LAYER_ID_PATTERN,
    OWNER_MAX_LEN,
    PRIORITY_MAX,
    PRIORITY_MIN,
    SERVICE_CLEAR,
    SERVICE_GET,
    SERVICE_SET,
    SERVICE_SET_BASE,
    SERVICE_SYNC,
)
from .logic.climate import HVAC_MODES, ClimateCommand, ClimateSetRequest
from .logic.levels import LEVEL_NAMES
from .logic.model import (
    LAYER_ACTIVE,
    LAYER_ALL,
    LAYER_BASE,
    MODE_ADJUST,
    MODE_FOLLOW,
    MODE_SET,
    MODES,
    OFF,
    ON,
    ON_EXPIRE_CHOICES,
    ON_EXPIRE_SAFE,
    SRC_AUTOMATION,
    SRC_USER,
    STRENGTH_SOFT,
    STRENGTHS,
    Color,
    Command,
    SetRequest,
)
from .logic.policy import PolicyError
from . import scenes
from .targets import names_no_effect, normalise_call, service_targets

if TYPE_CHECKING:
    from .engine import Engine

ATTR_TRANSITION = "transition"
_BRIGHTNESS = ("brightness", "brightness_pct")
_COLORS = ("color_temp_kelvin", "xy_color", "hs_color", "rgb_color")
_CLIMATE = (ATTR_HVAC_MODE, ATTR_TEMPERATURE, ATTR_PRESET_MODE, ATTR_OFFSET)
_ID = re.compile(LAYER_ID_PATTERN)


def _priority(value: Any) -> int | str:
    """A number 1-99, or a level's name (logic/levels.py). The editor sends numbers as text."""
    if isinstance(value, str) and value.strip().lower() in LEVEL_NAMES:
        return value.strip().lower()
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise vol.Invalid(f"a priority is a number {PRIORITY_MIN}-{PRIORITY_MAX} or one of "
                          f"{', '.join(LEVEL_NAMES)}") from None
    if isinstance(value, float) and value != number:
        raise vol.Invalid("a priority is a whole number")
    return vol.Range(PRIORITY_MIN, PRIORITY_MAX)(number)


def _split_priority(data: dict[str, Any]) -> tuple[int | None, str | None]:
    value = data.get(ATTR_PRIORITY)
    return (None, value) if isinstance(value, str) else (value, None)


def _set_layer_id(value: Any) -> str:
    value = cv.string(value).strip()
    if value in (LAYER_BASE, LAYER_ACTIVE) or _ID.match(value):
        return value
    raise vol.Invalid("layer must be a lowercase id (a-z, 0-9, _), 'base' or 'active'")


def _clear_layer_id(value: Any) -> str:
    value = cv.string(value).strip()
    if value == LAYER_BASE:
        raise vol.Invalid("the base cannot be cleared: set it, or clear the layers above it")
    if value in (LAYER_ACTIVE, LAYER_ALL) or _ID.match(value):
        return value
    raise vol.Invalid("layer must be a lowercase id (a-z, 0-9, _), 'active' or 'all'")


def _pair(lo0: float, hi0: float, lo1: float, hi1: float) -> vol.All:
    return vol.All(
        vol.ExactSequence(
            (vol.All(vol.Coerce(float), vol.Range(lo0, hi0)),
             vol.All(vol.Coerce(float), vol.Range(lo1, hi1)))
        ),
        vol.Coerce(tuple),
    )


def _cross_check(data: dict[str, Any]) -> dict[str, Any]:
    layer, mode = data[ATTR_LAYER], data[ATTR_MODE]
    attrs = [k for k in (*_BRIGHTNESS, *_COLORS) if k in data]
    climate = [k for k in _CLIMATE if k in data]
    if layer in (LAYER_BASE, LAYER_ACTIVE):
        for key in (ATTR_PRIORITY, ATTR_TTL, ATTR_UNTIL, ATTR_STRENGTH):
            if key in data:
                raise vol.Invalid(f"{key} does not apply to layer '{layer}'")
        if data[ATTR_ONLY_IF_PRESENT]:
            raise vol.Invalid(f"only_if_present does not apply to layer '{layer}'")
    if mode == MODE_FOLLOW and climate:
        raise vol.Invalid("a follow layer is for lights: drop hvac_mode, temperature, "
                          "preset_mode and offset")
    if ATTR_OFFSET in data and mode != MODE_ADJUST:
        raise vol.Invalid("an offset needs mode: adjust")
    if data.get(ATTR_HVAC_MODE) == "off" and (ATTR_TEMPERATURE in data or ATTR_PRESET_MODE in data):
        raise vol.Invalid("hvac_mode: off takes no temperature or preset")
    if mode == MODE_FOLLOW:
        if layer in (LAYER_BASE, LAYER_ACTIVE):
            raise vol.Invalid(f"a follow layer needs a layer id, not '{layer}'")
        if ATTR_STATE in data or attrs:
            raise vol.Invalid("a follow layer takes its brightness and colour from its source: "
                              "drop 'state', brightness and colour")
        if ATTR_SOURCE not in data and not data[ATTR_ONLY_IF_PRESENT]:
            raise vol.Invalid("a follow layer needs a source")
        if data.get(ATTR_STRENGTH, STRENGTH_SOFT) != STRENGTH_SOFT:
            raise vol.Invalid("a follow layer is always soft: a person's change never removes it")
        return data
    for key in (ATTR_SOURCE, ATTR_MANUAL_TIMEOUT):
        if key in data:
            raise vol.Invalid(f"{key} only applies to mode: follow")
    if mode == MODE_ADJUST:
        if ATTR_STATE in data:
            raise vol.Invalid("an adjust layer changes attributes only: drop 'state'")
        if set(climate) - {ATTR_OFFSET}:
            raise vol.Invalid("an adjust layer on a climate entity takes an offset only")
        if layer in (LAYER_BASE, LAYER_ACTIVE) and ATTR_OFFSET in data:
            raise vol.Invalid(f"an offset belongs to a layer id, not to '{layer}'")
        if not attrs and ATTR_OFFSET not in data:
            raise vol.Invalid("an adjust layer needs a brightness or a colour")
    if data.get(ATTR_STATE) == OFF and attrs:
        raise vol.Invalid("state: off takes no brightness or colour")
    if mode == MODE_SET and ATTR_STATE not in data and not attrs and not climate:
        raise vol.Invalid("give a state, a brightness or a colour")
    return data


SET_SCHEMA = vol.All(
    cv.make_entity_service_schema(
        {
            vol.Required(ATTR_LAYER): _set_layer_id,
            vol.Optional(ATTR_PRIORITY): _priority,
            vol.Optional(ATTR_MODE, default=MODE_SET): vol.In(MODES),
            vol.Optional(ATTR_STATE): vol.All(cv.string, vol.Lower, vol.In([ON, OFF])),
            vol.Exclusive("brightness", "brightness"): vol.All(vol.Coerce(int), vol.Range(1, 255)),
            vol.Exclusive("brightness_pct", "brightness"): vol.All(vol.Coerce(float), vol.Range(1, 100)),
            vol.Exclusive("color_temp_kelvin", "color"): vol.All(vol.Coerce(int), vol.Range(1000, 12000)),
            vol.Exclusive("xy_color", "color"): _pair(0, 1, 0, 1),
            vol.Exclusive("hs_color", "color"): _pair(0, 360, 0, 100),
            vol.Exclusive("rgb_color", "color"): vol.All(
                vol.ExactSequence((cv.byte, cv.byte, cv.byte)), vol.Coerce(tuple)
            ),
            vol.Optional(ATTR_TRANSITION): vol.All(vol.Coerce(float), vol.Range(0, 300)),
            vol.Exclusive(ATTR_TTL, "expiry"): cv.positive_time_period,
            vol.Exclusive(ATTR_UNTIL, "expiry"): cv.datetime,
            vol.Optional(ATTR_RESUME_AFTER_MANUAL, default=False): cv.boolean,
            vol.Optional(ATTR_ON_EXPIRE, default=ON_EXPIRE_SAFE): vol.In(ON_EXPIRE_CHOICES),
            vol.Optional(ATTR_ONLY_IF_PRESENT, default=False): cv.boolean,
            vol.Optional(ATTR_OWNER): vol.All(cv.string, vol.Length(max=OWNER_MAX_LEN)),
            vol.Optional(ATTR_SOURCE): cv.entity_id,
            vol.Optional(ATTR_MANUAL_TIMEOUT): cv.positive_time_period,
            vol.Optional(ATTR_STRENGTH): vol.In(STRENGTHS),
            # Climate entities (ignored by lamps, as brightness and colour are by thermostats).
            vol.Optional(ATTR_HVAC_MODE): vol.All(cv.string, vol.Lower, vol.In(HVAC_MODES)),
            vol.Optional(ATTR_TEMPERATURE): vol.All(vol.Coerce(float), vol.Range(-50, 100)),
            vol.Optional(ATTR_PRESET_MODE): vol.All(cv.string, vol.Length(min=1, max=64)),
            vol.Optional(ATTR_OFFSET): vol.All(vol.Coerce(float), vol.Range(-30, 30)),
        }
    ),
    _cross_check,
)

CLEAR_SCHEMA = vol.Schema(
    {
        **cv.ENTITY_SERVICE_FIELDS,
        vol.Required(ATTR_LAYER): _clear_layer_id,
        vol.Optional(ATTR_TRANSITION): vol.All(vol.Coerce(float), vol.Range(0, 300)),
    }
)
TARGET_ONLY_SCHEMA = vol.Schema({**cv.ENTITY_SERVICE_FIELDS})


def _one_scene(data: dict[str, Any]) -> dict[str, Any]:
    if (ATTR_ENTITIES in data) == _has_target(data):
        raise vol.Invalid("give either scenes as the target or 'entities', not both")
    return data


SET_BASE_SCHEMA = vol.All(
    vol.Schema(
        {
            **cv.ENTITY_SERVICE_FIELDS,
            # Read the way scene.apply reads it (scenes.apply_states); members it
            # cannot read are left out, as scene.apply would refuse them.
            vol.Optional(ATTR_ENTITIES): vol.All(dict, vol.Length(min=1)),
            vol.Optional(ATTR_TRANSITION): vol.All(vol.Coerce(float), vol.Range(0, 300)),
        }
    ),
    _one_scene,
)


# --------------------------------------------------------------------------- helpers


def _engine(hass: HomeAssistant) -> Engine:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
    return entries[0].runtime_data.engine


def _has_target(data: dict[str, Any]) -> bool:
    return any(k in data for k in (ATTR_ENTITY_ID, "device_id", "area_id", "floor_id", "label_id"))


def _lamps(hass: HomeAssistant, engine: Engine, data: dict[str, Any], *, required: bool) -> list[str] | None:
    """Enrolled lamps a call targets, plus explicitly named lamps that are not
    enrolled (they are reported as skipped). ``None`` means "no target given"."""
    if not _has_target(data):
        if required:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_targets")
        return None
    if data.get(ATTR_ENTITY_ID) == ENTITY_MATCH_ALL:
        return sorted([*engine.records, *engine.climate.records])
    explicit, indirect = service_targets(hass, data, engine.all_enrolled)
    lamps = sorted(explicit | (indirect & engine.all_enrolled))
    if not lamps:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_targets")
    return lamps


def _split(entities: list[str] | None) -> tuple[list[str] | None, list[str] | None]:
    """Targets as (lamps, thermostats); ``None`` stays "no target" for both."""
    if entities is None:
        return None, None
    climate = [e for e in entities if e.split(".", 1)[0] == CLIMATE_DOMAIN]
    return [e for e in entities if e not in climate], climate


def _has_lamp_fields(data: dict[str, Any]) -> bool:
    return ATTR_STATE in data or any(k in data for k in (*_BRIGHTNESS, *_COLORS)) or (
        data[ATTR_MODE] == MODE_FOLLOW)


def _nothing_for(kind: str, fields: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN, translation_key="invalid_request",
        translation_placeholders={"reason": f"the call targets {kind} but gives none of {fields}"},
    )


def _climate_request(data: dict[str, Any]) -> ClimateSetRequest:
    return ClimateSetRequest(
        layer=data[ATTR_LAYER],
        command=ClimateCommand(data.get(ATTR_HVAC_MODE), data.get(ATTR_TEMPERATURE),
                               data.get(ATTR_PRESET_MODE), data.get(ATTR_OFFSET)),
        priority=_split_priority(data)[0],
        level=_split_priority(data)[1],
        mode=data[ATTR_MODE],
        expires_at=_expires_at(data),
        on_expire=data[ATTR_ON_EXPIRE],
        only_if_present=data[ATTR_ONLY_IF_PRESENT],
        owner=data.get(ATTR_OWNER),
        strength=data.get(ATTR_STRENGTH),
    )


def _command(data: dict[str, Any]) -> Command:
    brightness = data.get("brightness")
    if brightness is None and data.get("brightness_pct") is not None:
        brightness = round(255 * data["brightness_pct"] / 100)
    color = None
    if "xy_color" in data:
        color = Color.xy(*data["xy_color"])
    elif "hs_color" in data:
        color = Color("hs_color", tuple(float(v) for v in data["hs_color"]))
    elif "rgb_color" in data:
        color = Color("rgb_color", tuple(float(v) for v in data["rgb_color"]))
    elif "color_temp_kelvin" in data:
        color = Color.kelvin(data["color_temp_kelvin"])
    state = data.get(ATTR_STATE)
    if (
        state is None
        and data[ATTR_MODE] == MODE_SET
        and data[ATTR_LAYER] not in (LAYER_BASE, LAYER_ACTIVE)
        # A renewal never changes a layer's mode: the policy reads its attributes
        # the way the layer's own mode does (a set layer: "on like this").
        and not data[ATTR_ONLY_IF_PRESENT]
    ):
        state = ON  # a set layer with attributes and no state means "on like this"
    return Command(state, brightness, color)


def _expires_at(data: dict[str, Any]) -> float | None:
    now = dt_util.utcnow()
    if ATTR_TTL in data:
        return (now + data[ATTR_TTL]).timestamp()
    if ATTR_UNTIL in data:
        until = data[ATTR_UNTIL]
        if until.tzinfo is None:  # a naive time from an automation means local time
            until = until.replace(tzinfo=dt_util.get_default_time_zone())
        until = dt_util.as_utc(until)
        if until <= now:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="invalid_request",
                translation_placeholders={"reason": "'until' is in the past"},
            )
        return until.timestamp()
    return None


def _policy_error(err: PolicyError, req: SetRequest) -> ServiceValidationError:
    placeholders = {"layer": req.layer, "entity_id": "", "priority": str(req.priority or req.level),
                    "other": "", "reason": str(err)}
    placeholders.update({k: str(v) for k, v in err.placeholders.items()})
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=err.code if err.code in ("priority_required", "priority_conflict") else "invalid_request",
        translation_placeholders=placeholders,
    )


# --------------------------------------------------------------------------- handlers


async def _async_set(call: ServiceCall) -> ServiceResponse:
    engine = _engine(call.hass)
    data = dict(call.data)
    targets = _lamps(call.hass, engine, data, required=True) or []
    await _check_allowed(call, _affected(engine, targets))
    # A follow layer shows its source's brightness and colour on the lamps: reading
    # the source through them needs the right to read it.
    source = data.get(ATTR_SOURCE)
    if source is not None and not (await _may(call, POLICY_READ))(source):
        raise Unauthorized(context=call.context, entity_id=source, permission=POLICY_READ)
    lamps, climates = _split(targets)
    if lamps and not _has_lamp_fields(data):
        raise _nothing_for("lights or switches", "state, brightness, colour")
    if climates and not any(k in data for k in _CLIMATE):
        raise _nothing_for("climate entities", "hvac_mode, temperature, preset_mode, offset")
    results: dict[str, str] = {}
    if climates:
        creq = _climate_request(data)
        try:
            engine.climate.validate_set(climates, creq)
        except PolicyError as err:
            raise _policy_error(err, creq) from err
    if lamps:
        results.update(_set_lamps(call, engine, data, lamps))
    if climates:
        results.update(engine.climate.set_layer(climates, creq, parent_id=call.context.id))
        engine.save()
        engine.notify()
    return {"entities": results} if call.return_response else None


def _set_lamps(call: ServiceCall, engine: Engine, data: dict[str, Any],
               lamps: list[str]) -> dict[str, str]:
    req = SetRequest(
        layer=data[ATTR_LAYER],
        command=_command(data),
        priority=_split_priority(data)[0],
        level=_split_priority(data)[1],
        mode=data[ATTR_MODE],
        expires_at=_expires_at(data),
        resume_after_manual=data[ATTR_RESUME_AFTER_MANUAL],
        on_expire=data[ATTR_ON_EXPIRE],
        only_if_present=data[ATTR_ONLY_IF_PRESENT],
        owner=data.get(ATTR_OWNER),
        source=data.get(ATTR_SOURCE),
        manual_timeout=(data[ATTR_MANUAL_TIMEOUT].total_seconds()
                        if ATTR_MANUAL_TIMEOUT in data else None),
        transition=data.get(ATTR_TRANSITION) if data[ATTR_MODE] == MODE_FOLLOW else None,
        strength=data.get(ATTR_STRENGTH),
    )
    try:
        engine.validate_set(lamps, req)
    except PolicyError as err:
        raise _policy_error(err, req) from err
    return engine.set_layer(lamps, req, transition=data.get(ATTR_TRANSITION),
                            parent_id=call.context.id)


def _scene_intent(hass: HomeAssistant, state: State) -> tuple[Command, frozenset[str]] | None:
    """The command a scene's state gives its lamp, read as the call Home Assistant's
    scene would send it (SPEC 7.1); ``None`` when the intent cannot be known."""
    reproduced = scenes.reproduced_call(state)
    if reproduced is None:
        return None
    service, data = reproduced
    if "effect" in data and names_no_effect(data["effect"]):
        # "No effect" is something Layers' command cannot say. On a lamp that is not
        # running one there is nothing to say; a lamp that is goes to Home Assistant's
        # scene, which switches the effect off.
        live = hass.states.get(state.entity_id)
        if live is not None and not names_no_effect(live.attributes.get("effect")):
            return None
    _lamps, _via, intent, groups = normalise_call(
        hass, {ATTR_ENTITY_ID: state.entity_id, **data}, service, {state.entity_id}
    )
    return (intent, groups) if intent is not None else None


async def _may(call: ServiceCall, permission: str) -> Callable[[str], bool]:
    """A test for "this caller has ``permission`` on that entity". A call without a
    user (an automation, a script, Home Assistant itself) and an admin may do anything."""
    if not call.context.user_id:
        return lambda _eid: True
    user = await call.hass.auth.async_get_user(call.context.user_id)
    if user is None:
        raise UnknownUser(context=call.context, permission=permission)
    if user.is_admin:
        return lambda _eid: True
    return lambda eid: user.permissions.check_entity(eid, permission)


async def _check_allowed(call: ServiceCall, entity_ids: Iterable[str]) -> None:
    """A person's call reaches only what Home Assistant would let them change
    directly: every entity Layers changes or sends to on their behalf (for set_base,
    each scene too). Refused as a whole, before anything is changed."""
    allowed = await _may(call, POLICY_CONTROL)
    for eid in entity_ids:
        if not allowed(eid):
            raise Unauthorized(context=call.context, entity_id=eid, permission=POLICY_CONTROL)


def _affected(engine: Engine, entities: list[str] | None) -> list[str]:
    """The enrolled entities a set, clear or sync acts on. No target is every enrolled
    one; a named entity that is not enrolled is only reported, never changed."""
    managed = engine.all_enrolled | set(engine.records) | set(engine.climate.records)
    return sorted(managed) if entities is None else [e for e in entities if e in managed]


async def _async_set_base(call: ServiceCall) -> ServiceResponse:
    """SPEC 5.6: a scene through Layers. The lamps Layers manages get their new base
    and, at once, their effective command; everything else in the scene is passed on
    to Home Assistant's scene, under the caller's context."""
    hass = call.hass
    engine = _engine(hass)
    data = dict(call.data)
    transition = data.get(ATTR_TRANSITION)
    if ATTR_ENTITIES in data:
        wanted, found, unread = scenes.apply_states(data[ATTR_ENTITIES]), [], []
        if not wanted:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="invalid_request",
                translation_placeholders={"reason": "'entities' names no entity and state"},
            )
    else:
        wanted, found, unread = scenes.read_scenes(hass, data)
        if not found:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_scenes")
    routed: dict[str, tuple[Command, frozenset[str]]] = {}
    passed: dict[str, State] = {}
    for eid, state in wanted.items():
        intent = _scene_intent(hass, state) if eid in engine.enrolled else None
        if intent is not None:
            routed[eid] = intent
        elif eid not in engine.enrolled or scenes.reproduced_call(state) is not None:
            passed[eid] = state     # not Layers' lamp, or an intent only the lamp can tell
    await _check_allowed(call, [*found, *sorted(routed), *sorted(passed)])
    results = engine.set_base(
        routed, source=SRC_USER if call.context.user_id else SRC_AUTOMATION,
        user_id=call.context.user_id, transition=transition, parent_id=call.context.id,
    )
    extra = {ATTR_TRANSITION: transition} if transition is not None else {}
    if passed:
        await hass.services.async_call(
            scenes.SCENE_DOMAIN, "apply",
            {ATTR_ENTITIES: scenes.as_apply_entities(passed), **extra},
            blocking=True, context=call.context,
        )
    if unread:
        await hass.services.async_call(
            scenes.SCENE_DOMAIN, "turn_on", {ATTR_ENTITY_ID: unread, **extra},
            blocking=True, context=call.context,
        )
    if not call.return_response:
        return None
    return {"entities": results, "passed_on": sorted([*passed, *unread])}


async def _async_clear(call: ServiceCall) -> ServiceResponse:
    engine = _engine(call.hass)
    data = dict(call.data)
    # 'all' and 'active' mean something different on every lamp: they need a target.
    targets = _lamps(call.hass, engine, data,
                     required=data[ATTR_LAYER] in (LAYER_ALL, LAYER_ACTIVE))
    await _check_allowed(call, _affected(engine, targets))
    lamps, climates = _split(targets)
    try:
        results: dict[str, str] = {}
        if lamps is None or lamps:
            results.update(engine.clear_layer(lamps, data[ATTR_LAYER],
                                              transition=data.get(ATTR_TRANSITION),
                                              parent_id=call.context.id))
        if climates is None or climates:
            results.update(engine.climate.clear_layer(climates, data[ATTR_LAYER],
                                                      parent_id=call.context.id))
            engine.save()
            engine.notify()
    except PolicyError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="invalid_request",
            translation_placeholders={"layer": data[ATTR_LAYER], "entity_id": "",
                                      "reason": str(err)},
        ) from err
    return {"entities": results} if call.return_response else None


async def _async_sync(call: ServiceCall) -> ServiceResponse:
    engine = _engine(call.hass)
    targets = _lamps(call.hass, engine, dict(call.data), required=False)
    await _check_allowed(call, _affected(engine, targets))
    lamps, climates = _split(targets)
    results: dict[str, str] = {}
    if lamps is None or lamps:
        results.update(engine.sync(lamps, parent_id=call.context.id))
    if climates is None or climates:
        results.update(engine.climate.sync(climates, parent_id=call.context.id))
        engine.save()
        engine.notify()
    return {"entities": results} if call.return_response else None


async def _async_get(call: ServiceCall) -> ServiceResponse:
    engine = _engine(call.hass)
    lamps = _lamps(call.hass, engine, dict(call.data), required=False)
    readable = await _may(call, POLICY_READ)
    described = engine.describe(lamps)
    return {"apply": engine.apply,
            "entities": {eid: entry for eid, entry in described.items() if readable(eid)}}


def async_register_services(hass: HomeAssistant) -> None:
    hass.services.async_register(DOMAIN, SERVICE_SET, _async_set, SET_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_CLEAR, _async_clear, CLEAR_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_SET_BASE, _async_set_base, SET_BASE_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_SYNC, _async_sync, TARGET_ONLY_SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, SERVICE_GET, _async_get, TARGET_ONLY_SCHEMA,
                                 supports_response=SupportsResponse.ONLY)
