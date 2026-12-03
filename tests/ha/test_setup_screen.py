"""The Lamps page: which entities an area, a floor, a label or a group brings (membership.py).

Lamps are the made-up ones from conftest.py, plus the switches and thermostats when a
test asks for them. A vendor-style room light is added for the "a group in an area is
left out" test.
"""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.helpers import label_registry as lr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.layers.const import (
    CONF_AREAS,
    CONF_ENTITIES,
    CONF_FLOORS,
    CONF_LABELS,
    CONF_PICKED,
    DOMAIN,
)
from custom_components.layers.membership import resolve

from .conftest import FakeLamp, FakeSwitch, FakeThermostat, setup_layers
from .test_config_services import FakeGroupLight, options_lamps, options_menu, user_flow

A, B, C, D = "light.lamp_a", "light.lamp_b", "light.lamp_c", "light.lamp_d"
ROOM = "light.room_x"
RELAY, PLUG = "switch.relay", "switch.plug"
ZONE_A = "climate.zone_a"


@pytest.fixture
def lamps(lamps: dict[str, FakeLamp]) -> dict[str, FakeLamp]:
    return {**lamps, "room": FakeGroupLight("room_x", {"entity_id": [A, C], "is_hue_group": True})}


def area(hass: HomeAssistant, name: str, *entity_ids: str, **kwargs: Any) -> str:
    created = ar.async_get(hass).async_create(name, **kwargs)
    for entity_id in entity_ids:
        er.async_get(hass).async_update_entity(entity_id, area_id=created.id)
    return created.id


def label(hass: HomeAssistant, name: str, *entity_ids: str) -> str:
    created = lr.async_get(hass).async_create(name)
    for entity_id in entity_ids:
        er.async_get(hass).async_update_entity(entity_id, labels={created.label_id})
    return created.label_id


def device_of(hass: HomeAssistant, *entity_ids: str) -> str:
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", entity_ids[0])}
    )
    for entity_id in entity_ids:
        er.async_get(hass).async_update_entity(entity_id, device_id=device.id)
    return device.id


# =========================================================================== areas and floors


async def test_an_area_brings_its_lights_and_not_its_switches(
    hass: HomeAssistant, lights: dict[str, FakeLamp], switches: dict[str, FakeSwitch]
) -> None:
    room = area(hass, "Living room", A, B, RELAY)
    area(hass, "Shed", D)
    res = resolve(hass, areas=[room])
    assert res.entities == {A, B}


async def test_a_lamp_takes_its_devices_area_unless_it_has_its_own(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    room, shed = area(hass, "Living room"), area(hass, "Shed")
    device = device_of(hass, A, B)
    dr.async_get(hass).async_update_device(device, area_id=room)
    er.async_get(hass).async_update_entity(B, area_id=shed)
    assert resolve(hass, areas=[room]).entities == {A}
    assert resolve(hass, areas=[shed]).entities == {B}


async def test_an_area_leaves_out_groups_and_hidden_disabled_or_config_lights(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    room = area(hass, "Living room", A, B, C, D, ROOM)
    reg = er.async_get(hass)
    reg.async_update_entity(B, hidden_by=er.RegistryEntryHider.USER)
    reg.async_update_entity(C, disabled_by=er.RegistryEntryDisabler.USER)
    reg.async_update_entity(D, entity_category=er.EntityCategory.CONFIG)
    await hass.async_block_till_done()
    res = resolve(hass, areas=[room])
    assert res.entities == {A}
    assert res.left_out_groups == {ROOM}


async def test_a_floor_brings_the_lights_of_its_areas(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    upstairs = fr.async_get(hass).async_create("Upstairs").floor_id
    area(hass, "Bedroom", A, floor_id=upstairs)
    area(hass, "Study", B, floor_id=upstairs)
    area(hass, "Kitchen", C)
    assert resolve(hass, floors=[upstairs]).entities == {A, B}


# =========================================================================== labels


async def test_a_label_brings_lights_switches_and_thermostats(
    hass: HomeAssistant, lights: dict[str, FakeLamp], switches: dict[str, FakeSwitch],
    thermostats: dict[str, FakeThermostat],
) -> None:
    mood = label(hass, "Layers", A, RELAY, ZONE_A)
    res = resolve(hass, labels=[mood])
    assert res.entities == {A, RELAY, ZONE_A}
    assert res.lamps == {A, RELAY}
    assert res.thermostats == {ZONE_A}


async def test_a_label_on_a_device_brings_its_entities(
    hass: HomeAssistant, lights: dict[str, FakeLamp], switches: dict[str, FakeSwitch]
) -> None:
    mood = label(hass, "Layers")
    device = device_of(hass, B, PLUG)
    dr.async_get(hass).async_update_device(device, labels={mood})
    assert resolve(hass, labels=[mood]).entities == {B, PLUG}


async def test_a_label_on_an_area_brings_only_its_lights(
    hass: HomeAssistant, lights: dict[str, FakeLamp], switches: dict[str, FakeSwitch]
) -> None:
    mood = label(hass, "Layers")
    room = area(hass, "Living room", A, RELAY)
    ar.async_get(hass).async_update(room, labels={mood})
    assert resolve(hass, labels=[mood]).entities == {A}


async def test_a_label_on_a_config_entity_is_deliberate(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    er.async_get(hass).async_update_entity(D, entity_category=er.EntityCategory.CONFIG)
    mood = label(hass, "Layers", D)
    assert resolve(hass, labels=[mood]).entities == {D}


# =========================================================================== the pages


async def test_setup_by_area_saves_the_area_and_the_lamps(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    room = area(hass, "Living room", A, B)
    result = await user_flow(hass, [C], **{CONF_AREAS: [room]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"][CONF_ENTITIES] == [A, B, C]
    assert result["options"][CONF_AREAS] == [room]
    assert result["options"][CONF_PICKED] == [C]
    await hass.async_block_till_done()


async def test_a_lamp_added_to_an_area_later_waits_until_the_page_is_saved(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    room = area(hass, "Living room", A)
    entry = await setup_layers(hass, [A], extra={CONF_AREAS: [room], CONF_PICKED: []})
    er.async_get(hass).async_update_entity(B, area_id=room)
    await hass.async_block_till_done()
    assert entry.runtime_data.engine.enrolled == {A}       # nothing joins by itself

    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert "**1 not managed yet**" in menu["description_placeholders"]["summary"]
    page = await hass.config_entries.options.async_configure(menu["flow_id"], {"next_step_id": "lamps"})
    assert f"`{B}`" in page["description_placeholders"]["waiting"]
    result = await hass.config_entries.options.async_configure(page["flow_id"], {CONF_AREAS: [room]})
    assert result["step_id"] == "lamps_confirm"
    assert "**Starts managing (1):**" in result["description_placeholders"]["changes"]
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.runtime_data.engine.enrolled == {A, B}


async def test_a_lamp_that_left_its_area_holding_a_layer_cannot_be_dropped(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    room, shed = area(hass, "Living room", A, B), area(hass, "Shed")
    entry = await setup_layers(hass, [A, B], extra={CONF_AREAS: [room], CONF_PICKED: []})
    await hass.services.async_call(DOMAIN, "set", {"entity_id": B, "layer": "tv", "priority": 40,
                                                   "state": "off"}, blocking=True)
    er.async_get(hass).async_update_entity(B, area_id=shed)
    await hass.async_block_till_done()
    result = await options_lamps(hass, entry, [], **{CONF_AREAS: [room]})
    assert result["errors"] == {"base": "holds_layers"}
    assert result["description_placeholders"]["entities"] == B


async def test_an_entry_from_before_the_lamps_page_counts_as_picked_by_hand(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    entry = await setup_layers(hass, [A, B])      # no `picked`, no areas: an older entry
    page = await options_menu(hass, entry, "lamps")
    suggested = {str(key): key.description["suggested_value"]
                 for key in page["data_schema"].schema
                 if key.description and "suggested_value" in key.description}
    assert suggested[CONF_PICKED] == [A, B]
    assert suggested[CONF_AREAS] == [] and suggested[CONF_FLOORS] == [] and suggested[CONF_LABELS] == []


async def test_a_rename_in_an_older_entry_adds_no_empty_picked_list(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    entry = await setup_layers(hass, [A, B])
    er.async_get(hass).async_update_entity(A, new_entity_id="light.lamp_a2")
    await hass.async_block_till_done()
    assert CONF_PICKED not in entry.options
    assert entry.options[CONF_ENTITIES] == ["light.lamp_a2", B]


async def test_a_rename_follows_into_picked(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    entry = await setup_layers(hass, [A, B], extra={CONF_PICKED: [A, B]})
    er.async_get(hass).async_update_entity(A, new_entity_id="light.lamp_a2")
    await hass.async_block_till_done()
    assert entry.options[CONF_PICKED] == ["light.lamp_a2", B]


async def test_the_thermostat_page_shows_once_a_thermostat_is_managed(
    hass: HomeAssistant, lights: dict[str, FakeLamp], thermostats: dict[str, FakeThermostat]
) -> None:
    entry = await setup_layers(hass, [A])
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert menu["menu_options"] == ["lamps", "manual"]
    hass.config_entries.options.async_abort(menu["flow_id"])

    result = await options_lamps(hass, entry, [A, ZONE_A])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert menu["menu_options"] == ["lamps", "manual", "climate"]
    page = await hass.config_entries.options.async_configure(menu["flow_id"], {"next_step_id": "climate"})
    result = await hass.config_entries.options.async_configure(
        page["flow_id"], {"climate_manual_priority": 70, "climate_manual_timeout": 60,
                          "climate_report_window": 30},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["climate_manual_priority"] == 70
    assert entry.runtime_data.engine.climate.manual_priority == 70


async def test_the_menu_says_when_apply_is_off(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    entry = await setup_layers(hass, [A, B], apply=False)
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    summary = menu["description_placeholders"]["summary"]
    assert "Layers manages **2** lamp(s) and switch(es)." in summary
    assert "**Apply is off:**" in summary
