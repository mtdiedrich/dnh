# Spec: Phase 1 — Data Models & Ruleset/Character Validation

## Goal
Define all Pydantic v2 data models and a Validator class for the LLM-piloted RPG engine, plus the default d20 ruleset JSON.

## Current behavior
N/A — new feature.

## Target behavior
- `src/dnh/engine/models.py` exports all game data models as Pydantic BaseModel subclasses.
- `src/dnh/engine/validator.py` exports a `Validator` class with three methods: `validate_ruleset`, `validate_character`, `validate_tool_call`.
- `rulesets/default-d20.json` contains the full default ruleset per spec §5.1.
- All models are fully serializable to/from JSON.

## Files to change

| File | Action |
|---|---|
| `pyproject.toml` | Add production deps: pydantic, anthropic, fastapi, uvicorn, sse-starlette |
| `src/dnh/engine/__init__.py` | Create (empty) |
| `src/dnh/engine/models.py` | Create — all Pydantic models |
| `src/dnh/engine/validator.py` | Create — Validator class |
| `rulesets/default-d20.json` | Create — default d20 ruleset |
| `tests/engine/__init__.py` | Create (empty) |
| `tests/engine/test_models.py` | Create — model parse/serialize tests |
| `tests/engine/test_validator.py` | Create — validator tests |

## Models

### Ruleset hierarchy
- `DiceConfig(expression: str)`
- `AttributeDef(key, name)`
- `SkillDef(key, name, attribute)`
- `DifficultyLadder(trivial=5, easy=10, medium=15, hard=20, very_hard=25, legendary=30)`
- `ResolutionConfig(type, success_rule, opposed_rule, tie)`
- `ResourceDef(key, name, default, min=0)`
- `StatusModifier(target, delta)`
- `StatusDuration(type, value=None)` — type in {scene, turn, permanent, duration}
- `StatusDef(key, name, modifiers=[], duration)`
- `SocialConfig(actions, resist_attribute, resist_window="at_compulsion")`
- `Ruleset(id, name, dice, attributes, modifier_formula, skills, difficulty_ladder, resolution, resources, statuses, social)`

### Character hierarchy
- `InventoryItem(id, name, qty=1, tags=[])`
- `ActiveStatus(key, duration_override=None)`
- `Goal(id, text, priority=1, progress=0.0, state="active")`
- `ScheduleEntry(when, location)`
- `Memory(turn, fact)`
- `Relationship(trust=0, fear=0)`
- `Compulsion(id, action, source, until: dict, intensity="strong")`
- `Character(id, name, kind, ruleset_id, attributes, skills, resources, inventory, statuses, location, profile, goals, schedule, memory, relationships, compulsions)`

### World
- `WorldObject(id, name, interactions=[])`
- `WorldEvent(id, description, trigger="")`
- `Location(id, name, description, connections, default_occupants, objects, events)`

### Scene/Campaign
- `PendingCheck(actor, attribute, dc, skill=None)`
- `Scene(location, present, contested, turn_order, active_actor, pending_check)`
- `GameTime(day=1, segment="morning")`
- `Campaign(id, name, ruleset_id, rng_seed, rng_cursor=0, game_time, created_at, last_saved)`

## Validator rules

### validate_ruleset
1. All `skill.attribute` values must exist in `{a.key for a in ruleset.attributes}`.
2. All `status.modifiers[*].target` values must exist in attribute keys.
3. `social.resist_attribute` must exist in attribute keys.
4. `modifier_formula` must be one of: `"attribute_value"`, `"(attribute_value - 10) / 2"`.
Raises `ValueError` on failure.

### validate_character
1. All keys in `char.attributes` must exist in ruleset attribute keys.
2. All keys in `char.skills` must exist in ruleset skill keys.
3. All keys in `char.resources` must exist in ruleset resource keys.
4. All `char.statuses[*].key` must exist in ruleset status keys.
5. `char.ruleset_id` must equal `ruleset.id`.
Raises `ValueError` on failure.

### validate_tool_call
Valid tool names and their required args:
- `request_check`: actor, attribute, difficulty_tier
- `start_contest`: participants
- `end_contest`: (none)
- `apply_status`: actor, status_key
- `modify_resource`: actor, resource_key, delta
- `modify_inventory`: op, actor, item
- `move_actor`: actor, location
- `compel`: target, action, source_npc, attribute_for_resist
- `advance_goal`: npc, goal_id
- `advance_time`: amount
- `set_relationship`: npc, axis, delta
- `remember`: actor, fact
- `query_state`: scope
Raises `ValueError` on unknown name or missing required args.

## Test plan

### tests/engine/test_models.py
1. Ruleset parses from a dict with all required fields — passes
2. Character parses from a dict with all fields — passes
3. Location parses from a dict — passes
4. Scene parses from a dict — passes
5. Campaign parses from a dict — passes
6. default-d20.json loads from disk and parses as Ruleset — passes
7. Round-trip: Ruleset -> model_dump() -> Ruleset(**dict) preserves values
8. Round-trip: Character -> model_dump() -> Character(**dict) preserves values

### tests/engine/test_validator.py
1. validate_ruleset on default-d20 — passes (no exception)
2. validate_ruleset with skill referencing nonexistent attribute — raises ValueError
3. validate_ruleset with status modifier targeting nonexistent attribute — raises ValueError
4. validate_ruleset with social.resist_attribute not in attributes — raises ValueError
5. validate_character on valid character against default-d20 — passes
6. validate_character with unknown attribute key — raises ValueError
7. validate_character with unknown skill key — raises ValueError
8. validate_character with ruleset_id mismatch — raises ValueError
9. validate_tool_call with valid request_check call — passes
10. validate_tool_call with unknown tool name — raises ValueError
11. validate_tool_call with missing required args — raises ValueError

## Out of scope
- Engine logic (RNG, resolver, inventory, status, clock) — Phase 2
- LLM integration — Phase 4+
- FastAPI endpoints — Phase 9
- Frontend — Phase 10
