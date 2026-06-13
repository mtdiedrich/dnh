from __future__ import annotations
from dnh.engine.models import Scene
from dnh.engine.rng import RNG


class TurnManager:
    def __init__(self, rng: RNG) -> None:
        self._rng = rng

    def begin_contest(self, scene: Scene, participants: list[str]) -> None:
        rolls: list[tuple[int, int, str]] = []
        for idx, actor_id in enumerate(participants):
            result = self._rng.roll("1d20")
            rolls.append((result.total, -idx, actor_id))  # -idx preserves stable order on tie
        rolls.sort(key=lambda x: (x[0], x[1]), reverse=True)
        scene.turn_order = [r[2] for r in rolls]
        scene.contested = True
        scene.active_actor = scene.turn_order[0]

    def end_contest(self, scene: Scene) -> None:
        scene.contested = False
        scene.turn_order = []
        scene.active_actor = None

    def advance(self, scene: Scene) -> str:
        if not scene.contested:
            raise ValueError("Scene is not in a contested state")
        current = scene.active_actor
        order = scene.turn_order
        idx = order.index(current) if current in order else 0
        next_idx = (idx + 1) % len(order)
        scene.active_actor = order[next_idx]
        return scene.active_actor
