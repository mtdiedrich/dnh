from __future__ import annotations
from dnh.engine.models import Character, Location, GameTime


class NpcScheduler:
    def resolve_presence(
        self,
        location: Location,
        npcs: list[Character],
        game_time: GameTime,
    ) -> list[str]:
        present: list[str] = []
        for npc in npcs:
            if self._is_present(npc, location, game_time):
                present.append(npc.id)
        return present

    def _is_present(
        self,
        npc: Character,
        location: Location,
        game_time: GameTime,
    ) -> bool:
        if npc.schedule:
            for entry in npc.schedule:
                if entry.when == game_time.segment:
                    return entry.location == location.id
            return False

        # No schedule: use location field, or fall back to default_occupants
        if npc.location:
            return npc.location == location.id

        return npc.id in location.default_occupants

    def advance_goals(
        self,
        npc: Character,
        elapsed_segments: int,
    ) -> list[dict]:
        updates: list[dict] = []
        for goal in npc.goals:
            if goal.state != "active":
                continue
            delta = elapsed_segments * 0.05
            new_progress = min(1.0, goal.progress + delta)
            if new_progress != goal.progress:
                updates.append({"goal_id": goal.id, "new_progress": new_progress})
        return updates
