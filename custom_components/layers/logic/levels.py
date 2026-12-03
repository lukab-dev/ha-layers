"""Named priority levels: a word for a range of priorities.

An automation can say ``priority: activity`` instead of a number. Each level is a range
of numbers, and together they cover 1-99, so every priority has a level:

    background   1-19   what is always there underneath: a circadian follow layer
    schedule    20-39   the time of day: evening, night, holiday
    presence    40-59   someone is there: motion, occupancy
    activity    60-79   something someone started: a film, cooking, reading
    alert       80-99   it has to be seen: the doorbell, an alarm, a window left open

A new layer at a level takes the first free number above the other layers at that level
on the lamp, so among layers of one level the newest is on top, as it would be without
Layers. A layer that is set again keeps its number while it stays at its level (a renewed
lease doesn't jump over its neighbours), and moves when it is given another level. When
every number above is taken, it takes the highest free one below; when none is free the
set is refused.

On a thermostat a level never takes the manual priority (80 by default, the first
number of ``alert``): a person at the dial beats every activity, and an alert layer (an
open window) goes above them, at 81.
"""

from __future__ import annotations

from collections.abc import Callable

LEVELS: dict[str, tuple[int, int]] = {
    "background": (1, 19),
    "schedule": (20, 39),
    "presence": (40, 59),
    "activity": (60, 79),
    "alert": (80, 99),
}
LEVEL_NAMES = tuple(LEVELS)


def level_of(priority: int) -> str:
    """The level a number belongs to."""
    for name, (low, high) in LEVELS.items():
        if low <= priority <= high:
            return name
    raise ValueError(f"priority {priority} is outside 1-99")


def pick(level: str, current: int | None, free: Callable[[int], bool]) -> int | None:
    """The number a layer set at ``level`` takes on one lamp.

    ``current`` is the layer's own priority if it is already on the lamp; ``free(p)``
    says whether no other live layer holds ``p``. ``None``: the level is full.
    """
    low, high = LEVELS[level]
    if current is not None and low <= current <= high:
        return current
    taken = [p for p in range(low, high + 1) if not free(p)]
    start = max(taken) + 1 if taken else low
    for priority in range(start, high + 1):
        if free(priority):
            return priority
    for priority in range(high, low - 1, -1):
        if free(priority):
            return priority
    return None
