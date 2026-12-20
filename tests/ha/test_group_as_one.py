"""A group managed as one light (issue 2).

A Zigbee group that is only ever controlled as a whole is one light to its owner, and
one command to it is one multicast. Chosen under "Groups to manage as one light", the
group entity is the lamp: Layers commands it, never walks into it, and never manages
one of its lamps next to it, because then every command would arrive twice.

``light.six_pack`` stands for such a group: an ordinary light entity whose
``group_entities`` attribute lists lamp_b and lamp_c, as Home Assistant's MQTT
integration reports a Zigbee2MQTT group.
"""

from __future__ import annotations

from typing import Any

import pytest

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockUser

from custom_components.layers.const import (
    CONF_AREAS,
    CONF_AS_ONE,
    CONF_DEFAULT_POLICY,
    CONF_ENTITIES,
    CONF_PICKED,
    DOMAIN,
)
from custom_components.layers.membership import resolve, sources
from custom_components.layers.targets import expand

from .conftest import FakeLamp, settle, setup_layers

A, B, C = "light.lamp_a", "light.lamp_b", "light.lamp_c"
GROUP = "light.group_ab"      # a Home Assistant light group of a and b
SIX = "light.six_pack"        # a Zigbee-style group of b and c
OUTER = "light.outer"         # a group that holds SIX and lamp_a


class FakeGroupLight(FakeLamp):
    def __init__(self, object_id: str, extra: dict[str, Any]) -> None:
        super().__init__(object_id, on=False)
        self._attr_extra_state_attributes = dict(extra)


@pytest.fixture
def lamps(lamps: dict[str, FakeLamp]) -> dict[str, FakeLamp]:
    return {
        **lamps,
        "six": FakeGroupLight("six_pack", {"group_entities": [B, C]}),
        "outer": FakeGroupLight("outer", {"group_entities": [SIX, A]}),
    }


async def user_flow(hass: HomeAssistant, **choice: list[str]):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_DEFAULT_POLICY: "take_back", **choice}
    )
    if result["type"] is FlowResultType.FORM and result["step_id"] == "confirm":
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    return result


async def start(hass: HomeAssistant, entities: list[str], **extra: list[str]):
    entry = await setup_layers(hass, entities, extra=extra)
    engine = entry.runtime_data.engine
    engine._cancel("grace", "")  # noqa: SLF001
    return entry, engine


async def layers(hass: HomeAssistant, service: str, data: dict[str, Any]) -> dict[str, str]:
    result = await hass.services.async_call(
        DOMAIN, service, data, blocking=True, return_response=True
    )
    return result["entities"]


# =========================================================================== choosing


async def test_setup_takes_a_group_as_one_light(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    result = await user_flow(hass, **{CONF_AS_ONE: [SIX]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"][CONF_ENTITIES] == [SIX]
    assert result["options"][CONF_AS_ONE] == [SIX]
    assert result["options"][CONF_PICKED] == []
    await hass.async_block_till_done()


async def test_a_home_assistant_light_group_can_be_one_light_too(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    result = await user_flow(hass, **{CONF_AS_ONE: [GROUP], CONF_PICKED: [C]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"][CONF_ENTITIES] == [GROUP, C]
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("picked", "named"),
    [([B], f"{SIX} (with {B})"), ([SIX], SIX), ([GROUP], f"{SIX} (with {B})")],
    ids=["its_lamp", "the_group_itself", "a_group_that_shares_a_lamp"],
)
async def test_the_group_and_its_lamps_are_never_both_managed(
    hass: HomeAssistant, lights: dict[str, FakeLamp], picked: list[str], named: str
) -> None:
    result = await user_flow(hass, **{CONF_AS_ONE: [SIX], CONF_PICKED: picked})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_AS_ONE: "group_and_members"}
    assert result["description_placeholders"]["entities"] == named
    assert hass.config_entries.async_entries(DOMAIN) == []


async def test_one_light_inside_another_is_refused(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    result = await user_flow(hass, **{CONF_AS_ONE: [SIX, OUTER]})
    assert result["errors"] == {CONF_AS_ONE: "group_and_members"}
    assert result["description_placeholders"]["entities"] == f"{OUTER} (with {SIX})"


async def test_a_group_as_one_light_that_is_not_there(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    result = await user_flow(hass, **{CONF_AS_ONE: ["light.ghost"]})
    assert result["errors"] == {CONF_AS_ONE: "no_state"}


async def test_an_area_leaves_out_the_lamps_of_a_group_that_is_one_light(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    kitchen = ar.async_get(hass).async_create("Kitchen")
    registry = er.async_get(hass)
    for entity_id in (A, B, C, SIX):
        registry.async_update_entity(entity_id, area_id=kitchen.id)
    res = resolve(hass, areas=[kitchen.id], as_one=[SIX])
    assert res.entities == {A, SIX}
    assert res.left_out_members == {B, C}
    assert not res.both and not res.left_out_groups
    # Without the choice the group is left out and its lamps count on their own.
    res = resolve(hass, areas=[kitchen.id])
    assert res.entities == {A, B, C}
    assert res.left_out_groups == {SIX}


async def test_a_picked_group_stops_at_a_group_that_is_one_light(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    res = resolve(hass, picked=[OUTER], as_one=[SIX])
    assert res.entities == {A, SIX}
    assert res.groups == {OUTER: {A, SIX}}
    assert not res.both


async def test_options_swap_the_lamps_for_their_group(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    entry, _ = await start(hass, [B, C])
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "lamps"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {CONF_AS_ONE: [SIX]})
    assert result["step_id"] == "lamps_confirm"
    assert "Groups managed as one light" in result["description_placeholders"]["changes"]
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.runtime_data.engine.enrolled == {SIX}
    assert entry.options[CONF_AS_ONE] == [SIX]


async def test_the_panel_says_why_it_is_managed(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    kitchen = ar.async_get(hass).async_create("Kitchen")
    registry = er.async_get(hass)
    for entity_id in (A, B, SIX):
        registry.async_update_entity(entity_id, area_id=kitchen.id)
    options = {CONF_ENTITIES: [A, SIX], CONF_AREAS: [kitchen.id], CONF_AS_ONE: [SIX], CONF_PICKED: []}
    assert sources(hass, options) == {
        SIX: [{"kind": "as_one", "id": SIX}],
        A: [{"kind": "area", "id": kitchen.id}],
    }


# =========================================================================== commanding


async def test_expand_stops_at_a_group_that_is_one_light(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    assert expand(hass, [SIX]) == ({B, C}, {B, C})
    assert expand(hass, [SIX], whole={SIX}) == ({SIX}, set())
    assert expand(hass, [OUTER], whole={SIX}) == ({A, SIX}, {A, SIX})


async def test_a_layer_goes_to_the_group_in_one_command(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    await start(hass, [SIX], **{CONF_AS_ONE: [SIX], CONF_PICKED: []})
    result = await layers(hass, "set", {"entity_id": SIX, "layer": "tv", "priority": 50,
                                        "state": "on", "brightness": 40})
    assert result == {SIX: "queued"}
    await settle(hass)
    assert [(name, data.get("brightness")) for name, data, _ in lights["six"].calls] == [("turn_on", 40)]
    assert lights["b"].calls == [] and lights["c"].calls == []
    state = hass.states.get(SIX)
    assert (state.state, state.attributes["brightness"]) == ("on", 40)

    assert await layers(hass, "clear", {"entity_id": SIX, "layer": "tv"}) == {SIX: "queued"}
    await settle(hass)
    assert lights["six"].calls[-1][0] == "turn_off"      # back to how it was left: off
    assert len(lights["six"].calls) == 2
    assert lights["b"].calls == [] and lights["c"].calls == []


async def test_a_person_changing_the_group_takes_it_back(
    hass: HomeAssistant, lights: dict[str, FakeLamp], hass_admin_user: MockUser
) -> None:
    await start(hass, [SIX], **{CONF_AS_ONE: [SIX], CONF_PICKED: []})
    data = {"entity_id": SIX, "layer": "tv", "priority": 50, "state": "on", "brightness": 40}
    await layers(hass, "set", data)
    await settle(hass)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": SIX, "brightness": 200},
        blocking=True, context=Context(user_id=hass_admin_user.id),
    )
    await settle(hass)
    assert await layers(hass, "set", data) == {SIX: "skipped_tombstoned"}
    assert hass.states.get(SIX).attributes["brightness"] == 200


async def test_a_call_to_a_lamp_of_the_group_is_not_a_call_to_the_group(
    hass: HomeAssistant, lights: dict[str, FakeLamp], hass_admin_user: MockUser
) -> None:
    """Its lamps are not managed: only the group's own state speaks for it."""
    await start(hass, [SIX], **{CONF_AS_ONE: [SIX], CONF_PICKED: []})
    data = {"entity_id": SIX, "layer": "tv", "priority": 50, "state": "on", "brightness": 40}
    await layers(hass, "set", data)
    await settle(hass)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": C, "brightness": 200},
        blocking=True, context=Context(user_id=hass_admin_user.id),
    )
    await settle(hass)
    assert await layers(hass, "set", data) == {SIX: "unchanged"}
    assert len(lights["six"].calls) == 1
