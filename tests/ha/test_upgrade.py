"""Upgrading from the last stable release (0.2.0) keeps what it stored.

``fixtures/upgrade_from_0_2_0.json`` was written by 0.2.0 itself (its own engine and
test harness, Home Assistant 2026.9.3): six lamps and switches with every option list
filled, layers of each kind (a timed hold with an owner, a follow layer with a manual
timeout, an ``until`` hold with ``resume_after_manual`` set through a group, a night
colour, switches on and off), a person's dimmer change under a layer, then an unload,
which writes ``.storage/layers.state``. ``get`` is what 0.2.0's ``layers.get`` answered
just before.

The tests load that store and that config entry into this release, at the moment 0.2.0
wrote them (so nothing has expired), and check that nothing was lost or changed.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.layers.const import CONF_ENTITIES, CONF_PICKED, DOMAIN
from custom_components.layers.websocket import overview

from .conftest import FakeLamp, FakeSwitch, settle
from .test_config_services import options_lamps, options_menu

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "upgrade_from_0_2_0.json").read_text())
OLD_STORE: dict[str, Any] = FIXTURE["store"]
OLD_OPTIONS: dict[str, Any] = FIXTURE["options"]
OLD_GET: dict[str, Any] = FIXTURE["get"]
ENTITIES: list[str] = OLD_OPTIONS[CONF_ENTITIES]

# Fields 0.2.0's layers.get gave per layer; a newer release may add more, never drop these.
pytestmark = pytest.mark.freeze_time(tick=True)   # settle() sleeps for real

LAYER_FIELDS = ("id", "priority", "mode", "requested", "command", "expires_at", "owner",
                "resume_after_manual", "on_expire", "source", "manual", "manual_until",
                "manual_timeout")


def _written_at() -> datetime:
    """The newest timestamp in the store: when 0.2.0 wrote it."""
    stamps: list[float] = []

    def walk(node: Any, key: str = "") -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, k)
        elif isinstance(node, list):
            for v in node:
                walk(v, key)
        elif isinstance(node, float) and key in {"at", "set_at", "base_at", "last_layers_change"}:
            stamps.append(node)

    walk(OLD_STORE["data"])
    return datetime.fromtimestamp(max(stamps), timezone.utc)


@pytest.fixture
async def upgraded(
    hass: HomeAssistant,
    lights: dict[str, FakeLamp],
    switches: dict[str, FakeSwitch],
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> MockConfigEntry:
    freezer.move_to(_written_at())
    # The lamps are where 0.2.0 left them: a restart does not change a lamp.
    fakes = {f"light.{lamp.unique_id}": lamp for lamp in lights.values()}
    fakes |= {f"switch.{plug.unique_id}": plug for plug in switches.values()}
    for entity_id, record in OLD_STORE["data"]["entities"].items():
        seen, fake = record["observed"], fakes[entity_id]
        attrs: dict[str, Any] = {"is_on": seen["state"] == "on"}
        if entity_id.startswith("light."):
            attrs["brightness"] = seen["brightness"]
            if seen["color_mode"]:
                attrs["color_mode"] = seen["color_mode"]
            if seen["color_mode"] == "color_temp":
                attrs["color_temp_kelvin"] = seen["kelvin"]
            elif seen["color_mode"] == "xy":
                attrs["xy_color"] = tuple(seen["xy"])
        fake.push(**attrs)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.circadian", "on", {"brightness": 150, "color_temp_kelvin": 3000})
    hass_storage["layers.state"] = json.loads(json.dumps(OLD_STORE))
    version, minor = FIXTURE["entry_version"]
    entry = MockConfigEntry(domain=DOMAIN, title="Layers", data={}, options=dict(OLD_OPTIONS),
                            version=version, minor_version=minor)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entry.runtime_data.engine._end_grace()  # noqa: SLF001 — as setup_layers does
    await settle(hass)
    return entry


async def _get(hass: HomeAssistant) -> dict[str, Any]:
    return await hass.services.async_call(
        DOMAIN, "get", {"entity_id": ENTITIES}, blocking=True, return_response=True
    )


def _layers(answer: dict[str, Any], entity_id: str) -> dict[str, dict[str, Any]]:
    return {layer["id"]: {k: layer.get(k) for k in LAYER_FIELDS}
            for layer in answer["entities"][entity_id]["layers"]}


async def test_it_sets_up_and_keeps_apply(hass: HomeAssistant, upgraded: MockConfigEntry) -> None:
    assert upgraded.state.value == "loaded"
    engine = upgraded.runtime_data.engine
    assert engine.apply is True
    assert sorted(engine.records) == sorted(ENTITIES)
    assert hass.states.get("sensor.layers_status").state == "ok"


async def test_every_layer_comes_back_as_it_was(hass: HomeAssistant, upgraded: MockConfigEntry) -> None:
    now = await _get(hass)
    assert OLD_GET["apply"] is True and now["apply"] is True
    for entity_id in ENTITIES:
        assert _layers(now, entity_id) == _layers(OLD_GET, entity_id), entity_id
        assert now["entities"][entity_id]["active"] == OLD_GET["entities"][entity_id]["active"]


async def test_the_options_are_kept_and_the_lamps_page_shows_them_as_picked(
    hass: HomeAssistant, upgraded: MockConfigEntry
) -> None:
    for key, value in OLD_OPTIONS.items():
        assert upgraded.options[key] == value, key
    data = overview(hass)
    for entity_id in ENTITIES:
        assert data["entities"][entity_id]["via"] == [{"kind": "picked", "id": entity_id}]

    page = await options_menu(hass, upgraded, "lamps")
    assert page["type"] is FlowResultType.FORM and page["step_id"] == "lamps"
    hass.config_entries.options.async_abort(page["flow_id"])

    # Saving the Lamps page unchanged changes nothing that 0.2.0 wrote.
    result = await options_lamps(hass, upgraded, ENTITIES)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await settle(hass)
    for key, value in OLD_OPTIONS.items():
        assert sorted(upgraded.options[key]) == sorted(value) if isinstance(value, list) \
            else upgraded.options[key] == value, key
    assert sorted(upgraded.options[CONF_PICKED]) == sorted(ENTITIES)
    now = await _get(hass)
    for entity_id in ENTITIES:
        assert _layers(now, entity_id) == _layers(OLD_GET, entity_id), entity_id


async def test_a_second_restart_reads_what_this_release_wrote(
    hass: HomeAssistant, upgraded: MockConfigEntry, hass_storage: dict[str, Any]
) -> None:
    assert await hass.config_entries.async_unload(upgraded.entry_id)
    await hass.async_block_till_done()
    written = hass_storage["layers.state"]
    assert written["version"] == OLD_STORE["version"]
    assert sorted(written["data"]["entities"]) == sorted(OLD_STORE["data"]["entities"])

    assert await hass.config_entries.async_setup(upgraded.entry_id)
    await settle(hass)
    now = await _get(hass)
    for entity_id in ENTITIES:
        assert _layers(now, entity_id) == _layers(OLD_GET, entity_id), entity_id


async def test_each_lamp_gets_its_stack_sensor(hass: HomeAssistant, upgraded: MockConfigEntry) -> None:
    for entity_id in ENTITIES:
        sensor = f"sensor.layers_{entity_id.split('.', 1)[1]}"
        state = hass.states.get(sensor)
        assert state is not None, sensor
        assert state.state == (OLD_GET["entities"][entity_id]["active"] or "base"), sensor
