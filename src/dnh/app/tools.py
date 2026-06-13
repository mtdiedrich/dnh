"""Tool schemas and dispatch for the director LLM."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from dnh.engine.clock import Clock
from dnh.engine.inventory import InventoryManager
from dnh.engine.models import (
    Character, Compulsion, InventoryItem, Memory, Relationship, Ruleset, Scene,
    StatusDuration,
)
from dnh.engine.resolver import CheckResolver
from dnh.engine.rng import RNG
from dnh.engine.status import StatusManager
from dnh.engine.turns import TurnManager


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "request_check",
        "description": "Roll a skill/attribute check for an actor against a difficulty tier.",
        "parameters": {
            "type": "object",
            "properties": {
                "actor": {"type": "string", "description": "Character id"},
                "attribute": {"type": "string"},
                "difficulty_tier": {
                    "type": "string",
                    "enum": ["trivial", "easy", "medium", "hard", "very_hard", "legendary"],
                },
                "skill": {"type": "string"},
                "opposed_by": {"type": "string", "description": "Character id of the opposing actor"},
            },
            "required": ["actor", "attribute", "difficulty_tier"],
            "additionalProperties": False,
        },
    },
    {
        "name": "start_contest",
        "description": "Begin a contested scene with initiative order.",
        "parameters": {
            "type": "object",
            "properties": {
                "participants": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["participants"],
            "additionalProperties": False,
        },
    },
    {
        "name": "end_contest",
        "description": "End the current contest and return to free-roam.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "apply_status",
        "description": "Apply a ruleset-defined status to an actor.",
        "parameters": {
            "type": "object",
            "properties": {
                "actor": {"type": "string"},
                "status_key": {"type": "string"},
                "duration": {
                    "type": "string",
                    "description": "Override duration type: scene, turn, permanent",
                },
            },
            "required": ["actor", "status_key"],
            "additionalProperties": False,
        },
    },
    {
        "name": "modify_resource",
        "description": "Adjust a resource (e.g. hp) by a signed delta.",
        "parameters": {
            "type": "object",
            "properties": {
                "actor": {"type": "string"},
                "resource_key": {"type": "string"},
                "delta": {"type": "integer"},
            },
            "required": ["actor", "resource_key", "delta"],
            "additionalProperties": False,
        },
    },
    {
        "name": "modify_inventory",
        "description": "Add, remove, or transfer an inventory item.",
        "parameters": {
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["add", "remove", "transfer"]},
                "actor": {"type": "string"},
                "item_id": {"type": "string"},
                "item_name": {"type": "string"},
                "qty": {"type": "integer", "default": 1},
                "dst": {"type": "string", "description": "Destination actor id (for transfer)"},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["op", "actor", "item_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "move_actor",
        "description": "Move a character to a new location.",
        "parameters": {
            "type": "object",
            "properties": {
                "actor": {"type": "string"},
                "location": {"type": "string"},
            },
            "required": ["actor", "location"],
            "additionalProperties": False,
        },
    },
    {
        "name": "compel",
        "description": "Trigger a social compulsion on the PC. Engine runs a resist check.",
        "parameters": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Must be 'pc'"},
                "action": {"type": "string"},
                "source_npc": {"type": "string"},
                "attribute_for_resist": {"type": "string"},
            },
            "required": ["target", "action", "source_npc", "attribute_for_resist"],
            "additionalProperties": False,
        },
    },
    {
        "name": "advance_goal",
        "description": "Update progress on an NPC goal.",
        "parameters": {
            "type": "object",
            "properties": {
                "npc": {"type": "string"},
                "goal_id": {"type": "string"},
                "progress_delta": {"type": "number"},
                "note": {"type": "string"},
                "new_state": {"type": "string", "enum": ["active", "completed", "abandoned"]},
            },
            "required": ["npc", "goal_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "advance_time",
        "description": "Advance the in-game clock by a number of segments.",
        "parameters": {
            "type": "object",
            "properties": {
                "amount": {"type": "integer", "description": "Number of time segments to advance"},
            },
            "required": ["amount"],
            "additionalProperties": False,
        },
    },
    {
        "name": "set_relationship",
        "description": "Adjust an NPC relationship axis toward the PC.",
        "parameters": {
            "type": "object",
            "properties": {
                "npc": {"type": "string"},
                "axis": {"type": "string", "enum": ["trust", "fear"]},
                "delta": {"type": "integer"},
            },
            "required": ["npc", "axis", "delta"],
            "additionalProperties": False,
        },
    },
    {
        "name": "remember",
        "description": "Append a fact to an actor's memory.",
        "parameters": {
            "type": "object",
            "properties": {
                "actor": {"type": "string"},
                "fact": {"type": "string"},
            },
            "required": ["actor", "fact"],
            "additionalProperties": False,
        },
    },
    {
        "name": "query_state",
        "description": "Read-only fetch of current game state.",
        "parameters": {
            "type": "object",
            "properties": {
                "scope": {
                    "type": "string",
                    "enum": ["sheet", "scene", "npcs", "location", "clock"],
                },
            },
            "required": ["scope"],
            "additionalProperties": False,
        },
    },
]


def export_schemas() -> list[dict[str, Any]]:
    return list(TOOL_SCHEMAS)


@dataclass
class ToolContext:
    ruleset: Ruleset
    pc: Character
    npcs: dict[str, Character]
    scene: Scene
    clock: Clock
    rng: RNG
    turn_number: int = 0
    current_location_id: str = ""


def _ok(data: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "data": data}


def _err(msg: str) -> dict[str, Any]:
    return {"ok": False, "error": msg}


def _resolve_actor(actor_id: str, ctx: ToolContext) -> Character | None:
    if ctx.pc.id == actor_id:
        return ctx.pc
    return ctx.npcs.get(actor_id)


def _resource_min(ctx: ToolContext, resource_key: str) -> int:
    for rdef in ctx.ruleset.resources:
        if rdef.key == resource_key:
            return rdef.min
    return 0


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------

def _handle_request_check(args: dict, ctx: ToolContext) -> dict:
    actor = _resolve_actor(args["actor"], ctx)
    if actor is None:
        return _err(f"Unknown actor '{args['actor']}'")

    resolver = CheckResolver(ruleset=ctx.ruleset, rng=ctx.rng)
    opposed_by = args.get("opposed_by")

    try:
        if opposed_by:
            opponent = _resolve_actor(opposed_by, ctx)
            if opponent is None:
                return _err(f"Unknown opponent '{opposed_by}'")
            outcome = resolver.opposed(
                actor, args["attribute"],
                opponent, args["attribute"],
                a_skill=args.get("skill"),
            )
            return _ok({
                "winner": outcome.winner,
                "a_total": outcome.a_total,
                "b_total": outcome.b_total,
                "tie": outcome.tie,
            })
        else:
            dc = resolver.dc_for_tier(args["difficulty_tier"])
            outcome = resolver.check(
                actor, args["attribute"], dc, skill=args.get("skill")
            )
            return _ok({
                "success": outcome.success,
                "total": outcome.total,
                "dc": outcome.dc,
                "roll": outcome.roll,
                "modifier": outcome.modifier,
                "breakdown": outcome.breakdown,
            })
    except ValueError as e:
        return _err(str(e))


def _handle_start_contest(args: dict, ctx: ToolContext) -> dict:
    mgr = TurnManager(rng=ctx.rng)
    mgr.begin_contest(ctx.scene, args["participants"])
    return _ok({"turn_order": ctx.scene.turn_order, "contested": True})


def _handle_end_contest(args: dict, ctx: ToolContext) -> dict:
    mgr = TurnManager(rng=ctx.rng)
    mgr.end_contest(ctx.scene)
    return _ok({"contested": False})


def _handle_apply_status(args: dict, ctx: ToolContext) -> dict:
    actor = _resolve_actor(args["actor"], ctx)
    if actor is None:
        return _err(f"Unknown actor '{args['actor']}'")
    duration_override: StatusDuration | None = None
    if "duration" in args and args["duration"]:
        duration_override = StatusDuration(type=args["duration"])
    try:
        StatusManager(ruleset=ctx.ruleset).apply(actor, args["status_key"], duration_override)
    except ValueError as e:
        return _err(str(e))
    return _ok({"actor": actor.id, "status": args["status_key"]})


def _handle_modify_resource(args: dict, ctx: ToolContext) -> dict:
    actor = _resolve_actor(args["actor"], ctx)
    if actor is None:
        return _err(f"Unknown actor '{args['actor']}'")
    key = args["resource_key"]
    if key not in actor.resources:
        # Verify it exists in ruleset
        if not any(r.key == key for r in ctx.ruleset.resources):
            return _err(f"Unknown resource key '{key}'")
        actor.resources[key] = 0
    old = actor.resources[key]
    min_val = _resource_min(ctx, key)
    new = max(min_val, old + args["delta"])
    actor.resources[key] = new
    return _ok({"actor": actor.id, "resource_key": key, "old": old, "new": new})


def _handle_modify_inventory(args: dict, ctx: ToolContext) -> dict:
    actor = _resolve_actor(args["actor"], ctx)
    if actor is None:
        return _err(f"Unknown actor '{args['actor']}'")
    op = args["op"]
    item_id = args["item_id"]
    qty = int(args.get("qty", 1))
    mgr = InventoryManager()
    try:
        if op == "add":
            item_name = args.get("item_name", item_id)
            tags = args.get("tags", [])
            mgr.add(actor, InventoryItem(id=item_id, name=item_name, qty=qty, tags=tags))
            return _ok({"op": "add", "actor": actor.id, "item_id": item_id, "qty": qty})
        elif op == "remove":
            mgr.remove(actor, item_id, qty)
            return _ok({"op": "remove", "actor": actor.id, "item_id": item_id, "qty": qty})
        elif op == "transfer":
            dst_id = args.get("dst")
            if not dst_id:
                return _err("transfer requires 'dst' argument")
            dst = _resolve_actor(dst_id, ctx)
            if dst is None:
                return _err(f"Unknown destination actor '{dst_id}'")
            mgr.transfer(actor, dst, item_id, qty)
            return _ok({"op": "transfer", "src": actor.id, "dst": dst_id, "item_id": item_id, "qty": qty})
        else:
            return _err(f"Unknown inventory op '{op}'")
    except ValueError as e:
        return _err(str(e))


def _handle_move_actor(args: dict, ctx: ToolContext) -> dict:
    actor = _resolve_actor(args["actor"], ctx)
    if actor is None:
        return _err(f"Unknown actor '{args['actor']}'")
    actor.location = args["location"]
    return _ok({"actor": actor.id, "location": actor.location})


def _handle_compel(args: dict, ctx: ToolContext) -> dict:
    source_id = args["source_npc"]
    npc = ctx.npcs.get(source_id)
    if npc is None:
        return _err(f"Unknown NPC '{source_id}'")

    attr_resist = args["attribute_for_resist"]
    resolver = CheckResolver(ruleset=ctx.ruleset, rng=ctx.rng)

    # NPC uses their social action skill (persuasion) vs PC's resist attribute
    social_skill = ctx.ruleset.social.actions[0] if ctx.ruleset.social.actions else None
    # Use persuasion if available, else bare attribute roll
    npc_skill = "persuasion" if social_skill and "persuasion" in (npc.skills or {}) else None

    outcome = resolver.opposed(
        npc, "cha",
        ctx.pc, attr_resist,
        a_skill=npc_skill,
    )
    resisted = outcome.winner == ctx.pc.id

    compulsion_id: str | None = None
    if not resisted:
        compulsion_id = f"cmp_{uuid.uuid4().hex[:8]}"
        ctx.pc.compulsions.append(Compulsion(
            id=compulsion_id,
            action=args["action"],
            source=source_id,
            until={"type": "fulfilled"},
            intensity="strong",
        ))

    return _ok({"resisted": resisted, "compulsion_id": compulsion_id})


def _handle_advance_goal(args: dict, ctx: ToolContext) -> dict:
    npc = ctx.npcs.get(args["npc"])
    if npc is None:
        return _err(f"Unknown NPC '{args['npc']}'")
    goal = next((g for g in npc.goals if g.id == args["goal_id"]), None)
    if goal is None:
        return _err(f"Goal '{args['goal_id']}' not found on NPC '{args['npc']}'")
    delta = float(args.get("progress_delta", 0.0))
    goal.progress = min(1.0, max(0.0, goal.progress + delta))
    if "new_state" in args and args["new_state"]:
        goal.state = args["new_state"]
    return _ok({"goal_id": goal.id, "progress": goal.progress, "state": goal.state})


def _handle_advance_time(args: dict, ctx: ToolContext) -> dict:
    ctx.clock.advance(int(args["amount"]))
    t = ctx.clock.now()
    return _ok({"day": t.day, "segment": t.segment})


def _handle_set_relationship(args: dict, ctx: ToolContext) -> dict:
    npc = ctx.npcs.get(args["npc"])
    if npc is None:
        return _err(f"Unknown NPC '{args['npc']}'")
    axis = args["axis"]
    delta = int(args["delta"])
    if "pc" not in npc.relationships:
        npc.relationships["pc"] = Relationship()
    rel = npc.relationships["pc"]
    if axis == "trust":
        rel.trust += delta
    elif axis == "fear":
        rel.fear += delta
    else:
        return _err(f"Unknown relationship axis '{axis}'")
    return _ok({"npc": npc.id, "axis": axis, "value": getattr(rel, axis)})


def _handle_remember(args: dict, ctx: ToolContext) -> dict:
    actor = _resolve_actor(args["actor"], ctx)
    if actor is None:
        return _err(f"Unknown actor '{args['actor']}'")
    actor.memory.append(Memory(turn=ctx.turn_number, fact=args["fact"]))
    return _ok({"actor": actor.id, "fact": args["fact"]})


def _handle_query_state(args: dict, ctx: ToolContext) -> dict:
    scope = args["scope"]
    if scope == "sheet":
        return _ok(ctx.pc.model_dump())
    if scope == "scene":
        return _ok(ctx.scene.model_dump())
    if scope == "npcs":
        return _ok({"npcs": [n.model_dump() for n in ctx.npcs.values()]})
    if scope == "location":
        return _ok({"location_id": ctx.current_location_id})
    if scope == "clock":
        t = ctx.clock.now()
        return _ok({"day": t.day, "segment": t.segment})
    return _err(f"Unknown scope '{scope}'")


_HANDLERS = {
    "request_check": _handle_request_check,
    "start_contest": _handle_start_contest,
    "end_contest": _handle_end_contest,
    "apply_status": _handle_apply_status,
    "modify_resource": _handle_modify_resource,
    "modify_inventory": _handle_modify_inventory,
    "move_actor": _handle_move_actor,
    "compel": _handle_compel,
    "advance_goal": _handle_advance_goal,
    "advance_time": _handle_advance_time,
    "set_relationship": _handle_set_relationship,
    "remember": _handle_remember,
    "query_state": _handle_query_state,
}


def execute_tool(name: str, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    handler = _HANDLERS.get(name)
    if handler is None:
        return _err(f"Unknown tool '{name}'")
    try:
        return handler(args, ctx)
    except Exception as e:
        return _err(f"Tool '{name}' raised: {e}")
