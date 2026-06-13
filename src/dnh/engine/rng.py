from __future__ import annotations
import re
import random
from dataclasses import dataclass, field

_DICE_RE = re.compile(r"^(\d+)d(\d+)([+-]\d+)?$", re.IGNORECASE)


@dataclass
class RollResult:
    expression: str
    dice: list[int]
    modifier: int
    total: int


class RNG:
    def __init__(self, seed: int, cursor: int = 0) -> None:
        self._seed = seed
        self._cursor = cursor
        self._rng = random.Random(seed)
        # Fast-forward by cursor rolls of a single die (1d2) to advance state
        for _ in range(cursor):
            self._rng.randint(1, 2)

    def roll(self, expression: str) -> RollResult:
        m = _DICE_RE.match(expression.strip())
        if not m:
            raise ValueError(f"Cannot parse dice expression: {expression!r}")
        n = int(m.group(1))
        sides = int(m.group(2))
        mod_str = m.group(3)
        modifier = int(mod_str) if mod_str else 0

        dice = [self._rng.randint(1, sides) for _ in range(n)]
        self._cursor += n
        total = sum(dice) + modifier
        return RollResult(expression=expression, dice=dice, modifier=modifier, total=total)

    @property
    def cursor(self) -> int:
        return self._cursor
