# Spec: feat/phase-5-orchestrator — Director Orchestration Loop

## Goal
Implement `Orchestrator` in `src/dnh/app/orchestrator.py` that drives one complete player turn: loads game state, calls the LLM director in a tool loop, runs NPC actor passes for contested scenes, ticks statuses, appends to the log, autosaves, and returns a `TurnResult`.

## Current behavior
N/A — new feature.

## Target behavior
`Orchestrator.run_turn(player_input, turn_number)` executes the following steps:

1. **Load state** — loads campaign, PC, all NPCs (from scene.present), location, scene, and reads `summary.md` if it exists.
2. **Build ToolContext** — constructs `ToolContext` from loaded state including `RNG(seed, cursor)`.
3. **Build director context** — calls `build_director_context(...)` to get `(system_prompt, messages)`.
4. **Director tool loop** — iterates up to `max_tool_rounds`:
   - Calls `llm.turn(messages, tools, system_prompt, on_token)`.
   - If `turn.tool_calls` is non-empty:
     - Appends an assistant message (with tool calls) to messages.
     - For each tool call: validates via `Validator.validate_tool_call`, executes via `execute_tool`, logs the result, appends tool result message.
     - Calls LLM again.
   - If round limit is exceeded, breaks and uses a fallback narration message.
   - When tool_calls is empty, collects `turn.text` as narration.
5. **NPC actor passes** (contested only) — if `scene.contested`, each NPC in `scene.turn_order` (excluding the PC) gets its own LLM call with a goal-oriented system prompt. NPC narration is concatenated.
6. **Status tick** — ticks `"scene"`-scoped statuses on PC and all present NPCs via `StatusManager.tick`.
7. **Append log** — appends a JSON entry to `log.jsonl` with keys: `turn`, `player_input`, `tool_log`, `narration`, `scene_snapshot`.
8. **Autosave** — saves campaign (with updated `rng_cursor`), PC, all present NPCs, and scene.
9. **Return TurnResult** — `narration`, `tool_log`, `new_scene`, `turn_number`.

## Files to change
- **CREATE** `src/dnh/app/orchestrator.py` — `TurnResult` dataclass + `Orchestrator` class
- **CREATE** `tests/app/test_orchestrator.py` — 7 test cases

## Step-by-step instructions

### 1. `src/dnh/app/orchestrator.py`

```python
@dataclass
class TurnResult:
    narration: str
    tool_log: list[dict]
    new_scene: Scene
    turn_number: int

class Orchestrator:
    def __init__(self, *, llm, ruleset, persistence, campaign_id,
                 max_tool_rounds=10, recent_log_window=8, on_token=None): ...
    def run_turn(self, player_input: str, turn_number: int = 0) -> TurnResult: ...
    def _tool_loop(self, messages, system_prompt, ctx) -> tuple[str, list[dict]]: ...
    def _npc_pass(self, npc, ctx) -> str: ...
```

### 2. Tool loop message formats

Assistant message:
```python
{
    "role": "assistant",
    "content": turn.text or "",
    "tool_calls": [
        {"id": tc.id or tc.name, "type": "function",
         "function": {"name": tc.name, "arguments": json.dumps(tc.args, separators=(",", ":"))}}
        for tc in turn.tool_calls
    ],
}
```

Tool result message:
```python
{
    "role": "tool",
    "name": tc.name,
    "tool_call_id": tc.id or tc.name,
    "content": json.dumps(result, separators=(",", ":"), sort_keys=True),
}
```

### 3. Validator: soft validation (log warning, don't abort)
If `Validator.validate_tool_call` raises, log the error in the tool log but still execute the tool — the handler will return `{"ok": False, "error": ...}` for truly bad calls.

### 4. NPC system prompt
```python
npc_system = (
    f"You are {npc.name}, pursuing your goals. "
    "Act through tool calls only. Choose actions that serve your highest-priority active goal."
)
npc_messages = [
    {"role": "system", "name": "npc_sheet", "content": json.dumps(npc.model_dump())},
    {"role": "user", "content": f"It is {npc.name}'s turn. Take your action."},
]
```

### 5. Status tick
After all LLM passes, tick `"scene"` scope on all actors (PC + present NPCs).

### 6. Log entry
```python
entry = {
    "turn": turn_number,
    "player_input": player_input,
    "tool_log": tool_log,
    "narration": narration,
    "scene_snapshot": scene.model_dump(),
}
```

### 7. Recent log window
Load last `recent_log_window` lines from `log.jsonl` for context assembly. If file doesn't exist, use empty list.

### 8. Summary
Load `campaigns/{id}/summary.md` if it exists, otherwise use empty string.

## Test plan (tests/app/test_orchestrator.py)

1. **free_roam_narration_only** — FakeProvider emits `text="You look around."`, no tool calls. Asserts `result.narration` == text, `result.tool_log` == [].
2. **single_tool_call_then_narration** — Turn 1: `move_actor(pc_hero, loc_street)`. Turn 2: `text="You step outside."`. Asserts narration, pc.location, len(tool_log)==1.
3. **tool_call_updates_persisted** — Same as #2 but reloads PC from persistence after run_turn and checks location.
4. **log_jsonl_appended** — After run_turn, reads log.jsonl and asserts one line with correct turn/player_input.
5. **status_tick_after_turn** — Applies `"intimidated"` to PC before run_turn. Asserts PC has no statuses after run_turn.
6. **contested_npc_pass** — PC turn: `start_contest(["pc_hero","npc_mara"])` then `text="Contest begins."`. NPC turn: `text="Mara steps forward."`. Asserts both texts in narration, `scene.contested==True`.
7. **max_tool_rounds_guard** — Backend always returns tool calls. After `max_tool_rounds`, loop breaks; non-empty narration returned.

## Out of scope
- Summarization (Phase 8)
- FastAPI wiring (Phase 9)
- NPC scheduler (Phase 7)
