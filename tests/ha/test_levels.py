"""layers.set with a named level instead of a number (logic/levels.py)."""

from __future__ import annotations

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from .conftest import FakeLamp, FakeThermostat, settle
from .test_config_services import layers, start

A, B = "light.lamp_a", "light.lamp_b"
ZONE = "climate.zone_a"


def priorities(engine, entity_id: str) -> dict[str, int]:
    rec = engine.records.get(entity_id) or engine.climate.records[entity_id]
    return {layer.id: layer.priority for layer in rec.layers.values()}


async def test_a_level_becomes_a_number_per_lamp(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    _, engine = await start(hass, [A, B])
    await layers(hass, "set", {"entity_id": A, "layer": "cooking", "priority": "activity",
                               "brightness_pct": 80})
    await layers(hass, "set", {"entity_id": [A, B], "layer": "movie", "priority": "activity",
                               "brightness_pct": 20})
    await settle(hass)
    assert priorities(engine, A) == {"cooking": 60, "movie": 61}     # the newest on top
    assert priorities(engine, B) == {"movie": 60}
    assert engine.describe([A])[A]["active"] == "movie"


async def test_setting_a_layer_again_keeps_its_place(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    _, engine = await start(hass, [A])
    await layers(hass, "set", {"entity_id": A, "layer": "motion", "priority": "presence", "state": "on"})
    await layers(hass, "set", {"entity_id": A, "layer": "hall", "priority": "presence", "state": "on"})
    result = await layers(hass, "set", {"entity_id": A, "layer": "motion", "priority": "presence",
                                        "state": "on"})
    await settle(hass)
    assert result[A] == "unchanged"
    assert priorities(engine, A) == {"motion": 40, "hall": 41}


async def test_another_level_moves_the_layer(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    _, engine = await start(hass, [A])
    await layers(hass, "set", {"entity_id": A, "layer": "door", "priority": "presence", "state": "on"})
    await layers(hass, "set", {"entity_id": A, "layer": "door", "priority": "alert", "state": "on"})
    await settle(hass)
    assert priorities(engine, A) == {"door": 80}


async def test_levels_and_numbers_mix(hass: HomeAssistant, lights: dict[str, FakeLamp]) -> None:
    _, engine = await start(hass, [A])
    await layers(hass, "set", {"entity_id": A, "layer": "fixed", "priority": 60, "state": "on"})
    await layers(hass, "set", {"entity_id": A, "layer": "named", "priority": "Activity", "state": "on"})
    await layers(hass, "set", {"entity_id": A, "layer": "typed", "priority": "65", "state": "on"})
    await settle(hass)
    assert priorities(engine, A) == {"fixed": 60, "named": 61, "typed": 65}


async def test_a_full_level_is_refused_before_any_lamp_is_touched(
    hass: HomeAssistant, lights: dict[str, FakeLamp]
) -> None:
    _, engine = await start(hass, [A, B])
    for p in range(80, 100):
        await layers(hass, "set", {"entity_id": B, "layer": f"a{p}", "priority": p, "state": "on"})
    await settle(hass)
    with pytest.raises(ServiceValidationError) as err:
        await layers(hass, "set", {"entity_id": [A, B], "layer": "doorbell", "priority": "alert",
                                   "state": "on"})
    assert err.value.translation_key == "invalid_request"
    assert "level alert (80-99)" in str(err.value)
    assert engine.records[A].layers == {}


@pytest.mark.parametrize("bad", ["urgent", "0", 100, 12.5, ""])
async def test_other_words_and_numbers_are_refused(
    hass: HomeAssistant, lights: dict[str, FakeLamp], bad: object
) -> None:
    await start(hass, [A])
    with pytest.raises(vol.Invalid):
        await layers(hass, "set", {"entity_id": A, "layer": "x", "priority": bad, "state": "on"})


async def test_a_thermostat_level_skips_the_manual_priority(
    hass: HomeAssistant, thermostats: dict[str, FakeThermostat]
) -> None:
    _, engine = await start(hass, [ZONE])
    await layers(hass, "set", {"entity_id": ZONE, "layer": "window", "priority": "alert",
                               "hvac_mode": "off"})
    await settle(hass)
    assert engine.climate.manual_priority == 80
    assert priorities(engine, ZONE)["window"] == 81      # above a person at the dial
