"""The panel's websocket commands (websocket.py) and its registration (__init__.py)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import homeassistant.util.dt as dt_util
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.helpers import label_registry as lr
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.layers import PANEL_FILE, PANEL_URL_PATH, _async_register_panel
from custom_components.layers.const import CONF_AREAS, CONF_LABELS, CONF_PICKED, DOMAIN
from custom_components.layers.websocket import overview

from .conftest import FakeLamp, FakeSwitch, setup_layers
from .test_config_services import options_lamps

A, B, C, D = "light.lamp_a", "light.lamp_b", "light.lamp_c", "light.lamp_d"
RELAY = "switch.relay"


def area(hass: HomeAssistant, name: str, *entity_ids: str, **kwargs) -> str:
    created = ar.async_get(hass).async_create(name, **kwargs)
    for entity_id in entity_ids:
        er.async_get(hass).async_update_entity(entity_id, area_id=created.id)
    return created.id


async def put_layer(hass: HomeAssistant, entity_id: str, layer: str, priority: int, **extra) -> None:
    await hass.services.async_call(DOMAIN, "set", {"entity_id": entity_id, "layer": layer,
                                                   "priority": priority, "state": "on", **extra},
                                   blocking=True)
    await hass.async_block_till_done()


# =========================================================================== overview


async def test_overview_groups_lamps_by_area_in_floor_order(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    up = fr.async_get(hass).async_create("Upstairs", level=1).floor_id
    down = fr.async_get(hass).async_create("Ground", level=0).floor_id
    kitchen = area(hass, "Kitchen", A, floor_id=down)
    bedroom = area(hass, "Bedroom", B, floor_id=up)
    await setup_layers(hass, [A, B, C])
    data = overview(hass)
    assert data["loaded"] is True
    assert [a["id"] for a in data["areas"]] == [bedroom, kitchen]     # the upper floor first
    assert data["areas"][0]["floor"] == "Upstairs"
    assert data["entities"][A]["area"] == kitchen
    assert data["entities"][C]["area"] is None
    assert data["entities"][A]["name"] == hass.states.get(A).name
    assert data["counts"] == {"lamps": 3, "thermostats": 0, "layered": 0, "waiting": 0}


async def test_overview_says_why_each_lamp_is_managed(
    hass: HomeAssistant, lights: dict[str, FakeLamp], switches: dict[str, FakeSwitch]
) -> None:
    room = area(hass, "Living room", A, B)
    mood = lr.async_get(hass).async_create("Layers").label_id
    er.async_get(hass).async_update_entity(RELAY, labels={mood})
    entry = await setup_layers(hass, [A, B, C, RELAY], extra={
        CONF_AREAS: [room], CONF_LABELS: [mood], CONF_PICKED: [C, A]})
    data = overview(hass)
    assert data["entities"][A]["via"] == [{"kind": "picked", "id": A}, {"kind": "area", "id": room}]
    assert data["entities"][B]["via"] == [{"kind": "area", "id": room}]
    assert data["entities"][RELAY]["via"] == [{"kind": "label", "id": mood}]
    assert data["choice"]["areas"] == [{"id": room, "name": "Living room"}]
    assert data["choice"]["labels"] == [{"id": mood, "name": "Layers"}]
    assert entry.options[CONF_PICKED] == [C, A]


async def test_an_older_entry_shows_every_lamp_as_picked_by_hand(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    await setup_layers(hass, [A, B])
    data = overview(hass)
    assert data["entities"][A]["via"] == [{"kind": "picked", "id": A}]


async def test_overview_lists_waiting_lamps_in_their_area(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    room = area(hass, "Living room", A)
    await setup_layers(hass, [A], extra={CONF_AREAS: [room], CONF_PICKED: []})
    er.async_get(hass).async_update_entity(B, area_id=room)
    data = overview(hass)
    assert set(data["waiting"]) == {B}
    assert data["waiting"][B]["area"] == room
    assert data["waiting"][B]["via"] == [{"kind": "area", "id": room}]
    assert data["counts"]["waiting"] == 1
    assert [a["id"] for a in data["areas"]] == [room]


async def test_overview_shows_the_stack_and_the_layers_in_use(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    await setup_layers(hass, [A, B])
    await put_layer(hass, A, "evening", 20, owner="automation.evening")
    await put_layer(hass, A, "movie", 60, ttl=3600)
    await put_layer(hass, B, "evening", 25)
    data = overview(hass)
    lamp = data["entities"][A]
    assert lamp["active"] == "movie"
    assert [layer["id"] for layer in lamp["layers"]] == ["evening", "movie"]   # bottom first
    assert lamp["layers"][1]["expires_at"] is not None
    assert data["layers"] == [
        {"id": "movie", "priorities": [60], "entities": [A], "owners": [], "strengths": ["soft"],
         "active_on": [A]},
        {"id": "evening", "priorities": [20, 25], "entities": [A, B],
         "owners": ["automation.evening"], "strengths": ["soft"], "active_on": [B]},
    ]
    assert data["counts"]["layered"] == 2
    assert data["levels"]["activity"] == [60, 79]


async def test_overview_without_layers_loaded(hass: HomeAssistant) -> None:
    assert overview(hass) == {"loaded": False}


# =========================================================================== websocket


async def test_overview_over_the_websocket(
    hass: HomeAssistant, hass_ws_client, lights: dict[str, FakeLamp]
) -> None:
    await setup_layers(hass, [A], apply=False)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "layers/overview"})
    msg = await client.receive_json()
    assert msg["success"] is True
    assert msg["result"]["apply"] is False
    assert msg["result"]["status"] == "shadow"
    assert set(msg["result"]["entities"]) == {A}


async def test_only_admins_can_read_it(
    hass: HomeAssistant, hass_ws_client, hass_read_only_access_token: str,
    lights: dict[str, FakeLamp],
) -> None:
    await setup_layers(hass, [A])
    client = await hass_ws_client(hass, hass_read_only_access_token)
    for kind in ("layers/overview", "layers/subscribe"):
        await client.send_json_auto_id({"type": kind})
        msg = await client.receive_json()
        assert msg["success"] is False
        assert msg["error"]["code"] == "unauthorized"


async def test_subscribe_sends_now_and_after_each_change(
    hass: HomeAssistant, hass_ws_client, lights: dict[str, FakeLamp]
) -> None:
    await setup_layers(hass, [A, B])
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "layers/subscribe"})
    assert (await client.receive_json())["success"] is True
    first = await client.receive_json()
    assert first["type"] == "event"
    assert first["event"]["entities"][A]["layers"] == []

    await put_layer(hass, A, "movie", 60)
    await put_layer(hass, B, "movie", 60)                  # two changes, one message
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done()
    update = await client.receive_json()
    assert update["event"]["entities"][A]["active"] == "movie"
    assert update["event"]["entities"][B]["active"] == "movie"

    await client.send_json_auto_id({"type": "layers/overview"})    # nothing else was queued
    assert (await client.receive_json())["type"] == "result"


async def test_subscribe_follows_a_save_of_the_lamps_page(
    hass: HomeAssistant, hass_ws_client, lights: dict[str, FakeLamp]
) -> None:
    entry = await setup_layers(hass, [A])
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "layers/subscribe"})
    await client.receive_json()
    await client.receive_json()
    result = await options_lamps(hass, entry, [A, B])
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done()
    update = await client.receive_json()
    assert set(update["event"]["entities"]) == {A, B}


async def test_unsubscribing_stops_the_messages(
    hass: HomeAssistant, hass_ws_client, lights: dict[str, FakeLamp]
) -> None:
    await setup_layers(hass, [A])
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "layers/subscribe"})
    sub = await client.receive_json()
    await client.receive_json()
    await client.send_json_auto_id({"type": "unsubscribe_events", "subscription": sub["id"]})
    assert (await client.receive_json())["success"] is True
    await put_layer(hass, A, "movie", 60)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done()
    await client.send_json_auto_id({"type": "layers/overview"})
    assert (await client.receive_json())["type"] == "result"


# =========================================================================== the panel


async def test_no_panel_without_the_frontend(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    with patch("homeassistant.components.panel_custom.async_register_panel") as register:
        await setup_layers(hass, [A])
    register.assert_not_called()


async def test_the_panel_is_for_admins_and_its_file_is_there(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "http", {})
    hass.config.components.add("frontend")
    with (patch("homeassistant.components.panel_custom.async_register_panel",
                new=AsyncMock()) as register,
          patch.object(hass.http, "async_register_static_paths", new=AsyncMock()) as static):
        await _async_register_panel(hass)
        await _async_register_panel(hass)       # a reload: registered once
    assert static.await_count == 1
    assert register.await_count == 1
    path = static.await_args.args[0][0]
    assert Path(path.path, PANEL_FILE).is_file()
    kwargs = register.await_args.kwargs
    assert kwargs["frontend_url_path"] == PANEL_URL_PATH
    assert kwargs["webcomponent_name"] == "layers-panel"
    assert kwargs["require_admin"] is True
    assert kwargs["module_url"].startswith(f"{path.url_path}/{PANEL_FILE}?v=")


async def test_the_panel_stays_through_a_reload_and_goes_with_layers(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    assert await async_setup_component(hass, "http", {})
    hass.config.components.add("frontend")
    with (patch("homeassistant.components.panel_custom.async_register_panel",
                new=AsyncMock()) as register,
          patch.object(hass.http, "async_register_static_paths", new=AsyncMock()),
          patch("homeassistant.components.frontend.async_remove_panel") as remove):
        entry = await setup_layers(hass, [A])
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert register.await_count == 1
        remove.assert_not_called()
        assert overview(hass)["loaded"] is True
        assert await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
    remove.assert_called_once_with(hass, PANEL_URL_PATH, warn_if_unknown=False)
