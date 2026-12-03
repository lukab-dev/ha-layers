"""Named priority levels (logic/levels.py)."""

from __future__ import annotations

import pytest

from custom_components.layers.logic.levels import LEVELS, level_of, pick


def free_except(*taken: int):
    return lambda p: p not in taken


def test_the_levels_cover_1_to_99_without_gaps() -> None:
    numbers = [p for low, high in LEVELS.values() for p in range(low, high + 1)]
    assert numbers == list(range(1, 100))


@pytest.mark.parametrize(("priority", "level"), [
    (1, "background"), (19, "background"), (20, "schedule"), (59, "presence"),
    (60, "activity"), (70, "activity"), (80, "alert"), (99, "alert"),
])
def test_level_of(priority: int, level: str) -> None:
    assert level_of(priority) == level


def test_level_of_refuses_numbers_outside_the_range() -> None:
    with pytest.raises(ValueError):
        level_of(100)


def test_the_first_layer_of_a_level_takes_its_lowest_number() -> None:
    assert pick("activity", None, free_except()) == 60


def test_a_new_layer_goes_above_the_others_of_its_level() -> None:
    assert pick("activity", None, free_except(60, 61)) == 62
    assert pick("activity", None, free_except(60, 65)) == 66     # above, not into the gap


def test_other_levels_do_not_count() -> None:
    assert pick("activity", None, free_except(40, 85)) == 60


def test_a_layer_that_is_set_again_keeps_its_number() -> None:
    assert pick("activity", 60, free_except(61, 62)) == 60


def test_a_layer_given_another_level_moves() -> None:
    assert pick("alert", 60, free_except()) == 80


def test_at_the_top_it_takes_the_highest_free_number_below() -> None:
    assert pick("alert", None, free_except(80, 99)) == 98


def test_a_full_level_gives_none() -> None:
    assert pick("alert", None, free_except(*range(80, 100))) is None
