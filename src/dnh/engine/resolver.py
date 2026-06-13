from __future__ import annotations
from dataclasses import dataclass
from dnh.engine.models import Character, Ruleset
from dnh.engine.rng import RNG


@dataclass
class CheckOutcome:
    success: bool
    total: int
    dc: int
    roll: int
    modifier: int
    breakdown: str


@dataclass
class OpposedOutcome:
    winner: str
    a_total: int
    b_total: int
    a_roll: int
    b_roll: int
    tie: bool


def _apply_formula(formula: str, value: int) -> int:
    if formula == "attribute_value":
        return value
    if formula == "(attribute_value - 10) / 2":
        return int((value - 10) / 2)
    raise ValueError(f"Unknown modifier_formula: {formula!r}")


class CheckResolver:
    def __init__(self, ruleset: Ruleset, rng: RNG) -> None:
        self._ruleset = ruleset
        self._rng = rng

    def dc_for_tier(self, tier: str) -> int:
        ladder = self._ruleset.difficulty_ladder
        value = getattr(ladder, tier, None)
        if value is None:
            raise ValueError(f"Unknown difficulty tier: {tier!r}")
        return value

    def effective_modifier(self, actor: Character, attribute: str) -> int:
        raw = actor.attributes.get(attribute, 0)
        base = _apply_formula(self._ruleset.modifier_formula, raw)
        status_delta = self._status_delta(actor, attribute)
        return base + status_delta

    def _status_delta(self, actor: Character, attribute: str) -> int:
        status_map = {s.key: s for s in self._ruleset.statuses}
        total = 0
        for active in actor.statuses:
            sdef = status_map.get(active.key)
            if sdef is None:
                continue
            for mod in sdef.modifiers:
                if mod.target == attribute:
                    total += mod.delta
        return total

    def skill_bonus(self, actor: Character, skill: str) -> int:
        return actor.skills.get(skill, 0)

    def check(
        self,
        actor: Character,
        attribute: str,
        dc: int,
        skill: str | None = None,
    ) -> CheckOutcome:
        result = self._rng.roll(self._ruleset.dice.expression)
        roll = result.total
        mod = self.effective_modifier(actor, attribute)
        sk = self.skill_bonus(actor, skill) if skill else 0
        total = roll + mod + sk
        success = total >= dc

        parts = [f"roll({roll})"]
        if mod:
            parts.append(f"modifier({mod})")
        if sk:
            parts.append(f"skill({sk})")
        breakdown = " + ".join(parts) + f" = {total} vs DC {dc}"

        return CheckOutcome(
            success=success, total=total, dc=dc,
            roll=roll, modifier=mod, breakdown=breakdown,
        )

    def opposed(
        self,
        a: Character,
        a_attr: str,
        b: Character,
        b_attr: str,
        a_skill: str | None = None,
        b_skill: str | None = None,
    ) -> OpposedOutcome:
        a_result = self._rng.roll(self._ruleset.dice.expression)
        a_roll = a_result.total
        a_mod = self.effective_modifier(a, a_attr)
        a_sk = self.skill_bonus(a, a_skill) if a_skill else 0
        a_total = a_roll + a_mod + a_sk

        b_result = self._rng.roll(self._ruleset.dice.expression)
        b_roll = b_result.total
        b_mod = self.effective_modifier(b, b_attr)
        b_sk = self.skill_bonus(b, b_skill) if b_skill else 0
        b_total = b_roll + b_mod + b_sk

        tie = a_total == b_total
        # Ties go to defender (b) per ruleset
        winner = a.id if a_total > b_total else b.id

        return OpposedOutcome(
            winner=winner,
            a_total=a_total,
            b_total=b_total,
            a_roll=a_roll,
            b_roll=b_roll,
            tie=tie,
        )
