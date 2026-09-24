"""Tests for the Summarizer and its orchestrator wiring."""
from __future__ import annotations

import importlib.resources
import json
from typing import Any, Sequence

import pytest

from dnh.engine.models import (
    Campaign, Character, GameTime, Location, Ruleset, Scene,
)
from dnh.engine.persistence import Persistence
from dnh.llm.client import Message
from dnh.llm.providers.fake_provider import FakeProviderAdapter
from dnh.app.summarize import Summarizer
from dnh.app.orchestrator import Orchestrator

RULESETS_DIR = importlib.resources.files("dnh").joinpath("rulesets")

_LOG_ENTRIES = [
    {"turn": 0, "player_input": "look around", "narration": "You see the mall.", "tool_log": [], "scene_snapshot": {}},
    {"turn": 1, "player_input": "talk to Mara", "narration": "Mara glares.", "tool_log": [], "scene_snapshot": {}},
    {"turn": 2, "player_input": "leave", "narration": "You head outside.", "tool_log": [], "scene_snapshot": {}},
]


@pytest.fixture
def ruleset():
    data = json.loads((RULESETS_DIR / "default-d20.json").read_text())
    return Ruleset(**data)


@pytest.fixture
def camp_dir(tmp_path):
    """Write a campaign dir with 3 log entries and return its path."""
    d = tmp_path / "sum_camp"
    d.mkdir()
    log_path = d / "log.jsonl"
    with log_path.open("w", encoding="utf-8") as f:
        for entry in _LOG_ENTRIES:
            f.write(json.dumps(entry) + "\n")
    return d


@pytest.fixture
def persistence(tmp_path, camp_dir):
    return Persistence(base_dir=tmp_path)


def _fake_llm(text: str = "Things happened."):
    def backend(messages, tools, system):
        return {"text": text, "tool_calls": [], "stop_reason": "stop"}
    return FakeProviderAdapter(backend=backend)


def _make_summarizer(llm, persistence, campaign_id="sum_camp", window=3):
    return Summarizer(
        llm=llm,
        persistence=persistence,
        campaign_id=campaign_id,
        window=window,
    )


# ---------------------------------------------------------------------------
# Test 1 — summarize_now writes summary.md
# ---------------------------------------------------------------------------

def test_summarize_now_writes_file(camp_dir, persistence):
    llm = _fake_llm("Things happened.")
    s = _make_summarizer(llm, persistence)
    s.summarize_now()

    summary_path = camp_dir / "summary.md"
    assert summary_path.exists()
    assert "Things happened." in summary_path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Test 2 — summarize_now returns written text
# ---------------------------------------------------------------------------

def test_summarize_now_returns_text(camp_dir, persistence):
    llm = _fake_llm("Things happened.")
    s = _make_summarizer(llm, persistence)
    result = s.summarize_now()
    assert result == "Things happened."


# ---------------------------------------------------------------------------
# Test 3 — maybe_summarize fires at turn_number == window
# ---------------------------------------------------------------------------

def test_maybe_summarize_fires_at_window(camp_dir, persistence):
    llm = _fake_llm("Summary.")
    s = _make_summarizer(llm, persistence, window=3)
    ran = s.maybe_summarize(turn_number=3)
    assert ran is True
    assert (camp_dir / "summary.md").exists()


# ---------------------------------------------------------------------------
# Test 4 — maybe_summarize skips at turn_number == 0
# ---------------------------------------------------------------------------

def test_maybe_summarize_skips_at_zero(camp_dir, persistence):
    llm = _fake_llm("Should not appear.")
    s = _make_summarizer(llm, persistence, window=3)
    ran = s.maybe_summarize(turn_number=0)
    assert ran is False
    assert not (camp_dir / "summary.md").exists()


# ---------------------------------------------------------------------------
# Test 5 — maybe_summarize skips at non-multiple
# ---------------------------------------------------------------------------

def test_maybe_summarize_skips_non_multiple(camp_dir, persistence):
    llm = _fake_llm("Should not appear.")
    s = _make_summarizer(llm, persistence, window=3)
    ran = s.maybe_summarize(turn_number=2)
    assert ran is False
    assert not (camp_dir / "summary.md").exists()


# ---------------------------------------------------------------------------
# Test 6 — LLM receives log content in its messages
# ---------------------------------------------------------------------------

def test_llm_receives_log_content(camp_dir, persistence):
    captured: list[dict] = []

    def backend(messages, tools, system):
        captured.extend(messages)
        return {"text": "ok", "tool_calls": [], "stop_reason": "stop"}

    llm = FakeProviderAdapter(backend=backend)
    s = _make_summarizer(llm, persistence)
    s.summarize_now()

    # Find the user message
    user_msgs = [m for m in captured if m.get("role") == "user"]
    assert user_msgs, "No user message sent to LLM"
    content = user_msgs[0].get("content", "")
    assert "Turn 0" in content
    assert "look around" in content


# ---------------------------------------------------------------------------
# Test 7 — orchestrator calls summarizer after a turn (integration)
# ---------------------------------------------------------------------------

def test_orchestrator_wires_summarizer(ruleset, tmp_path):
    campaign = Campaign(
        id="orch_sum", name="OrcSum", ruleset_id=ruleset.id,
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
    p.init_campaign("orch_sum")
    p.save_campaign(campaign)
    p.save_pc("orch_sum", pc)
    p.save_location("orch_sum", loc)
    p.save_scene("orch_sum", scene)

    def game_backend(messages, tools, system):
        return {"text": "You wander.", "tool_calls": [], "stop_reason": "stop"}

    def sum_backend(messages, tools, system):
        return {"text": "The hero wandered.", "tool_calls": [], "stop_reason": "stop"}

    game_llm = FakeProviderAdapter(backend=game_backend)
    sum_llm = FakeProviderAdapter(backend=sum_backend)

    summarizer = Summarizer(
        llm=sum_llm,
        persistence=p,
        campaign_id="orch_sum",
        window=1,
    )
    orc = Orchestrator(
        llm=game_llm,
        ruleset=ruleset,
        persistence=p,
        campaign_id="orch_sum",
        summarizer=summarizer,
    )

    orc.run_turn("wander", turn_number=1)

    summary_path = tmp_path / "orch_sum" / "summary.md"
    assert summary_path.exists()
    assert "The hero wandered." in summary_path.read_text(encoding="utf-8")
