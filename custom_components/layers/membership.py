"""Which entities Layers manages: what was picked by hand, plus areas, floors and labels.

The options keep what the person chose (``picked``, ``areas``, ``floors``, ``labels``,
``as_one``)
next to the list the engine reads (``entities``). That list is worked out when the
person saves the Lamps page, and never by itself: a lamp that turns up in a chosen area
later waits, and the options say so, until the page is saved again. So nothing is
enrolled behind the person's back (a fridge plug moved into the kitchen), and a lamp
moved out of an area can't strand the layers it holds.

- An area or a floor brings its lights. Not its switches: a switch in a room is as
  likely to be a fridge or a heater as a lamp. Pick those by hand, or label them.
- A label brings every light, switch and thermostat that carries it, or whose device
  carries it. A label on an area brings that area's lights, as the area would.
- A group picked by hand brings its members. A group reached through an area or a label
  is left out: its members are reached on their own, or deliberately not at all.
- A group chosen to be managed as one light (``as_one``) is itself the lamp. Its members
  are then never managed next to it, because every command would arrive twice: one that
  an area, floor or label brings is left out, and one picked by hand is an error.
- Disabled and hidden entities are never brought by an area, floor or label, and nor
  are config and diagnostic ones, unless the entity itself carries the label.

An entry saved before these options existed has only ``entities``; it counts as all
picked by hand (``picked_of``).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import (
    CLIMATE_DOMAIN,
    CONF_AREAS,
    CONF_AS_ONE,
    CONF_ENTITIES,
    CONF_FLOORS,
    CONF_LABELS,
    CONF_PICKED,
    MANAGED_DOMAINS,
)
from .targets import expand

GROUP_ATTRS = ("entity_id", "is_hue_group", "group_entities")
AREA_DOMAINS = frozenset({"light"})
LIST_LIMIT = 25     # names listed on a page before "and N more"


def is_group(hass: HomeAssistant, entity_id: str) -> bool:
    """A light or switch group of any kind: HA's own, or a vendor's room or zone."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry is not None and entry.platform == "group":
        return True
    state = hass.states.get(entity_id)
    return state is not None and any(attr in state.attributes for attr in GROUP_ATTRS)


def picked_of(options: Mapping[str, Any]) -> list[str]:
    """What was picked by hand. An entry from before areas and labels: all of it."""
    if CONF_PICKED in options:
        return list(options[CONF_PICKED])
    return list(options.get(CONF_ENTITIES, []))


def choice_of(options: Mapping[str, Any]) -> dict[str, list[str]]:
    """The Lamps page as it was saved."""
    return {
        CONF_AREAS: list(options.get(CONF_AREAS, [])),
        CONF_FLOORS: list(options.get(CONF_FLOORS, [])),
        CONF_LABELS: list(options.get(CONF_LABELS, [])),
        CONF_PICKED: picked_of(options),
        CONF_AS_ONE: list(options.get(CONF_AS_ONE, [])),
    }


@dataclass
class Resolution:
    """What a choice of areas, floors, labels and entities comes to."""

    entities: set[str] = field(default_factory=set)
    groups: dict[str, set[str]] = field(default_factory=dict)   # picked group -> members
    empty_groups: list[str] = field(default_factory=list)       # picked, no member found
    no_state: list[str] = field(default_factory=list)           # picked, not there at all
    left_out_groups: set[str] = field(default_factory=set)      # reached indirectly
    as_one: set[str] = field(default_factory=set)               # asked to be one light
    both: dict[str, set[str]] = field(default_factory=dict)     # as one, and chosen again
    left_out_members: set[str] = field(default_factory=set)     # their group is one light

    @property
    def lamps(self) -> set[str]:
        return {e for e in self.entities if e.split(".", 1)[0] != CLIMATE_DOMAIN}

    @property
    def thermostats(self) -> set[str]:
        return {e for e in self.entities if e.split(".", 1)[0] == CLIMATE_DOMAIN}


def _usable(entry: er.RegistryEntry, domains: Collection[str], *, primary_only: bool) -> bool:
    return (
        entry.domain in domains
        and entry.disabled_by is None
        and entry.hidden_by is None
        and (not primary_only or entry.entity_category is None)
    )


def _area_ids(hass: HomeAssistant, areas: Iterable[str], floors: Iterable[str],
              labels: Iterable[str]) -> set[str]:
    reg = ar.async_get(hass)
    ids = {a for a in areas if a in reg.areas}
    for floor_id in floors:
        ids.update(a.id for a in reg.areas.get_areas_for_floor(floor_id))
    for label_id in labels:
        ids.update(a.id for a in reg.areas.get_areas_for_label(label_id))
    return ids


def _indirect(hass: HomeAssistant, areas: Iterable[str], floors: Iterable[str],
              labels: Iterable[str]) -> set[str]:
    """Entities an area, floor or label brings, before groups are taken out."""
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    found: set[str] = set()
    for area_id in _area_ids(hass, areas, floors, labels):
        # An entity with its own area belongs there; one without takes its device's.
        for entry in ent_reg.entities.get_entries_for_area_id(area_id):
            if _usable(entry, AREA_DOMAINS, primary_only=True):
                found.add(entry.entity_id)
        for device in dr.async_entries_for_area(dev_reg, area_id):
            for entry in ent_reg.entities.get_entries_for_device_id(device.id):
                if not entry.area_id and _usable(entry, AREA_DOMAINS, primary_only=True):
                    found.add(entry.entity_id)
    for label_id in labels:
        for entry in ent_reg.entities.get_entries_for_label(label_id):
            if _usable(entry, MANAGED_DOMAINS, primary_only=False):
                found.add(entry.entity_id)
        for device in dr.async_entries_for_label(dev_reg, label_id):
            for entry in ent_reg.entities.get_entries_for_device_id(device.id):
                if _usable(entry, MANAGED_DOMAINS, primary_only=True):
                    found.add(entry.entity_id)
    return found


def resolve(
    hass: HomeAssistant,
    *,
    picked: Iterable[str] = (),
    areas: Iterable[str] = (),
    floors: Iterable[str] = (),
    labels: Iterable[str] = (),
    as_one: Iterable[str] = (),
    enrolled: Collection[str] = (),
) -> Resolution:
    """What Layers would manage for this choice.

    ``enrolled`` is what it manages now: one of those without a state (its integration
    is reloading) is still that entity, and stays.
    """
    res = Resolution()
    picked = list(dict.fromkeys(picked))
    res.as_one = set(as_one)
    # What each group managed as one light holds, all the way down.
    under: dict[str, set[str]] = {}
    for unit in sorted(res.as_one):
        if hass.states.get(unit) is None and unit not in enrolled:
            res.no_state.append(unit)
            continue
        res.entities.add(unit)
        under[unit], _ = expand(hass, [unit], enrolled, whole=res.as_one - {unit})
        under[unit].discard(unit)
        if unit in picked:
            res.both.setdefault(unit, set()).add(unit)
    units = set(under)
    covered = set().union(*under.values()) if under else set()

    def clash(entity_ids: Iterable[str]) -> None:
        """Chosen next to the group that already holds them (a unit inside a unit too)."""
        for entity_id in entity_ids:
            for unit, members in under.items():
                if entity_id in members:
                    res.both.setdefault(unit, set()).add(entity_id)

    clash(units)
    for entity_id in picked:
        if entity_id in units:
            continue
        if hass.states.get(entity_id) is None:
            if entity_id in enrolled:
                res.entities.add(entity_id)
            else:
                res.no_state.append(entity_id)
        elif is_group(hass, entity_id):
            members, _ = expand(hass, [entity_id], enrolled, whole=units)
            members = {m for m in members if m in units or not is_group(hass, m)}
            if members:
                res.groups[entity_id] = members
                res.entities |= members
                clash(members - units)
            else:
                res.empty_groups.append(entity_id)
        else:
            res.entities.add(entity_id)
            clash([entity_id])
    for entity_id in _indirect(hass, areas, floors, labels):
        if entity_id in res.entities:
            continue
        if entity_id in covered:
            res.left_out_members.add(entity_id)
        elif hass.states.get(entity_id) is None:
            if entity_id in enrolled:
                res.entities.add(entity_id)
        elif is_group(hass, entity_id):
            res.left_out_groups.add(entity_id)
        else:
            res.entities.add(entity_id)
    return res


def waiting(hass: HomeAssistant, options: Mapping[str, Any]) -> set[str]:
    """What the saved areas, floors and labels bring now that isn't managed yet."""
    choice = choice_of(options)
    if not (choice[CONF_AREAS] or choice[CONF_FLOORS] or choice[CONF_LABELS]):
        return set()
    enrolled = set(options.get(CONF_ENTITIES, []))
    return resolve(hass, **choice, enrolled=enrolled).entities - enrolled


def area_of(hass: HomeAssistant, entity_id: str) -> str | None:
    """The entity's own area, or else its device's."""
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None:
        return None
    if entry.area_id:
        return entry.area_id
    if entry.device_id and (device := dr.async_get(hass).async_get(entry.device_id)):
        return device.area_id
    return None


def sources(hass: HomeAssistant, options: Mapping[str, Any]) -> dict[str, list[dict[str, str]]]:
    """Why each entity is in the choice: which area, floor, label or group brings it,
    or that it was picked by hand. An entity can come more than one way."""
    choice = choice_of(options)
    enrolled = set(options.get(CONF_ENTITIES, []))
    out: dict[str, list[dict[str, str]]] = {}

    def add(entity_ids: Iterable[str], kind: str, ref: str) -> None:
        for entity_id in entity_ids:
            out.setdefault(entity_id, []).append({"kind": kind, "id": ref})

    as_one = choice[CONF_AS_ONE]
    units = resolve(hass, as_one=as_one, enrolled=enrolled).entities
    for unit in units:
        add([unit], "as_one", unit)
    for entity_id in dict.fromkeys(choice[CONF_PICKED]):
        res = resolve(hass, picked=[entity_id], as_one=as_one, enrolled=enrolled)
        if entity_id in res.groups:
            add(res.groups[entity_id], "group", entity_id)
        else:
            add(res.entities - units, "picked", entity_id)
    for kind, key in (("area", CONF_AREAS), ("floor", CONF_FLOORS), ("label", CONF_LABELS)):
        for ref in choice[key]:
            found = resolve(hass, as_one=as_one, enrolled=enrolled, **{key: [ref]}).entities
            add(found - units, kind, ref)
    return out


def name_of(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    name = state.name if state is not None else None
    return f"{name} (`{entity_id}`)" if name and name != entity_id else f"`{entity_id}`"


def bullets(hass: HomeAssistant, entity_ids: Iterable[str], limit: int = LIST_LIMIT) -> str:
    """A Markdown list of names, for a page's description."""
    ids = sorted(entity_ids, key=lambda e: (name_of(hass, e).lower(), e))
    lines = [f"- {name_of(hass, e)}" for e in ids[:limit]]
    if len(ids) > limit:
        lines.append(f"- … and {len(ids) - limit} more")
    return "\n".join(lines)
