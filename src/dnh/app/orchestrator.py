"""Director orchestration loop — one player turn end-to-end."""
from __future__ import annotations

import json
import logging
import pathlib
from dataclasses import dataclass, field
from typing import Callable, Any

logger = logging.getLogger("dnh.orchestrator")

from dnh.engine.models import Character, Ruleset, Scene
from dnh.engine.clock import Clock
from dnh.engine.persistence import Persistence
from dnh.engine.rng import RNG
from dnh.engine.scheduler import NpcScheduler
from dnh.engine.status import StatusManager
from dnh.engine.validator import Validator
from dnh.llm.client import LLM, Message, ToolCall
from dnh.app.tools import ToolContext, execute_tool, export_schemas
from dnh.app.context import build_director_context
from dnh.app.summarize import Summarizer


@dataclass
class TurnResult:
    narration: str
    tool_log: list[dict]
    new_scene: Scene
    turn_number: int


_FALLBACK_NARRATION = "The scene hangs in suspension — the director has run out of time."


class Orchestrator:
    def __init__(
        self,
        *,
        llm: LLM,
        ruleset: Ruleset,
        persistence: Persistence,
        campaign_id: str,
        max_tool_rounds: int = 10,
        recent_log_window: int = 8,
        on_token: Callable[[str], None] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
        summarizer: Summarizer | None = None,
    ) -> None:
        self._llm = llm
        self._ruleset = ruleset
        self._persistence = persistence
        self._campaign_id = campaign_id
        self._max_tool_rounds = max_tool_rounds
        self._recent_log_window = recent_log_window
        self._on_token = on_token
        self._on_reasoning = on_reasoning
        self._validator = Validator()
        self._summarizer = summarizer

    def run_turn(self, player_input: str, turn_number: int = 0) -> TurnResult:
        p = self._persistence
        cid = self._campaign_id

        # --- 1. Load state ---
        campaign = p.load_campaign(cid)
        pc = p.load_pc(cid)
        scene = p.load_scene(cid)

        location_id = scene.location
        try:
            location = p.load_location(cid, location_id)
        except FileNotFoundError:
            from dnh.engine.models import Location
            location = Location(id=location_id, name=location_id)

        # Resolve presence via scheduler (refreshes from schedule/location field)
        scheduler = NpcScheduler()
        all_npc_ids = p.list_npcs(cid)
        all_npcs = []
        for nid in all_npc_ids:
            try:
                all_npcs.append(p.load_npc(cid, nid))
            except FileNotFoundError:
                pass
        npc_ids_present = scheduler.resolve_presence(location, all_npcs, campaign.game_time)
        scene.present = [pc.id] + npc_ids_present
        npcs: dict[str, Character] = {
            nid: next(n for n in all_npcs if n.id == nid)
            for nid in npc_ids_present
        }

        clock = Clock(campaign.game_time)

        summary = ""
        summary_path = p.campaign_dir(cid) / "summary.md"
        if summary_path.exists():
            summary = summary_path.read_text(encoding="utf-8")

        recent_log: list[dict] = []
        log_path = p.campaign_dir(cid) / "log.jsonl"
        if log_path.exists():
            lines = log_path.read_text(encoding="utf-8").strip().splitlines()
            for line in lines[-self._recent_log_window:]:
                try:
                    recent_log.append(json.loads(line))
                except json.JSONDecodeError:
                    pass

        # --- 2. Build ToolContext ---
        rng = RNG(seed=campaign.rng_seed, cursor=campaign.rng_cursor)
        ctx = ToolContext(
            ruleset=self._ruleset,
            pc=pc,
            npcs=npcs,
            scene=scene,
            clock=clock,
            rng=rng,
            turn_number=turn_number,
            current_location_id=location_id,
        )

        # --- 3. Assemble director context ---
        system_prompt, messages = build_director_context(
            ruleset=self._ruleset,
            pc=pc,
            scene=scene,
            location=location,
            present_npcs=list(npcs.values()),
            recent_log=recent_log,
            summary=summary,
            player_input=player_input,
            game_time=campaign.game_time,
        )

        # --- 4. Director tool loop ---
        narration, tool_log = self._tool_loop(messages, system_prompt, ctx)

        # --- 5. NPC actor passes (contested) ---
        if scene.contested:
            for actor_id in scene.turn_order:
                if actor_id == pc.id:
                    continue
                npc = npcs.get(actor_id)
                if npc is None:
                    continue
                npc_text = self._npc_pass(npc, ctx)
                if npc_text:
                    narration = narration + "\n\n" + npc_text if narration else npc_text

        # --- 6. Tick scene-scoped statuses ---
        sm = StatusManager(ruleset=self._ruleset)
        sm.tick(pc, "scene")
        for npc in npcs.values():
            sm.tick(npc, "scene")

        # --- 7. Append log ---
        log_entry: dict[str, Any] = {
            "turn": turn_number,
            "player_input": player_input,
            "tool_log": tool_log,
            "narration": narration,
            "scene_snapshot": scene.model_dump(),
        }
        p.append_log(cid, log_entry)

        # --- 8. Autosave ---
        campaign.rng_cursor = rng.cursor
        campaign.game_time = clock.now()
        p.save_campaign(campaign)
        p.save_pc(cid, pc)
        for npc in npcs.values():
            p.save_npc(cid, npc)
        p.save_scene(cid, scene)

        # --- 9. Lazy goal advancement (1 segment per turn) ---
        for npc in npcs.values():
            updates = scheduler.advance_goals(npc, elapsed_segments=1)
            if updates:
                for upd in updates:
                    for goal in npc.goals:
                        if goal.id == upd["goal_id"]:
                            goal.progress = upd["new_progress"]
                p.save_npc(cid, npc)

        # --- 10. Rolling summarization ---
        if self._summarizer is not None:
            self._summarizer.maybe_summarize(turn_number)

        return TurnResult(
            narration=narration,
            tool_log=tool_log,
            new_scene=scene,
            turn_number=turn_number,
        )

    def _tool_loop(
        self,
        messages: list[Message],
        system_prompt: str,
        ctx: ToolContext,
    ) -> tuple[str, list[dict]]:
        tools = export_schemas()
        tool_log: list[dict] = []
        narration = ""

        for _round in range(self._max_tool_rounds + 1):
            logger.info("tool loop round %d: calling LLM (%d msgs, %d tools)…",
                        _round, len(messages), len(tools))
            turn = self._llm.turn(messages, tools, system_prompt, self._on_token, self._on_reasoning)
            logger.info("tool loop round %d: LLM returned %d tool call(s), %d chars text",
                        _round, len(turn.tool_calls), len(turn.text or ""))

            if not turn.tool_calls:
                narration = turn.text or ""
                break

            # Append assistant message with tool calls
            assistant_msg: Message = {
                "role": "assistant",
                "content": turn.text or "",
                "tool_calls": [
                    {
                        "id": tc.id or tc.name,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.args, separators=(",", ":")),
                        },
                    }
                    for tc in turn.tool_calls
                ],
            }
            messages.append(assistant_msg)

            for tc in turn.tool_calls:
                # Soft-validate — log error but still dispatch
                try:
                    self._validator.validate_tool_call({"name": tc.name, "args": tc.args})
                except ValueError:
                    pass

                result = execute_tool(tc.name, tc.args, ctx)
                tool_log.append({
                    "tool_call_id": tc.id or tc.name,
                    "name": tc.name,
                    "args": tc.args,
                    "result": result,
                })

                tool_msg: Message = {
                    "role": "tool",
                    "name": tc.name,
                    "tool_call_id": tc.id or tc.name,
                    "content": json.dumps(result, separators=(",", ":"), sort_keys=True),
                }
                messages.append(tool_msg)

            if _round >= self._max_tool_rounds:
                narration = _FALLBACK_NARRATION
                break

        return narration, tool_log

    def _npc_pass(self, npc: Character, ctx: ToolContext) -> str:
        npc_system = (
            f"You are {npc.name}, pursuing your goals. "
            "Act through tool calls only. Choose actions that serve your highest-priority active goal."
        )
        npc_messages: list[Message] = [
            {"role": "system", "name": "npc_sheet", "content": json.dumps(npc.model_dump())},
            {"role": "user", "content": f"It is {npc.name}'s turn. Take your action."},
        ]
        narration, _ = self._tool_loop(list(npc_messages), npc_system, ctx)
        return narration
