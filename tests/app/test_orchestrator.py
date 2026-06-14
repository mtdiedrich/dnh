"""Tests for the Orchestrator turn loop."""
from __future__ import annotations

import importlib.resources
import json
from typing import Any, Sequence

import pytest

from dnh.engine.models import (
    Campaign, Character, GameTime, Goal, Location, Relationship, Ruleset, Scene,
    ScheduleEntry,
)
from dnh.engine.clock import Clock
from dnh.engine.persistence import Persistence
from dnh.engine.rng import RNG
from dnh.engine.status import StatusManager
from dnh.llm.client import Message
from dnh.llm.providers.fake_provider import FakeProviderAdapter
from dnh.app.orchestrator import Orchestrator, TurnResult

RULESETS_DIR = importlib.resources.files("dnh").joinpath("rulesets")


@pytest.fixture
def ruleset():
    data = json.loads((RULESETS_DIR / "default-d20.json").read_text())
    return Ruleset(**data)


@pytest.fixture
def pc(ruleset):
    return Character(
        id="pc_hero", name="Hero", kind="pc", ruleset_id=ruleset.id,
        attributes={"str": 4, "dex": 2, "int": 3, "cha": 5, "wil": 8},
        skills={"persuasion": 2},
        resources={"hp": 20},
        location="loc_mall",
    )


@pytest.fixture
def mara(ruleset):
    return Character(
        id="npc_mara", name="Mara", kind="npc", ruleset_id=ruleset.id,
        attributes={"str": 2, "dex": 3, "int": 4, "cha": 5, "wil": 3},
        skills={"persuasion": 2},
        resources={"hp": 18},
        location="loc_mall",
        goals=[],
        relationships={"pc": Relationship(trust=-1, fear=0)},
    )


@pytest.fixture
def loc_mall():
    return Location(id="loc_mall", name="Riverside Mall", description="A busy shopping mall.")


@pytest.fixture
def loc_street():
    return Location(id="loc_street", name="Street", description="Outside the mall.")


@pytest.fixture
def campaign(ruleset):
    return Campaign(
        id="test_campaign",
        name="Test Campaign",
        ruleset_id=ruleset.id,
        rng_seed=42,
        rng_cursor=0,
        game_time=GameTime(day=1, segment="morning"),
    )


@pytest.fixture
def persistence(tmp_path, campaign, pc, mara, loc_mall, loc_street, ruleset):
    p = Persistence(base_dir=tmp_path)
    p.init_campaign(campaign.id)
    p.save_campaign(campaign)
    p.save_pc(campaign.id, pc)
    p.save_npc(campaign.id, mara)
    p.save_location(campaign.id, loc_mall)
    p.save_location(campaign.id, loc_street)
    scene = Scene(location="loc_mall", present=["pc_hero", "npc_mara"])
    p.save_scene(campaign.id, scene)
    return p


def _make_orchestrator(llm, ruleset, persistence, campaign_id="test_campaign", max_tool_rounds=10):
    return Orchestrator(
        llm=llm,
        ruleset=ruleset,
        persistence=persistence,
        campaign_id=campaign_id,
        max_tool_rounds=max_tool_rounds,
    )


# ---------------------------------------------------------------------------
# Test 1 — free roam: narration only, no tool calls
# ---------------------------------------------------------------------------

def test_free_roam_narration_only(persistence, ruleset):
    backend_responses = [
        {"text": "You look around.", "tool_calls": [], "stop_reason": "stop"},
    ]
    idx = {"i": 0}

    def backend(messages, tools, system):
        resp = backend_responses[idx["i"]]
        idx["i"] += 1
        return resp

    llm = FakeProviderAdapter(backend=backend)
    orc = _make_orchestrator(llm, ruleset, persistence)

    result = orc.run_turn("look around", turn_number=0)

    assert isinstance(result, TurnResult)
    assert result.narration == "You look around."
    assert result.tool_log == []
    assert result.turn_number == 0


# ---------------------------------------------------------------------------
# Test 2 — single tool call then narration
# ---------------------------------------------------------------------------

def test_single_tool_call_then_narration(persistence, ruleset):
    responses = [
        {
            "text": None,
            "tool_calls": [{"id": "tc1", "name": "move_actor", "args": {"actor": "pc_hero", "location": "loc_street"}}],
            "stop_reason": "tool_calls",
        },
        {"text": "You step outside.", "tool_calls": [], "stop_reason": "stop"},
    ]
    idx = {"i": 0}

    def backend(messages, tools, system):
        resp = responses[idx["i"]]
        idx["i"] += 1
        return resp

    llm = FakeProviderAdapter(backend=backend)
    orc = _make_orchestrator(llm, ruleset, persistence)

    result = orc.run_turn("go outside", turn_number=1)

    assert "You step outside." in result.narration
    assert len(result.tool_log) == 1
    assert result.tool_log[0]["name"] == "move_actor"

    # PC location must be updated in ctx
    reloaded_pc = persistence.load_pc("test_campaign")
    assert reloaded_pc.location == "loc_street"


# ---------------------------------------------------------------------------
# Test 3 — tool call updates are persisted
# ---------------------------------------------------------------------------

def test_tool_call_updates_persisted(persistence, ruleset):
    responses = [
        {
            "text": None,
            "tool_calls": [{"id": "tc1", "name": "move_actor", "args": {"actor": "pc_hero", "location": "loc_street"}}],
            "stop_reason": "tool_calls",
        },
        {"text": "You step outside.", "tool_calls": [], "stop_reason": "stop"},
    ]
    idx = {"i": 0}

    def backend(messages, tools, system):
        resp = responses[idx["i"]]
        idx["i"] += 1
        return resp

    llm = FakeProviderAdapter(backend=backend)
    orc = _make_orchestrator(llm, ruleset, persistence)
    orc.run_turn("go outside", turn_number=1)

    saved_pc = persistence.load_pc("test_campaign")
    assert saved_pc.location == "loc_street"


# ---------------------------------------------------------------------------
# Test 4 — log.jsonl is appended
# ---------------------------------------------------------------------------

def test_log_jsonl_appended(persistence, ruleset, tmp_path):
    responses = [
        {"text": "You stand still.", "tool_calls": [], "stop_reason": "stop"},
    ]
    idx = {"i": 0}

    def backend(messages, tools, system):
        resp = responses[idx["i"]]
        idx["i"] = min(idx["i"] + 1, len(responses) - 1)
        return resp

    llm = FakeProviderAdapter(backend=backend)
    orc = _make_orchestrator(llm, ruleset, persistence)
    orc.run_turn("wait here", turn_number=5)

    log_path = tmp_path / "test_campaign" / "log.jsonl"
    assert log_path.exists()
    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1

    entry = json.loads(lines[0])
    assert entry["turn"] == 5
    assert entry["player_input"] == "wait here"
    assert "narration" in entry
    assert "tool_log" in entry
    assert "scene_snapshot" in entry


# ---------------------------------------------------------------------------
# Test 5 — status tick removes scene-scoped status after turn
# ---------------------------------------------------------------------------

def test_status_tick_after_turn(persistence, ruleset, tmp_path):
    # Apply "intimidated" (scene-scoped) to PC before the turn
    pc = persistence.load_pc("test_campaign")
    sm = StatusManager(ruleset=ruleset)
    sm.apply(pc, "intimidated")
    persistence.save_pc("test_campaign", pc)

    assert any(s.key == "intimidated" for s in pc.statuses)

    responses = [
        {"text": "You shiver.", "tool_calls": [], "stop_reason": "stop"},
    ]
    idx = {"i": 0}

    def backend(messages, tools, system):
        resp = responses[idx["i"]]
        idx["i"] = min(idx["i"] + 1, len(responses) - 1)
        return resp

    llm = FakeProviderAdapter(backend=backend)
    orc = _make_orchestrator(llm, ruleset, persistence)
    orc.run_turn("look around", turn_number=0)

    saved_pc = persistence.load_pc("test_campaign")
    assert not any(s.key == "intimidated" for s in saved_pc.statuses)


# ---------------------------------------------------------------------------
# Test 6 — contested: NPC gets an actor pass
# ---------------------------------------------------------------------------

def test_contested_npc_pass(persistence, ruleset):
    pc_responses = [
        {
            "text": None,
            "tool_calls": [
                {"id": "tc1", "name": "start_contest", "args": {"participants": ["pc_hero", "npc_mara"]}}
            ],
            "stop_reason": "tool_calls",
        },
        {"text": "Contest begins.", "tool_calls": [], "stop_reason": "stop"},
    ]
    npc_responses = [
        {"text": "Mara steps forward.", "tool_calls": [], "stop_reason": "stop"},
    ]

    pc_idx = {"i": 0}
    npc_idx = {"i": 0}
    call_count = {"n": 0}

    def backend(messages, tools, system):
        # Distinguish PC vs NPC calls by checking system prompt content
        if system and "npc_mara" in (system or "").lower() or (
            any(m.get("name") == "npc_sheet" for m in messages)
        ):
            resp = npc_responses[npc_idx["i"]]
            npc_idx["i"] = min(npc_idx["i"] + 1, len(npc_responses) - 1)
        else:
            resp = pc_responses[pc_idx["i"]]
            pc_idx["i"] = min(pc_idx["i"] + 1, len(pc_responses) - 1)
        call_count["n"] += 1
        return resp

    llm = FakeProviderAdapter(backend=backend)
    orc = _make_orchestrator(llm, ruleset, persistence)
    result = orc.run_turn("confront Mara", turn_number=2)

    assert "Contest begins." in result.narration
    assert "Mara steps forward." in result.narration

    saved_scene = persistence.load_scene("test_campaign")
    assert saved_scene.contested is True


# ---------------------------------------------------------------------------
# Test 7 — max_tool_rounds guard: infinite loop is broken
# ---------------------------------------------------------------------------

def test_max_tool_rounds_guard(persistence, ruleset):
    def backend(messages, tools, system):
        # Always return a tool call — never stops
        return {
            "text": None,
            "tool_calls": [{"id": "tc1", "name": "query_state", "args": {"scope": "scene"}}],
            "stop_reason": "tool_calls",
        }

    llm = FakeProviderAdapter(backend=backend)
    orc = _make_orchestrator(llm, ruleset, persistence, max_tool_rounds=3)
    result = orc.run_turn("stall", turn_number=0)

    # Must return a non-empty narration (fallback)
    assert isinstance(result.narration, str)
    assert len(result.narration) > 0
    # Tool log should have entries (up to max_tool_rounds worth)
    assert len(result.tool_log) > 0


# ---------------------------------------------------------------------------
# Test 8 — scheduler resolves NPC presence from schedule (should be present)
# ---------------------------------------------------------------------------

def _simple_backend(text="Done."):
    def backend(messages, tools, system):
        return {"text": text, "tool_calls": [], "stop_reason": "stop"}
    return backend


def test_scheduler_resolves_presence(ruleset, tmp_path):
    """NPC scheduled for morning at loc_mall is present when game time is morning."""
    mara_scheduled = Character(
        id="npc_mara", name="Mara", kind="npc", ruleset_id=ruleset.id,
        attributes={"str": 2, "dex": 3, "int": 4, "cha": 5, "wil": 3},
        location="",
        schedule=[ScheduleEntry(when="morning", location="loc_mall")],
    )
    campaign = Campaign(
        id="sched_camp", name="Sched", ruleset_id=ruleset.id,
        rng_seed=1, game_time=GameTime(day=1, segment="morning"),
    )
    pc = Character(
        id="pc_hero", name="Hero", kind="pc", ruleset_id=ruleset.id,
        attributes={"str": 4, "dex": 2, "int": 3, "cha": 5, "wil": 8},
        location="loc_mall",
    )
    loc = Location(id="loc_mall", name="Mall", description="Mall.")
    scene = Scene(location="loc_mall", present=["pc_hero"])

    p = Persistence(base_dir=tmp_path)
    p.init_campaign("sched_camp")
    p.save_campaign(campaign)
    p.save_pc("sched_camp", pc)
    p.save_npc("sched_camp", mara_scheduled)
    p.save_location("sched_camp", loc)
    p.save_scene("sched_camp", scene)

    orc = Orchestrator(
        llm=FakeProviderAdapter(backend=_simple_backend()),
        ruleset=ruleset,
        persistence=p,
        campaign_id="sched_camp",
    )
    result = orc.run_turn("look", turn_number=0)

    assert "npc_mara" in result.new_scene.present


# ---------------------------------------------------------------------------
# Test 9 — scheduler excludes NPC not scheduled at current time segment
# ---------------------------------------------------------------------------

def test_scheduler_excludes_absent_npc(ruleset, tmp_path):
    """NPC scheduled for evening is absent when game time is morning."""
    mara_evening = Character(
        id="npc_mara", name="Mara", kind="npc", ruleset_id=ruleset.id,
        attributes={"str": 2, "dex": 3, "int": 4, "cha": 5, "wil": 3},
        location="",
        schedule=[ScheduleEntry(when="evening", location="loc_mall")],
    )
    campaign = Campaign(
        id="absent_camp", name="Absent", ruleset_id=ruleset.id,
        rng_seed=1, game_time=GameTime(day=1, segment="morning"),
    )
    pc = Character(
        id="pc_hero", name="Hero", kind="pc", ruleset_id=ruleset.id,
        attributes={"str": 4, "dex": 2, "int": 3, "cha": 5, "wil": 8},
        location="loc_mall",
    )
    loc = Location(id="loc_mall", name="Mall", description="Mall.")
    scene = Scene(location="loc_mall", present=["pc_hero", "npc_mara"])

    p = Persistence(base_dir=tmp_path)
    p.init_campaign("absent_camp")
    p.save_campaign(campaign)
    p.save_pc("absent_camp", pc)
    p.save_npc("absent_camp", mara_evening)
    p.save_location("absent_camp", loc)
    p.save_scene("absent_camp", scene)

    orc = Orchestrator(
        llm=FakeProviderAdapter(backend=_simple_backend()),
        ruleset=ruleset,
        persistence=p,
        campaign_id="absent_camp",
    )
    result = orc.run_turn("look", turn_number=0)

    assert "npc_mara" not in result.new_scene.present


# ---------------------------------------------------------------------------
# Test 10 — goal advancement runs after turn (progress += 0.05 per segment)
# ---------------------------------------------------------------------------

def test_goal_advancement_after_turn(ruleset, tmp_path):
    """Active NPC goal progress advances by 0.05 after one turn."""
    mara_with_goal = Character(
        id="npc_mara", name="Mara", kind="npc", ruleset_id=ruleset.id,
        attributes={"str": 2, "dex": 3, "int": 4, "cha": 5, "wil": 3},
        location="loc_mall",
        goals=[Goal(id="g1", text="Collect the debt", priority=1, progress=0.0, state="active")],
    )
    campaign = Campaign(
        id="goal_camp", name="Goals", ruleset_id=ruleset.id,
        rng_seed=1, game_time=GameTime(day=1, segment="morning"),
    )
    pc = Character(
        id="pc_hero", name="Hero", kind="pc", ruleset_id=ruleset.id,
        attributes={"str": 4, "dex": 2, "int": 3, "cha": 5, "wil": 8},
        location="loc_mall",
    )
    loc = Location(id="loc_mall", name="Mall", description="Mall.")
    scene = Scene(location="loc_mall", present=["pc_hero", "npc_mara"])

    p = Persistence(base_dir=tmp_path)
    p.init_campaign("goal_camp")
    p.save_campaign(campaign)
    p.save_pc("goal_camp", pc)
    p.save_npc("goal_camp", mara_with_goal)
    p.save_location("goal_camp", loc)
    p.save_scene("goal_camp", scene)

    orc = Orchestrator(
        llm=FakeProviderAdapter(backend=_simple_backend()),
        ruleset=ruleset,
        persistence=p,
        campaign_id="goal_camp",
    )
    orc.run_turn("look", turn_number=0)

    reloaded = p.load_npc("goal_camp", "npc_mara")
    assert pytest.approx(reloaded.goals[0].progress) == 0.05
