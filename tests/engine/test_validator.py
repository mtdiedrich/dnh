import pytest

from dnh.engine.models import (
    Ruleset,
    Character,
    SkillDef,
    StatusDef,
    StatusDuration,
    StatusModifier,
    SocialConfig,
)
from dnh.engine.validator import Validator

import importlib.resources
import json

RULESETS_DIR = importlib.resources.files("dnh").joinpath("rulesets")


@pytest.fixture
def default_ruleset():
    data = json.loads((RULESETS_DIR / "default-d20.json").read_text())
    return Ruleset(**data)


@pytest.fixture
def valid_character(default_ruleset):
    return Character(
        id="pc_hero",
        name="Hero",
        kind="pc",
        ruleset_id=default_ruleset.id,
        attributes={"str": 3, "dex": 2, "int": 4, "cha": 3, "wil": 5},
        skills={"persuasion": 2},
        resources={"hp": 20},
    )


@pytest.fixture
def validator():
    return Validator()


# --- validate_ruleset ---

def test_validate_ruleset_passes_on_default(validator, default_ruleset):
    validator.validate_ruleset(default_ruleset)  # should not raise


def test_validate_ruleset_raises_on_bad_skill_attribute(validator, default_ruleset):
    bad = default_ruleset.model_copy(deep=True)
    bad.skills.append(SkillDef(key="ghost_skill", name="Ghost", attribute="nonexistent"))
    with pytest.raises(ValueError, match="nonexistent"):
        validator.validate_ruleset(bad)


def test_validate_ruleset_raises_on_bad_status_modifier_target(validator, default_ruleset):
    bad = default_ruleset.model_copy(deep=True)
    bad.statuses.append(StatusDef(
        key="cursed",
        name="Cursed",
        modifiers=[StatusModifier(target="nonexistent_attr", delta=-1)],
        duration=StatusDuration(type="scene"),
    ))
    with pytest.raises(ValueError, match="nonexistent_attr"):
        validator.validate_ruleset(bad)


def test_validate_ruleset_raises_on_bad_resist_attribute(validator, default_ruleset):
    bad = default_ruleset.model_copy(deep=True)
    bad.social = SocialConfig(
        actions=["persuade"],
        resist_attribute="nonexistent",
        resist_window="at_compulsion",
    )
    with pytest.raises(ValueError, match="nonexistent"):
        validator.validate_ruleset(bad)


# --- validate_character ---

def test_validate_character_passes_on_valid(validator, default_ruleset, valid_character):
    validator.validate_character(valid_character, default_ruleset)  # should not raise


def test_validate_character_raises_on_unknown_attribute(validator, default_ruleset, valid_character):
    bad = valid_character.model_copy(deep=True)
    bad.attributes["phantom"] = 5
    with pytest.raises(ValueError, match="phantom"):
        validator.validate_character(bad, default_ruleset)


def test_validate_character_raises_on_unknown_skill(validator, default_ruleset, valid_character):
    bad = valid_character.model_copy(deep=True)
    bad.skills["shadow_step"] = 3
    with pytest.raises(ValueError, match="shadow_step"):
        validator.validate_character(bad, default_ruleset)


def test_validate_character_raises_on_ruleset_id_mismatch(validator, default_ruleset, valid_character):
    bad = valid_character.model_copy(deep=True)
    bad.ruleset_id = "some-other-ruleset"
    with pytest.raises(ValueError, match="ruleset_id"):
        validator.validate_character(bad, default_ruleset)


# --- validate_tool_call ---

def test_validate_tool_call_passes_on_valid_request_check(validator):
    validator.validate_tool_call({
        "name": "request_check",
        "args": {"actor": "pc_hero", "attribute": "str", "difficulty_tier": "medium"},
    })


def test_validate_tool_call_raises_on_unknown_tool(validator):
    with pytest.raises(ValueError, match="Unknown tool"):
        validator.validate_tool_call({"name": "invent_outcome", "args": {}})


def test_validate_tool_call_raises_on_missing_args(validator):
    with pytest.raises(ValueError, match="actor"):
        validator.validate_tool_call({
            "name": "request_check",
            "args": {"attribute": "str", "difficulty_tier": "medium"},
            # missing "actor"
        })
