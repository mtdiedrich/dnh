import importlib.resources
import json
import pytest

from dnh.engine.models import Ruleset, Character, ActiveStatus, StatusDuration, SocialConfig
from dnh.engine.rng import RNG
from dnh.engine.resolver import CheckResolver, CheckOutcome, OpposedOutcome

RULESETS_DIR = importlib.resources.files("dnh").joinpath("rulesets")


@pytest.fixture
def ruleset():
    data = json.loads((RULESETS_DIR / "default-d20.json").read_text())
    return Ruleset(**data)


@pytest.fixture
def rng():
    return RNG(seed=42)


@pytest.fixture
def resolver(ruleset, rng):
    return CheckResolver(ruleset=ruleset, rng=rng)


@pytest.fixture
def actor(ruleset):
    return Character(
        id="pc_hero",
        name="Hero",
        kind="pc",
        ruleset_id=ruleset.id,
        attributes={"str": 4, "dex": 2, "int": 3, "cha": 5, "wil": 3},
        skills={"persuasion": 2},
        resources={"hp": 20},
    )


def test_dc_for_tier_medium(resolver):
    assert resolver.dc_for_tier("medium") == 15


def test_dc_for_tier_all(resolver):
    assert resolver.dc_for_tier("trivial") == 5
    assert resolver.dc_for_tier("easy") == 10
    assert resolver.dc_for_tier("hard") == 20
    assert resolver.dc_for_tier("very_hard") == 25
    assert resolver.dc_for_tier("legendary") == 30


def test_dc_for_bad_tier(resolver):
    with pytest.raises(ValueError, match="bad_tier"):
        resolver.dc_for_tier("bad_tier")


def test_check_returns_outcome(resolver, actor):
    outcome = resolver.check(actor, "str", dc=10)
    assert isinstance(outcome, CheckOutcome)
    assert isinstance(outcome.success, bool)
    assert isinstance(outcome.total, int)
    assert outcome.dc == 10
    assert 1 <= outcome.roll <= 20
    assert "DC" in outcome.breakdown


def test_check_modifier_equals_attribute_value(resolver, actor):
    # default-d20 uses "attribute_value" formula: str=4 → modifier=4
    assert resolver.effective_modifier(actor, "str") == 4


def test_check_with_intimidated_status(resolver, actor, ruleset):
    # intimidated: cha -2; cha=5 → effective=3
    actor.statuses.append(ActiveStatus(key="intimidated"))
    assert resolver.effective_modifier(actor, "cha") == 3


def test_check_success_when_total_gte_dc(ruleset, actor):
    # Force the roll by using a very low DC
    rng = RNG(seed=42)
    resolver = CheckResolver(ruleset=ruleset, rng=rng)
    outcome = resolver.check(actor, "str", dc=1)
    assert outcome.success is True


def test_check_failure_when_total_lt_dc(ruleset, actor):
    # Force failure with impossibly high DC
    rng = RNG(seed=42)
    resolver = CheckResolver(ruleset=ruleset, rng=rng)
    outcome = resolver.check(actor, "str", dc=999)
    assert outcome.success is False


def test_check_with_skill_bonus(resolver, actor):
    outcome = resolver.check(actor, "cha", dc=1, skill="persuasion")
    # skill bonus = 2 → total = roll + cha_modifier + 2
    assert outcome.total == outcome.roll + resolver.effective_modifier(actor, "cha") + 2


def test_effective_modifier_dnd_formula(ruleset, actor):
    # Build a modified ruleset with D&D-style formula
    dnd_ruleset = ruleset.model_copy(deep=True)
    dnd_ruleset.modifier_formula = "(attribute_value - 10) / 2"
    rng = RNG(seed=42)
    res = CheckResolver(ruleset=dnd_ruleset, rng=rng)
    # str=4 → (4-10)/2 = -3 (int truncation toward zero)
    assert res.effective_modifier(actor, "str") == -3
    # cha=5 → (5-10)/2 = -2 (int truncation)
    assert res.effective_modifier(actor, "cha") == -2


def test_opposed_higher_total_wins(ruleset):
    rng = RNG(seed=42)
    resolver = CheckResolver(ruleset=ruleset, rng=rng)
    a = Character(
        id="a", name="A", kind="npc", ruleset_id=ruleset.id,
        attributes={"str": 10, "dex": 10, "int": 10, "cha": 10, "wil": 10},
    )
    b = Character(
        id="b", name="B", kind="npc", ruleset_id=ruleset.id,
        attributes={"str": 1, "dex": 1, "int": 1, "cha": 1, "wil": 1},
    )
    outcome = resolver.opposed(a, "str", b, "str")
    assert isinstance(outcome, OpposedOutcome)
    if outcome.a_total > outcome.b_total:
        assert outcome.winner == "a"
    elif outcome.b_total > outcome.a_total:
        assert outcome.winner == "b"
    else:
        # tie → defender (b)
        assert outcome.winner == "b"
        assert outcome.tie is True


def test_opposed_tie_goes_to_defender(ruleset):
    class FixedRNG:
        """Always returns 10."""
        def roll(self, expr):
            from dnh.engine.rng import RollResult
            return RollResult(expression=expr, dice=[10], modifier=0, total=10)

    rng_fixed = FixedRNG()
    a = Character(
        id="a", name="A", kind="npc", ruleset_id=ruleset.id,
        attributes={"str": 0, "dex": 0, "int": 0, "cha": 0, "wil": 0},
    )
    b = Character(
        id="b", name="B", kind="npc", ruleset_id=ruleset.id,
        attributes={"str": 0, "dex": 0, "int": 0, "cha": 0, "wil": 0},
    )
    resolver = CheckResolver(ruleset=ruleset, rng=rng_fixed)
    outcome = resolver.opposed(a, "str", b, "str")
    assert outcome.tie is True
    assert outcome.winner == "b"
