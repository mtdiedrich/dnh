import importlib.resources
import json
import pytest

from dnh.engine.models import Ruleset, Character, Scene, Location, GameTime, Goal
from dnh.app.context import build_director_context

RULESETS_DIR = importlib.resources.files("dnh").joinpath("rulesets")


@pytest.fixture
def ruleset():
    data = json.loads((RULESETS_DIR / "default-d20.json").read_text())
    return Ruleset(**data)


@pytest.fixture
def pc(ruleset):
    return Character(
        id="pc_hero", name="Hero", kind="pc", ruleset_id=ruleset.id,
        attributes={"str": 4, "dex": 2, "int": 3, "cha": 5, "wil": 3},
        resources={"hp": 20},
    )


@pytest.fixture
def mara(ruleset):
    c = Character(
        id="npc_mara", name="Mara", kind="npc", ruleset_id=ruleset.id,
        attributes={"str": 2, "dex": 3, "int": 4, "cha": 5, "wil": 3},
        profile="Composed creditor.",
    )
    c.goals = [Goal(id="g1", text="Recover debt.", priority=1, progress=0.0, state="active")]
    return c


@pytest.fixture
def scene():
    return Scene(location="loc_mall", present=["pc_hero", "npc_mara"])


@pytest.fixture
def location():
    return Location(
        id="loc_mall", name="Riverside Mall",
        description="Flickering lights and the smell of pretzels.",
    )


def test_returns_tuple(ruleset, pc, scene, location, mara):
    result = build_director_context(
        ruleset=ruleset, pc=pc, scene=scene, location=location,
        present_npcs=[mara], recent_log=[], summary="", player_input="I look around.",
        game_time=GameTime(day=1, segment="morning"),
    )
    assert isinstance(result, tuple)
    assert len(result) == 2
    system_prompt, messages = result
    assert isinstance(system_prompt, str)
    assert isinstance(messages, list)


def test_system_prompt_contains_director(ruleset, pc, scene, location):
    system_prompt, _ = build_director_context(
        ruleset=ruleset, pc=pc, scene=scene, location=location,
        present_npcs=[], recent_log=[], summary="", player_input="hello",
        game_time=GameTime(day=1, segment="morning"),
    )
    assert "director" in system_prompt.lower()


def test_system_prompt_contains_attribute_names(ruleset, pc, scene, location):
    system_prompt, _ = build_director_context(
        ruleset=ruleset, pc=pc, scene=scene, location=location,
        present_npcs=[], recent_log=[], summary="", player_input="hello",
        game_time=GameTime(day=1, segment="morning"),
    )
    assert "Strength" in system_prompt or "str" in system_prompt


def test_system_prompt_contains_engine_contract(ruleset, pc, scene, location):
    system_prompt, _ = build_director_context(
        ruleset=ruleset, pc=pc, scene=scene, location=location,
        present_npcs=[], recent_log=[], summary="", player_input="hello",
        game_time=GameTime(day=1, segment="morning"),
    )
    assert "tool" in system_prompt.lower()


def test_messages_end_with_player_input(ruleset, pc, scene, location):
    _, messages = build_director_context(
        ruleset=ruleset, pc=pc, scene=scene, location=location,
        present_npcs=[], recent_log=[], summary="", player_input="I search the crate.",
        game_time=GameTime(day=1, segment="morning"),
    )
    last = messages[-1]
    assert last["role"] == "user"
    assert "I search the crate." in str(last["content"])


def test_present_npc_appears_in_messages(ruleset, pc, scene, location, mara):
    _, messages = build_director_context(
        ruleset=ruleset, pc=pc, scene=scene, location=location,
        present_npcs=[mara], recent_log=[], summary="", player_input="hi",
        game_time=GameTime(day=1, segment="morning"),
    )
    system_msgs = [m for m in messages if m.get("role") == "system"]
    npc_msg = next((m for m in system_msgs if "npc_mara" in str(m.get("name", "")) or "Mara" in str(m.get("content", ""))), None)
    assert npc_msg is not None


def test_summary_included_when_nonempty(ruleset, pc, scene, location):
    _, messages = build_director_context(
        ruleset=ruleset, pc=pc, scene=scene, location=location,
        present_npcs=[], recent_log=[], summary="Previously: the player arrived.",
        player_input="hi", game_time=GameTime(day=1, segment="morning"),
    )
    content_strings = [str(m.get("content", "")) for m in messages]
    assert any("Previously" in c for c in content_strings)


def test_summary_absent_when_empty(ruleset, pc, scene, location):
    _, messages = build_director_context(
        ruleset=ruleset, pc=pc, scene=scene, location=location,
        present_npcs=[], recent_log=[], summary="",
        player_input="hi", game_time=GameTime(day=1, segment="morning"),
    )
    names = [m.get("name", "") for m in messages]
    assert "history_summary" not in names


def test_recent_log_injected(ruleset, pc, scene, location):
    recent = [
        {"player_input": "I entered.", "narration": "You walk in."},
    ]
    _, messages = build_director_context(
        ruleset=ruleset, pc=pc, scene=scene, location=location,
        present_npcs=[], recent_log=recent, summary="",
        player_input="Now what?", game_time=GameTime(day=1, segment="morning"),
    )
    roles = [m["role"] for m in messages]
    assert "user" in roles
    assert "assistant" in roles
