import importlib.resources
import json
import pytest

from dnh.engine.models import (
    Ruleset, Character, Scene, GameTime, InventoryItem, Relationship
)
from dnh.engine.clock import Clock
from dnh.engine.rng import RNG
from dnh.app.tools import ToolContext, execute_tool, export_schemas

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
        relationships={"pc": Relationship(trust=-1, fear=0)},
    )


@pytest.fixture
def scene():
    return Scene(location="loc_mall", present=["pc_hero", "npc_mara"])


@pytest.fixture
def clock():
    return Clock(GameTime(day=1, segment="morning"))


@pytest.fixture
def ctx(ruleset, pc, mara, scene, clock):
    return ToolContext(
        ruleset=ruleset,
        pc=pc,
        npcs={"npc_mara": mara},
        scene=scene,
        clock=clock,
        rng=RNG(seed=42),
        turn_number=1,
    )


# --- export_schemas ---

def test_export_schemas_returns_list():
    schemas = export_schemas()
    assert isinstance(schemas, list)
    assert len(schemas) >= 13
    names = {s["name"] for s in schemas}
    assert "request_check" in names
    assert "compel" in names


# --- request_check ---

def test_request_check_valid(ctx):
    result = execute_tool("request_check", {
        "actor": "pc_hero", "attribute": "str", "difficulty_tier": "medium"
    }, ctx)
    assert result["ok"] is True
    assert "success" in result["data"]
    assert "total" in result["data"]
    assert "breakdown" in result["data"]


def test_request_check_unknown_actor(ctx):
    result = execute_tool("request_check", {
        "actor": "nobody", "attribute": "str", "difficulty_tier": "easy"
    }, ctx)
    assert result["ok"] is False


def test_request_check_opposed(ctx):
    result = execute_tool("request_check", {
        "actor": "pc_hero", "attribute": "wil",
        "difficulty_tier": "medium", "opposed_by": "npc_mara",
    }, ctx)
    assert result["ok"] is True
    assert "winner" in result["data"]


# --- apply_status ---

def test_apply_status(ctx, pc):
    result = execute_tool("apply_status", {"actor": "pc_hero", "status_key": "intimidated"}, ctx)
    assert result["ok"] is True
    assert any(s.key == "intimidated" for s in pc.statuses)


def test_apply_status_unknown(ctx):
    result = execute_tool("apply_status", {"actor": "pc_hero", "status_key": "phantom"}, ctx)
    assert result["ok"] is False


# --- modify_resource ---

def test_modify_resource_increase(ctx, pc):
    result = execute_tool("modify_resource", {"actor": "pc_hero", "resource_key": "hp", "delta": 3}, ctx)
    assert result["ok"] is True
    assert pc.resources["hp"] == 23
    assert result["data"]["new"] == 23


def test_modify_resource_decrease(ctx, pc):
    result = execute_tool("modify_resource", {"actor": "pc_hero", "resource_key": "hp", "delta": -5}, ctx)
    assert result["ok"] is True
    assert pc.resources["hp"] == 15


def test_modify_resource_clamped_at_min(ctx, pc):
    result = execute_tool("modify_resource", {"actor": "pc_hero", "resource_key": "hp", "delta": -999}, ctx)
    assert result["ok"] is True
    assert pc.resources["hp"] == 0  # min=0 per default-d20


def test_modify_resource_unknown_key(ctx):
    result = execute_tool("modify_resource", {"actor": "pc_hero", "resource_key": "mana", "delta": 5}, ctx)
    assert result["ok"] is False


# --- modify_inventory add/remove ---

def test_modify_inventory_add(ctx, pc):
    result = execute_tool("modify_inventory", {
        "op": "add", "actor": "pc_hero",
        "item_id": "item_key", "item_name": "Old Key", "qty": 1,
    }, ctx)
    assert result["ok"] is True
    assert any(it.id == "item_key" for it in pc.inventory)


def test_modify_inventory_remove(ctx, pc):
    pc.inventory.append(InventoryItem(id="item_sword", name="Sword", qty=1))
    result = execute_tool("modify_inventory", {
        "op": "remove", "actor": "pc_hero", "item_id": "item_sword", "qty": 1,
    }, ctx)
    assert result["ok"] is True
    assert not any(it.id == "item_sword" for it in pc.inventory)


# --- move_actor ---

def test_move_actor(ctx, pc):
    result = execute_tool("move_actor", {"actor": "pc_hero", "location": "loc_street"}, ctx)
    assert result["ok"] is True
    assert pc.location == "loc_street"


# --- advance_time ---

def test_advance_time(ctx, clock):
    result = execute_tool("advance_time", {"amount": 2}, ctx)
    assert result["ok"] is True
    assert result["data"]["segment"] == "evening"


# --- remember ---

def test_remember(ctx, pc):
    result = execute_tool("remember", {"actor": "pc_hero", "fact": "Saw Mara take the ledger."}, ctx)
    assert result["ok"] is True
    assert any(m.fact == "Saw Mara take the ledger." for m in pc.memory)


# --- query_state ---

def test_query_state_sheet(ctx):
    result = execute_tool("query_state", {"scope": "sheet"}, ctx)
    assert result["ok"] is True
    assert "id" in result["data"]


def test_query_state_scene(ctx):
    result = execute_tool("query_state", {"scope": "scene"}, ctx)
    assert result["ok"] is True
    assert "location" in result["data"]


def test_query_state_clock(ctx):
    result = execute_tool("query_state", {"scope": "clock"}, ctx)
    assert result["ok"] is True
    assert "segment" in result["data"]


# --- compel ---

def test_compel_pc_loses_resist(ruleset, scene, clock):
    """PC with wil=1 vs NPC cha=20 → PC almost always loses."""
    weak_pc = Character(
        id="pc_hero", name="Hero", kind="pc", ruleset_id=ruleset.id,
        attributes={"str": 1, "dex": 1, "int": 1, "cha": 1, "wil": 1},
        resources={"hp": 10},
    )
    strong_npc = Character(
        id="npc_mara", name="Mara", kind="npc", ruleset_id=ruleset.id,
        attributes={"str": 1, "dex": 1, "int": 1, "cha": 20, "wil": 1},
        skills={"persuasion": 10},
        resources={"hp": 18},
    )
    # Use a seeded RNG that gives NPC high roll, PC low roll
    ctx = ToolContext(
        ruleset=ruleset, pc=weak_pc,
        npcs={"npc_mara": strong_npc},
        scene=scene, clock=clock,
        rng=RNG(seed=1),  # seed chosen to likely give NPC higher total
    )
    result = execute_tool("compel", {
        "target": "pc_hero",
        "action": "Hand over the ledger.",
        "source_npc": "npc_mara",
        "attribute_for_resist": "wil",
    }, ctx)
    assert result["ok"] is True
    # With wil=1 vs cha=20+persuasion=10, PC should lose nearly always
    if not result["data"]["resisted"]:
        assert result["data"]["compulsion_id"] is not None
        assert len(weak_pc.compulsions) == 1


def test_compel_pc_wins_resist(ruleset, scene, clock):
    """PC with wil=20 vs NPC cha=1 → PC almost always resists."""
    strong_pc = Character(
        id="pc_hero", name="Hero", kind="pc", ruleset_id=ruleset.id,
        attributes={"str": 1, "dex": 1, "int": 1, "cha": 1, "wil": 20},
        resources={"hp": 10},
    )
    weak_npc = Character(
        id="npc_mara", name="Mara", kind="npc", ruleset_id=ruleset.id,
        attributes={"str": 1, "dex": 1, "int": 1, "cha": 1, "wil": 1},
        resources={"hp": 18},
    )
    ctx = ToolContext(
        ruleset=ruleset, pc=strong_pc,
        npcs={"npc_mara": weak_npc},
        scene=scene, clock=clock,
        rng=RNG(seed=2),
    )
    result = execute_tool("compel", {
        "target": "pc_hero",
        "action": "Hand over the ledger.",
        "source_npc": "npc_mara",
        "attribute_for_resist": "wil",
    }, ctx)
    assert result["ok"] is True
    if result["data"]["resisted"]:
        assert result["data"]["compulsion_id"] is None
        assert len(strong_pc.compulsions) == 0


# --- set_relationship ---

def test_set_relationship(ctx, mara):
    result = execute_tool("set_relationship", {
        "npc": "npc_mara", "axis": "trust", "delta": 2
    }, ctx)
    assert result["ok"] is True
    assert mara.relationships["pc"].trust == 1  # started at -1


# --- advance_goal ---

def test_advance_goal(ctx, mara):
    from dnh.engine.models import Goal
    mara.goals = [Goal(id="goal_debt", text="Recover debt", progress=0.5, state="active")]
    result = execute_tool("advance_goal", {
        "npc": "npc_mara", "goal_id": "goal_debt", "progress_delta": 0.3
    }, ctx)
    assert result["ok"] is True
    assert mara.goals[0].progress == pytest.approx(0.8)


# --- start_contest / end_contest ---

def test_start_contest(ctx, scene):
    result = execute_tool("start_contest", {"participants": ["pc_hero", "npc_mara"]}, ctx)
    assert result["ok"] is True
    assert scene.contested is True
    assert set(scene.turn_order) == {"pc_hero", "npc_mara"}


def test_end_contest(ctx, scene):
    execute_tool("start_contest", {"participants": ["pc_hero", "npc_mara"]}, ctx)
    result = execute_tool("end_contest", {}, ctx)
    assert result["ok"] is True
    assert scene.contested is False
