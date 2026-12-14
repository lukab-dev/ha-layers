"""The signal, flash and nightlight blueprints, run as real automations against real Layers.

The fake lamps: a is on at 102, b is on at 200, c is off.
"""

from __future__ import annotations

import asyncio
import hashlib
import shutil
from datetime import timedelta
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.layers.const import DOMAIN

from .conftest import FakeLamp, settle, setup_layers

BLUEPRINTS = Path(__file__).parents[2] / "blueprints" / "automation" / "layers"


async def _automation(hass: HomeAssistant, name: str, inputs: dict[str, Any]) -> None:
    dest = Path(hass.config.path(f"blueprints/automation/layers/{name}.yaml"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(BLUEPRINTS / f"{name}.yaml", dest)
    await setup_layers(hass, ["light.lamp_a", "light.lamp_b", "light.lamp_c"])
    assert await async_setup_component(hass, "automation", {"automation": {
        "id": name,
        "alias": name,
        "use_blueprint": {"path": f"layers/{name}.yaml", "input": inputs},
    }})
    await hass.async_block_till_done()
    assert hass.states.get(f"automation.{name}").state == "on"


async def _after(hass: HomeAssistant, seconds: float) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await settle(hass)


async def _layers(hass: HomeAssistant, entity_id: str) -> list[str]:
    result = await hass.services.async_call(DOMAIN, "get", {"entity_id": entity_id},
                                            blocking=True, return_response=True)
    return [layer["id"] for layer in result["entities"][entity_id]["layers"]]


# --- signal ---------------------------------------------------------------------------

async def test_a_signal_shows_while_the_state_holds_and_then_gives_the_lamps_back(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    hass.states.async_set("sensor.washer", "running")
    await _automation(hass, "signal", {
        "entity": "sensor.washer", "state": "finished",
        "lights": ["light.lamp_a", "light.lamp_c"], "fade": 0,
    })
    hass.states.async_set("sensor.washer", "finished")
    await settle(hass)
    a, c = hass.states.get("light.lamp_a"), hass.states.get("light.lamp_c")
    assert a.state == "on" and a.attributes["brightness"] == 255
    assert c.state == "on"                                   # a signal lights a dark lamp
    assert "signal" in await _layers(hass, "light.lamp_c")

    hass.states.async_set("sensor.washer", "unavailable")    # a dropout is not the end
    await settle(hass)
    assert "signal" in await _layers(hass, "light.lamp_c")

    hass.states.async_set("sensor.washer", "idle")
    await settle(hass)
    a = hass.states.get("light.lamp_a")
    assert a.state == "on" and a.attributes["brightness"] == 102
    assert hass.states.get("light.lamp_c").state == "off"
    assert not await _layers(hass, "light.lamp_a")


# --- flash ----------------------------------------------------------------------------

async def test_a_flash_shows_for_its_time_and_then_gives_the_lamps_back(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    hass.states.async_set("binary_sensor.bell", "off")
    await _automation(hass, "flash", {
        "show_on": [{"trigger": "state", "entity_id": "binary_sensor.bell", "to": "on"}],
        "lights": ["light.lamp_a", "light.lamp_c"], "duration": 2, "fade": 0,
    })
    assert lights["a"].calls == []                           # setting it up flashes nothing
    hass.states.async_set("binary_sensor.bell", "on")
    # Not settle(): it waits for the running automation, and so for the flash to end.
    await asyncio.sleep(0.5)
    assert hass.states.get("light.lamp_a").attributes["brightness"] == 255
    assert hass.states.get("light.lamp_c").state == "on"
    assert "flash" in await _layers(hass, "light.lamp_a")

    await _after(hass, 3)
    a = hass.states.get("light.lamp_a")
    assert a.state == "on" and a.attributes["brightness"] == 102
    assert hass.states.get("light.lamp_c").state == "off"
    assert not await _layers(hass, "light.lamp_a")


# --- nightlight -----------------------------------------------------------------------

def _window(hours_from_now: int) -> dict[str, str]:
    start = dt_util.now() + timedelta(hours=hours_from_now)
    return {"night_from": start.strftime("%H:%M:%S"),
            "night_until": (start + timedelta(hours=3)).strftime("%H:%M:%S")}


async def test_motion_at_night_lights_only_the_dark_lamps_and_gives_them_back(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    hass.states.async_set("binary_sensor.motion", "off")
    await _automation(hass, "motion_nightlight", {
        "sensors": ["binary_sensor.motion"],
        "lights": ["light.lamp_a", "light.lamp_c"], **_window(-1),
        "fade_in": 0, "fade_out": 0,
    })
    hass.states.async_set("binary_sensor.motion", "on")
    await settle(hass)
    c = hass.states.get("light.lamp_c")
    assert c.state == "on" and c.attributes["brightness"] == 26          # 10 %
    assert hass.states.get("light.lamp_a").attributes["brightness"] == 102   # lit: left alone
    assert not await _layers(hass, "light.lamp_a")

    hass.states.async_set("binary_sensor.motion", "off")
    await _after(hass, 60)
    assert hass.states.get("light.lamp_c").state == "on"     # not yet: 2 min first
    await _after(hass, 121)
    assert hass.states.get("light.lamp_c").state == "off"
    assert not await _layers(hass, "light.lamp_c")


async def test_motion_by_day_does_nothing(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    hass.states.async_set("binary_sensor.motion", "off")
    await _automation(hass, "motion_nightlight", {
        "sensors": ["binary_sensor.motion"], "lights": ["light.lamp_c"], **_window(2),
    })
    hass.states.async_set("binary_sensor.motion", "on")
    await settle(hass)
    assert hass.states.get("light.lamp_c").state == "off"
    assert lights["c"].calls == []


# --- blink ----------------------------------------------------------------------------

async def test_a_blink_runs_its_count_and_then_gives_the_lamps_back(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    hass.states.async_set("binary_sensor.alarm", "off")
    await _automation(hass, "blink", {
        "show_on": [{"trigger": "state", "entity_id": "binary_sensor.alarm", "to": "on"}],
        "lights": ["light.lamp_a", "light.lamp_c"], "blinks": 2, "interval": 0.5,
    })
    hass.states.async_set("binary_sensor.alarm", "on")
    await asyncio.sleep(0.25)                                # inside the first "on" half
    assert hass.states.get("light.lamp_a").attributes["brightness"] == 255
    assert hass.states.get("light.lamp_c").state == "on"
    for _ in range(6):                                       # the delays run on fired time
        await _after(hass, 1)
    a = hass.states.get("light.lamp_a")
    assert a.state == "on" and a.attributes["brightness"] == 102
    assert hass.states.get("light.lamp_c").state == "off"
    assert not await _layers(hass, "light.lamp_a")
    ons = [c for c in lights["c"].calls if c[0] == "turn_on"]
    assert len(ons) == 2                                     # two blinks, on a lamp that was off


# --- what every blueprint shares: its own layer id, a priority level ------------------

async def _priorities(hass: HomeAssistant, entity_id: str) -> dict[str, int]:
    result = await hass.services.async_call(DOMAIN, "get", {"entity_id": entity_id},
                                            blocking=True, return_response=True)
    return {layer["id"]: layer["priority"]
            for layer in result["entities"][entity_id]["layers"]}


async def test_two_copies_of_a_blueprint_keep_their_layers_apart(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    """With the layer id left empty each automation uses its own id, so one copy ending
    does not clear the other's signal. The default level, alert, lands at 80 and up."""
    dest = Path(hass.config.path("blueprints/automation/layers/signal.yaml"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(BLUEPRINTS / "signal.yaml", dest)
    hass.states.async_set("sensor.washer", "running")
    hass.states.async_set("binary_sensor.window", "off")
    await setup_layers(hass, ["light.lamp_a", "light.lamp_b", "light.lamp_c"])
    assert await async_setup_component(hass, "automation", {"automation": [
        {"id": "washer_done", "alias": "Washer done", "use_blueprint": {
            "path": "layers/signal.yaml",
            "input": {"entity": "sensor.washer", "state": "finished",
                      "lights": ["light.lamp_c"], "fade": 0}}},
        {"id": "window_open", "alias": "Window open", "use_blueprint": {
            "path": "layers/signal.yaml",
            "input": {"entity": "binary_sensor.window", "lights": ["light.lamp_c"],
                      "color": [0, 0, 255], "priority": "42", "fade": 0}}},
    ]})
    await hass.async_block_till_done()

    hass.states.async_set("sensor.washer", "finished")
    hass.states.async_set("binary_sensor.window", "on")
    await settle(hass)
    layers = await _priorities(hass, "light.lamp_c")
    assert layers["window_open"] == 42                       # a typed number is kept
    assert 80 <= layers["washer_done"] <= 99                 # the default level: alert
    red, _, blue = hass.states.get("light.lamp_c").attributes["rgb_color"]
    assert red > blue                                        # the washer's orange is on top

    hass.states.async_set("sensor.washer", "idle")
    await settle(hass)
    assert list(await _priorities(hass, "light.lamp_c")) == ["window_open"]
    red, _, blue = hass.states.get("light.lamp_c").attributes["rgb_color"]
    assert blue > red                                        # the window's blue is left


async def test_a_long_automation_id_is_shortened_to_a_valid_layer_id(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    """HA makes the automation's id from its name, and a layer id is at most 32
    characters. A longer one is cut to 23 plus 8 of its hash, so the signal still
    shows and still ends (seen on a real HA: every call failed before)."""
    dest = Path(hass.config.path("blueprints/automation/layers/signal.yaml"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(BLUEPRINTS / "signal.yaml", dest)
    hass.states.async_set("binary_sensor.door", "off")
    await setup_layers(hass, ["light.lamp_a", "light.lamp_b", "light.lamp_c"])
    alias = "Hallway door left open at night"
    own_id = "hallway_door_left_open_at_night"
    long_alias = alias + " please"
    long_id = own_id + "_please"
    assert len(own_id) <= 32 < len(long_id)
    assert await async_setup_component(hass, "automation", {"automation": [
        {"id": "short", "alias": alias, "use_blueprint": {
            "path": "layers/signal.yaml",
            "input": {"entity": "binary_sensor.door", "state": "on",
                      "lights": ["light.lamp_b"], "fade": 0}}},
        {"id": "long", "alias": long_alias, "use_blueprint": {
            "path": "layers/signal.yaml",
            "input": {"entity": "binary_sensor.door", "state": "on",
                      "lights": ["light.lamp_c"], "fade": 0}}},
    ]})
    await hass.async_block_till_done()
    assert hass.states.get(f"automation.{long_id}") is not None

    hass.states.async_set("binary_sensor.door", "on")
    await settle(hass)
    shortened = long_id[:23] + "_" + hashlib.md5(long_id.encode()).hexdigest()[:8]
    assert len(shortened) == 32
    assert await _layers(hass, "light.lamp_b") == [own_id]      # 32 or less: as it is
    assert await _layers(hass, "light.lamp_c") == [shortened]

    hass.states.async_set("binary_sensor.door", "off")
    await settle(hass)
    assert await _layers(hass, "light.lamp_b") == []
    assert await _layers(hass, "light.lamp_c") == []
