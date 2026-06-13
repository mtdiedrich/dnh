"""Context assembler — builds the LLM message list for a director turn."""
from __future__ import annotations

import json
from typing import Any

from dnh.engine.models import Character, GameTime, Location, Ruleset, Scene
from dnh.llm.client import Message


def _ruleset_summary(ruleset: Ruleset) -> str:
    attrs = ", ".join(f"{a.key} ({a.name})" for a in ruleset.attributes)
    skills = ", ".join(f"{s.key} ({s.name})" for s in ruleset.skills)
    ladder = ", ".join(f"{k}={v}" for k, v in ruleset.difficulty_ladder.model_dump().items())
    social = (
        f"Social actions: {', '.join(ruleset.social.actions)}. "
        f"Resist attribute: {ruleset.social.resist_attribute}."
    )
    return (
        f"Ruleset: {ruleset.name}\n"
        f"Attributes: {attrs}\n"
        f"Skills: {skills}\n"
        f"Difficulty ladder: {ladder}\n"
        f"{social}"
    )


def _npc_summary(npc: Character) -> str:
    goals = "\n".join(
        f"  - [{g.state}] {g.text} (progress {g.progress:.0%})"
        for g in npc.goals
        if g.state == "active"
    )
    memory = "\n".join(f"  - Turn {m.turn}: {m.fact}" for m in npc.memory[-5:])
    rel = npc.relationships.get("pc")
    rel_str = f"trust={rel.trust}, fear={rel.fear}" if rel else "none"
    parts = [f"NPC: {npc.name} (id={npc.id})"]
    if npc.profile:
        parts.append(f"Profile: {npc.profile}")
    if goals:
        parts.append(f"Active goals:\n{goals}")
    if memory:
        parts.append(f"Memory:\n{memory}")
    parts.append(f"Relationship to PC: {rel_str}")
    return "\n".join(parts)


def build_director_context(
    *,
    ruleset: Ruleset,
    pc: Character,
    scene: Scene,
    location: Location,
    present_npcs: list[Character],
    recent_log: list[dict],
    summary: str,
    player_input: str,
    game_time: GameTime,
) -> tuple[str, list[Message]]:
    system_prompt = (
        "You are the director, narrator, and mind of every NPC in this RPG. "
        "You may only change the world through tool calls. "
        "Free narration never changes state. "
        "You must not invent outcomes — use tools to resolve them. "
        "Describe results in second person from the player's perspective.\n\n"
        + _ruleset_summary(ruleset)
        + f"\n\nCurrent time: Day {game_time.day}, {game_time.segment}."
    )

    messages: list[Message] = []

    # PC sheet
    messages.append({
        "role": "system",
        "name": "pc_sheet",
        "content": json.dumps(pc.model_dump(), indent=2),
    })

    # Scene + location
    scene_content = (
        f"Location: {location.name}\n{location.description}\n\n"
        f"Present: {', '.join(scene.present)}\n"
        f"Contested: {scene.contested}"
    )
    messages.append({"role": "system", "name": "scene", "content": scene_content})

    # NPCs
    for npc in present_npcs:
        messages.append({
            "role": "system",
            "name": f"npc_{npc.id}",
            "content": _npc_summary(npc),
        })

    # History summary
    if summary:
        messages.append({"role": "system", "name": "history_summary", "content": summary})

    # Recent log entries as user/assistant turns
    for entry in recent_log:
        messages.append({"role": "user", "content": entry.get("player_input", "")})
        messages.append({"role": "assistant", "content": entry.get("narration", "")})

    # Current player input
    messages.append({"role": "user", "content": player_input})

    return system_prompt, messages
