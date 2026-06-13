# Spec: Phase 2 — Engine Services

## Goal
Implement all deterministic engine services (RNG, resolver, inventory, status, clock, turns, persistence, scheduler) with no LLM dependency, fully unit-tested.

## Current behavior
N/A — new feature.

## Files to create/modify

| File | Action |
|---|---|
| `pyproject.toml` | Remove `anthropic>=0.30` dependency |
| `src/dnh/engine/rng.py` | RollResult + RNG with seeded deterministic replay |
| `src/dnh/engine/resolver.py` | CheckResolver, CheckOutcome, OpposedOutcome |
| `src/dnh/engine/turns.py` | TurnManager — initiative + turn order |
| `src/dnh/engine/inventory.py` | InventoryManager — add/remove/transfer |
| `src/dnh/engine/status.py` | StatusManager — apply/tick/effective_modifier |
| `src/dnh/engine/clock.py` | Clock — segment-based time advancement |
| `src/dnh/engine/scheduler.py` | NpcScheduler — presence + lazy goal progress |
| `src/dnh/engine/persistence.py` | Persistence — JSON file I/O for all campaign data |
| `worlds/example/loc_riverside_mall.json` | Create example location |
| `worlds/example/loc_street.json` | Create example location |
| `worlds/example/npc_mara.json` | Create example NPC |

## Out of scope
- LLM integration (Phase 4)
- FastAPI endpoints (Phase 9)
- Tool schema/dispatch (Phase 3)
