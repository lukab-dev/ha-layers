"""Websocket commands for the Layers panel. Read-only: nothing here changes a lamp.

``layers/overview`` answers once; ``layers/subscribe`` answers now and again each time
the engine says something changed (a layer set, cleared or run out, a lamp taken
back, Apply switched), at most every ``THROTTLE_S``. Both are for admins only, as
the panel is.

The panel shows what each lamp is set to and why, grouped by the area the lamp is in.
Everything it needs that the frontend can't read from ``hass`` itself is worked out
here, where it is tested: why a lamp is managed (``via``), which lamps the chosen
areas and labels bring that aren't managed yet (``waiting``), and the layers in use
across lamps.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import floor_registry as fr
from homeassistant.helpers import label_registry as lr
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_call_later

from .const import CLIMATE_DOMAIN, CONF_DEFAULT_POLICY, DOMAIN
from .engine import SIGNAL_UPDATE
from .logic.levels import LEVELS
from .logic.model import POLICY_TAKE_BACK
from .membership import area_of, choice_of, sources, waiting

WS_OVERVIEW = f"{DOMAIN}/overview"
WS_SUBSCRIBE = f"{DOMAIN}/subscribe"
THROTTLE_S = 0.5


@callback
def async_register_commands(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_overview)
    websocket_api.async_register_command(hass, ws_subscribe)


def _name(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    return state.name if state is not None and state.name else entity_id


def _choice_names(hass: HomeAssistant, options: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
    """The saved Lamps page, with names: what the panel's header says it manages."""
    choice = choice_of(options)
    areas, floors, labels = ar.async_get(hass), fr.async_get(hass), lr.async_get(hass)

    def named(ids: list[str], lookup: Any) -> list[dict[str, str]]:
        return [{"id": i, "name": item.name if (item := lookup(i)) else i} for i in ids]

    return {
        "areas": named(choice["areas"], areas.async_get_area),
        "floors": named(choice["floors"], floors.async_get_floor),
        "labels": named(choice["labels"], labels.async_get_label),
        "picked": [{"id": e, "name": _name(hass, e)} for e in choice["picked"]],
        "as_one": [{"id": e, "name": _name(hass, e)} for e in choice["as_one"]],
    }


def _layers_in_use(described: dict[str, Any]) -> list[dict[str, Any]]:
    """Each layer id in use: where, at which priorities, set by whom."""
    found: dict[str, dict[str, Any]] = {}
    for entity_id, entry in described.items():
        for layer in entry["layers"]:
            item = found.setdefault(layer["id"], {"id": layer["id"], "priorities": set(),
                                                  "entities": [], "owners": set(),
                                                  "strengths": set(), "active_on": []})
            item["priorities"].add(layer["priority"])
            item["entities"].append(entity_id)
            if layer.get("owner"):
                item["owners"].add(layer["owner"])
            item["strengths"].add(layer.get("strength") or "soft")
            if entry["active"] == layer["id"]:
                item["active_on"].append(entity_id)
    return [
        {**item, "priorities": sorted(item["priorities"]), "owners": sorted(item["owners"]),
         "strengths": sorted(item["strengths"])}
        for item in sorted(found.values(), key=lambda i: (-max(i["priorities"]), i["id"]))
    ]


def _areas(hass: HomeAssistant, area_ids: set[str]) -> list[dict[str, Any]]:
    """The areas the panel groups by, in the order of their floors."""
    areas, floors = ar.async_get(hass), fr.async_get(hass)
    out = []
    for area_id in area_ids:
        area = areas.async_get_area(area_id)
        if area is None:
            continue
        floor = floors.async_get_floor(area.floor_id) if area.floor_id else None
        out.append({"id": area.id, "name": area.name,
                    "floor": floor.name if floor else None,
                    "floor_level": floor.level if floor else None})
    return sorted(out, key=lambda a: (a["floor_level"] is None, -(a["floor_level"] or 0),
                                      a["floor"] or "", a["name"].lower()))


def overview(hass: HomeAssistant) -> dict[str, Any]:
    """Everything the panel shows, as one message."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        return {"loaded": False}
    entry = entries[0]
    engine = entry.runtime_data.engine
    options = dict(entry.options)
    status, status_attrs = engine.status()
    described = engine.describe()
    via = sources(hass, options)

    entities: dict[str, Any] = {}
    for entity_id, item in described.items():
        entities[entity_id] = {
            **item,
            "name": _name(hass, entity_id),
            "domain": entity_id.split(".", 1)[0],
            "area": area_of(hass, entity_id),
            "via": via.get(entity_id, []),
        }
    pending = {
        entity_id: {"name": _name(hass, entity_id), "domain": entity_id.split(".", 1)[0],
                    "area": area_of(hass, entity_id), "via": via.get(entity_id, [])}
        for entity_id in sorted(waiting(hass, options))
    }
    used = {a for e in (*entities.values(), *pending.values()) if (a := e["area"])}
    return {
        "loaded": True,
        "entry_id": entry.entry_id,
        "apply": engine.apply,
        "apply_climate": engine.climate.apply,
        "status": status,
        "failed": status_attrs["failed"],
        "pending_since": status_attrs["pending_since"],
        "default_policy": options.get(CONF_DEFAULT_POLICY, POLICY_TAKE_BACK),
        "choice": _choice_names(hass, options),
        "areas": _areas(hass, used),
        "entities": entities,
        "waiting": pending,
        "layers": _layers_in_use(described),
        "levels": {name: list(band) for name, band in LEVELS.items()},
        "counts": {
            "lamps": sum(1 for e in entities if not e.startswith(f"{CLIMATE_DOMAIN}.")),
            "thermostats": sum(1 for e in entities if e.startswith(f"{CLIMATE_DOMAIN}.")),
            "layered": sum(1 for e in entities.values() if e["layers"]),
            "waiting": len(pending),
        },
    }


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): WS_OVERVIEW})
@callback
def ws_overview(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                msg: dict[str, Any]) -> None:
    connection.send_result(msg["id"], overview(hass))


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): WS_SUBSCRIBE})
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                 msg: dict[str, Any]) -> None:
    later: CALLBACK_TYPE | None = None

    @callback
    def send(_now: Any = None) -> None:
        nonlocal later
        later = None
        connection.send_message(websocket_api.event_message(msg["id"], overview(hass)))

    @callback
    def changed() -> None:
        nonlocal later
        if later is None:
            later = async_call_later(hass, THROTTLE_S, send)

    unsub_signal = async_dispatcher_connect(hass, SIGNAL_UPDATE, changed)

    @callback
    def unsubscribe() -> None:
        unsub_signal()
        if later is not None:
            later()

    connection.subscriptions[msg["id"]] = unsubscribe
    connection.send_result(msg["id"])
    send()
