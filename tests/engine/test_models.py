import importlib.resources
import json
import pytest

from dnh.engine.models import (
    Ruleset,
    Character,
    Location,
    Scene,
    Campaign,
    GameTime,
    DiceConfig,
    AttributeDef,
    SkillDef,
    DifficultyLadder,
    ResolutionConfig,
    ResourceDef,
    StatusModifier,
    StatusDuration,
    StatusDef,
    SocialConfig,
    InventoryItem,
    ActiveStatus,
    Goal,
    ScheduleEntry,
    Memory,
    Relationship,
    Compulsion,
    WorldObject,
    WorldEvent,
    PendingCheck,
)

RULESETS_DIR = importlib.resources.files("dnh").joinpath("rulesets")

RULESET_DICT = {
    "id": "default-d20",
    "name": "Default d20",
    "dice": {"expression": "1d20"},
    "attributes": [
        {"key": "str", "name": "Strength"},
        {"key": "dex", "name": "Dexterity"},
        {"key": "int", "name": "Intelligence"},
        {"key": "cha", "name": "Charisma"},
        {"key": "wil", "name": "Will"},
    ],
    "modifier_formula": "attribute_value",
    "skills": [
        {"key": "persuasion", "name": "Persuasion", "attribute": "cha"},
        {"key": "athletics", "name": "Athletics", "attribute": "str"},
    ],
    "difficulty_ladder": {
        "trivial": 5, "easy": 10, "medium": 15,
        "hard": 20, "very_hard": 25, "legendary": 30,
    },
    "resolution": {
        "type": "roll_vs_dc",
        "success_rule": "total >= dc",
        "opposed_rule": "higher_total_wins",
        "tie": "defender",
    },
    "resources": [
        {"key": "hp", "name": "Health", "default": 20, "min": 0}
    ],
    "statuses": [
        {
            "key": "intimidated",
            "name": "Intimidated",
            "modifiers": [{"target": "cha", "delta": -2}],
            "duration": {"type": "scene"},
        }
    ],
    "social": {
        "actions": ["persuade", "intimidate", "command", "deceive"],
        "resist_attribute": "wil",
        "resist_window": "at_compulsion",
    },
}

CHARACTER_DICT = {
    "id": "pc_hero",
    "name": "Hero",
    "kind": "pc",
    "ruleset_id": "default-d20",
    "attributes": {"str": 3, "dex": 2, "int": 4, "cha": 3, "wil": 5},
    "skills": {"persuasion": 2},
    "resources": {"hp": 20},
    "inventory": [{"id": "item_sword", "name": "Sword", "qty": 1, "tags": ["weapon"]}],
    "statuses": [],
    "location": "loc_mall",
    "profile": "A brave hero.",
    "goals": [],
    "schedule": [],
    "memory": [],
    "relationships": {},
    "compulsions": [],
}

LOCATION_DICT = {
    "id": "loc_mall",
    "name": "Riverside Mall",
    "description": "A busy mall.",
    "connections": ["loc_street"],
    "default_occupants": ["npc_mara"],
    "objects": [{"id": "obj_crate", "name": "Heavy crate", "interactions": ["lift", "open"]}],
    "events": [],
}

SCENE_DICT = {
    "location": "loc_mall",
    "present": ["pc_hero", "npc_mara"],
    "contested": False,
    "turn_order": [],
    "active_actor": None,
    "pending_check": None,
}

CAMPAIGN_DICT = {
    "id": "campaign_1",
    "name": "Test Campaign",
    "ruleset_id": "default-d20",
    "rng_seed": 42,
    "rng_cursor": 0,
    "game_time": {"day": 1, "segment": "morning"},
    "created_at": "2026-06-13T00:00:00",
    "last_saved": "2026-06-13T00:00:00",
}


def test_ruleset_parses_from_dict():
    r = Ruleset(**RULESET_DICT)
    assert r.id == "default-d20"
    assert len(r.attributes) == 5
    assert len(r.skills) == 2
    assert r.difficulty_ladder.hard == 20
    assert r.social.resist_attribute == "wil"


def test_character_parses_from_dict():
    c = Character(**CHARACTER_DICT)
    assert c.id == "pc_hero"
    assert c.kind == "pc"
    assert c.attributes["str"] == 3
    assert len(c.inventory) == 1
    assert c.inventory[0].name == "Sword"


def test_location_parses_from_dict():
    loc = Location(**LOCATION_DICT)
    assert loc.id == "loc_mall"
    assert "loc_street" in loc.connections
    assert loc.objects[0].interactions == ["lift", "open"]


def test_scene_parses_from_dict():
    s = Scene(**SCENE_DICT)
    assert s.location == "loc_mall"
    assert "pc_hero" in s.present
    assert s.contested is False
    assert s.pending_check is None


def test_campaign_parses_from_dict():
    c = Campaign(**CAMPAIGN_DICT)
    assert c.id == "campaign_1"
    assert c.rng_seed == 42
    assert c.game_time.segment == "morning"


def test_default_d20_json_loads_as_ruleset():
    path = RULESETS_DIR / "default-d20.json"
    assert path.exists(), f"Missing {path}"
    data = json.loads(path.read_text())
    r = Ruleset(**data)
    assert r.id == "default-d20"
    assert any(a.key == "wil" for a in r.attributes)
    assert r.social.resist_attribute == "wil"


def test_ruleset_roundtrip():
    r = Ruleset(**RULESET_DICT)
    dumped = r.model_dump()
    r2 = Ruleset(**dumped)
    assert r2.id == r.id
    assert r2.difficulty_ladder.legendary == r.difficulty_ladder.legendary
    assert r2.social.actions == r.social.actions


def test_character_roundtrip():
    c = Character(**CHARACTER_DICT)
    dumped = c.model_dump()
    c2 = Character(**dumped)
    assert c2.id == c.id
    assert c2.attributes == c.attributes
    assert c2.inventory[0].id == c.inventory[0].id
