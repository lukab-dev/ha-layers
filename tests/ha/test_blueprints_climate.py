"""The window and nobody-home blueprints, run as real automations against real Layers.

The fake thermostats: zone_a in heat at 21, zone_b off. The fake lamps: a is on at 102.
"""

from __future__ import annotations

import shutil
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .conftest import FakeLamp, FakeThermostat, settle, setup_layers
from .test_climate import LIVING, OFFICE, advance, start

BLUEPRINTS = Path(__file__).parents[2] / "blueprints" / "automation" / "layers"


async def _automation(hass: HomeAssistant, name: str, inputs: dict[str, Any]) -> None:
    dest = Path(hass.config.path(f"blueprints/automation/layers/{name}.yaml"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(BLUEPRINTS / f"{name}.yaml", dest)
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


async def test_an_open_window_holds_the_heating_off_and_closing_it_gives_it_back(
    hass: HomeAssistant, thermostats: dict[str, FakeThermostat]
) -> None:
    entry = await setup_layers(hass, [LIVING, OFFICE], extra={"climate_report_window": 1.0})
    await entry.runtime_data.engine.async_set_apply_climate(True)
    await settle(hass)
    hass.states.async_set("binary_sensor.window", "off")
    await _automation(hass, "window_heating", {
        "sensors": ["binary_sensor.window"], "thermostats": [LIVING],
    })
    hass.states.async_set("binary_sensor.window", "on")
    await _after(hass, 10)
    assert hass.states.get(LIVING).state == "heat"           # not yet: 30 s first
    await _after(hass, 31)
    assert hass.states.get(LIVING).state == "off"

    hass.states.async_set("binary_sensor.window", "unavailable")   # a dropout is not closed
    await _after(hass, 40)
    assert hass.states.get(LIVING).state == "off"

    hass.states.async_set("binary_sensor.window", "off")
    await _after(hass, 31)
    living = hass.states.get(LIVING)
    assert living.state == "heat" and living.attributes["temperature"] == 21


@pytest.mark.freeze_time(tick=True)
async def test_nobody_home_lowers_the_heating_and_holds_the_lights_off(
    hass: HomeAssistant, freezer: Any, thermostats: dict[str, FakeThermostat],
    lights: dict[str, FakeLamp],
) -> None:
    await start(hass, freezer, [LIVING, "light.lamp_a"])
    hass.states.async_set("zone.home", "1")
    await _automation(hass, "away", {
        "lights": ["light.lamp_a"], "thermostats": [LIVING], "away_delay": {"minutes": 1},
    })
    hass.states.async_set("zone.home", "0")
    await advance(hass, freezer, 65)
    assert hass.states.get(LIVING).attributes["temperature"] == 19
    assert hass.states.get("light.lamp_a").state == "off"

    hass.states.async_set("zone.home", "1")
    await advance(hass, freezer, 5)
    assert hass.states.get(LIVING).attributes["temperature"] == 21
    a = hass.states.get("light.lamp_a")
    assert a.state == "on" and a.attributes["brightness"] == 102
