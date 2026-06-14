import importlib.resources
import json
import pytest

from dnh.engine.models import Ruleset, Character, ActiveStatus, StatusDuration
from dnh.engine.status import StatusManager

RULESETS_DIR = importlib.resources.files("dnh").joinpath("rulesets")


@pytest.fixture
def ruleset():
    data = json.loads((RULESETS_DIR / "default-d20.json").read_text())
    return Ruleset(**data)


@pytest.fixture
def mgr(ruleset):
    return StatusManager(ruleset=ruleset)


@pytest.fixture
def actor(ruleset):
    return Character(
        id="pc", name="Hero", kind="pc", ruleset_id=ruleset.id,
        attributes={"str": 3, "dex": 2, "int": 4, "cha": 5, "wil": 3},
    )


def test_apply_adds_status(mgr, actor):
    mgr.apply(actor, "intimidated")
    assert len(actor.statuses) == 1
    assert actor.statuses[0].key == "intimidated"


def test_apply_is_idempotent(mgr, actor):
    mgr.apply(actor, "intimidated")
    mgr.apply(actor, "intimidated")
    assert len(actor.statuses) == 1


def test_apply_unknown_raises(mgr, actor):
    with pytest.raises(ValueError, match="unknown"):
        mgr.apply(actor, "nonexistent_status")


def test_effective_modifier_no_statuses(mgr, actor):
    assert mgr.effective_modifier(actor, "cha") == 0


def test_effective_modifier_with_intimidated(mgr, actor):
    mgr.apply(actor, "intimidated")
    # intimidated: cha -2
    assert mgr.effective_modifier(actor, "cha") == -2


def test_effective_modifier_other_attribute_unaffected(mgr, actor):
    mgr.apply(actor, "intimidated")
    assert mgr.effective_modifier(actor, "str") == 0


def test_tick_scene_removes_scene_status(mgr, actor):
    mgr.apply(actor, "intimidated")  # duration: scene
    mgr.tick(actor, "scene")
    assert len(actor.statuses) == 0


def test_tick_turn_does_not_remove_scene_status(mgr, actor):
    mgr.apply(actor, "intimidated")
    mgr.tick(actor, "turn")
    assert len(actor.statuses) == 1


def test_tick_with_duration_override(mgr, actor, ruleset):
    # Apply intimidated with turn override
    mgr.apply(actor, "intimidated", duration_override=StatusDuration(type="turn"))
    mgr.tick(actor, "turn")
    assert len(actor.statuses) == 0
