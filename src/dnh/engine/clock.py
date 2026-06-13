from __future__ import annotations
from dnh.engine.models import GameTime

SEGMENTS = ["morning", "afternoon", "evening", "night"]


class Clock:
    def __init__(self, game_time: GameTime) -> None:
        self._time = game_time.model_copy()

    def now(self) -> GameTime:
        return self._time.model_copy()

    def advance(self, amount: int = 1) -> None:
        if amount == 0:
            return
        idx = SEGMENTS.index(self._time.segment)
        total = idx + amount
        self._time.day += total // len(SEGMENTS)
        self._time.segment = SEGMENTS[total % len(SEGMENTS)]

    def segment_index(self) -> int:
        return SEGMENTS.index(self._time.segment)
