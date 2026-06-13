# Spec: Phase 7 — Wire NpcScheduler into Orchestrator

## Goal
Call `NpcScheduler.resolve_presence()` at turn start to refresh which NPCs are in the scene, and call `advance_goals()` at turn end to lazily tick NPC goal progress each turn.

## Current behavior
`Orchestrator.run_turn()` loads `scene.present` from disk and uses it verbatim. `NpcScheduler` is implemented but never called from the turn loop.

## Target behavior
1. At turn start: load all persisted NPCs, call `resolve_presence(location, all_npcs, game_time)` to recompute `scene.present` (PC always included), build the `npcs` dict from only those present.
2. At turn end (after autosave): call `advance_goals(npc, elapsed_segments=1)` on each present NPC, apply progress updates, re-save NPCs with updated goals.

## Files to change
- **MODIFY** `src/dnh/app/orchestrator.py` — add scheduler import, presence resolution, goal advancement
- **MODIFY** `tests/app/test_orchestrator.py` — add tests 8, 9, 10

## Step-by-step

### orchestrator.py — turn start

```python
from dnh.engine.scheduler import NpcScheduler

# inside run_turn(), after loading campaign/pc/scene/location:
scheduler = NpcScheduler()
all_npc_ids = p.list_npcs(cid)
all_npcs = [p.load_npc(cid, nid) for nid in all_npc_ids]
npc_ids_present = scheduler.resolve_presence(location, all_npcs, campaign.game_time)
scene.present = [pc.id] + npc_ids_present
npcs = {nid: next(n for n in all_npcs if n.id == nid) for nid in npc_ids_present}
```

### orchestrator.py — turn end (after autosave block)

```python
for npc in npcs.values():
    updates = scheduler.advance_goals(npc, elapsed_segments=1)
    for upd in updates:
        for goal in npc.goals:
            if goal.id == upd["goal_id"]:
                goal.progress = upd["new_progress"]
    if updates:
        p.save_npc(cid, npc)
```

## Test plan

- **test_scheduler_resolves_presence** — NPC scheduled for morning at loc_mall, game time morning → in scene.present
- **test_scheduler_excludes_absent_npc** — NPC scheduled for evening, game time morning → not in scene.present
- **test_goal_advancement_after_turn** — NPC with active goal progress=0.0 → after run_turn, reloaded npc has progress=0.05

## Out of scope
- Dynamic elapsed_segments based on advance_time calls within the turn
- Summarization, FastAPI, frontend
