from __future__ import annotations
from dnh.engine.models import Character, Ruleset, ActiveStatus, StatusDuration


class StatusManager:
    def __init__(self, ruleset: Ruleset) -> None:
        self._ruleset = ruleset
        self._status_map = {s.key: s for s in ruleset.statuses}

    def apply(
        self,
        actor: Character,
        status_key: str,
        duration_override: StatusDuration | None = None,
    ) -> None:
        if status_key not in self._status_map:
            raise ValueError(f"Status '{status_key}' unknown in ruleset")
        for existing in actor.statuses:
            if existing.key == status_key:
                return
        actor.statuses.append(ActiveStatus(key=status_key, duration_override=duration_override))

    def tick(self, actor: Character, scope: str) -> None:
        def _effective_duration(active: ActiveStatus) -> str:
            if active.duration_override is not None:
                return active.duration_override.type
            sdef = self._status_map.get(active.key)
            if sdef is None:
                return ""
            return sdef.duration.type

        actor.statuses = [
            s for s in actor.statuses
            if _effective_duration(s) != scope
        ]

    def effective_modifier(self, actor: Character, attribute: str) -> int:
        total = 0
        for active in actor.statuses:
            sdef = self._status_map.get(active.key)
            if sdef is None:
                continue
            for mod in sdef.modifiers:
                if mod.target == attribute:
                    total += mod.delta
        return total
