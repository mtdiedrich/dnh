from __future__ import annotations
from typing import Any
from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Ruleset models
# ---------------------------------------------------------------------------

class DiceConfig(BaseModel):
    expression: str


class AttributeDef(BaseModel):
    key: str
    name: str


class SkillDef(BaseModel):
    key: str
    name: str
    attribute: str


class DifficultyLadder(BaseModel):
    trivial: int = 5
    easy: int = 10
    medium: int = 15
    hard: int = 20
    very_hard: int = 25
    legendary: int = 30


class ResolutionConfig(BaseModel):
    type: str = "roll_vs_dc"
    success_rule: str = "total >= dc"
    opposed_rule: str = "higher_total_wins"
    tie: str = "defender"


class ResourceDef(BaseModel):
    key: str
    name: str
    default: int
    min: int = 0


class StatusModifier(BaseModel):
    target: str
    delta: int


class StatusDuration(BaseModel):
    type: str  # "scene", "turn", "permanent", "duration"
    value: int | None = None


class StatusDef(BaseModel):
    key: str
    name: str
    modifiers: list[StatusModifier] = []
    duration: StatusDuration


class SocialConfig(BaseModel):
    actions: list[str]
    resist_attribute: str
    resist_window: str = "at_compulsion"


class Ruleset(BaseModel):
    id: str
    name: str
    dice: DiceConfig
    attributes: list[AttributeDef]
    modifier_formula: str = "attribute_value"
    skills: list[SkillDef] = []
    difficulty_ladder: DifficultyLadder = DifficultyLadder()
    resolution: ResolutionConfig = ResolutionConfig()
    resources: list[ResourceDef] = []
    statuses: list[StatusDef] = []
    social: SocialConfig


# ---------------------------------------------------------------------------
# Character models
# ---------------------------------------------------------------------------

class InventoryItem(BaseModel):
    id: str
    name: str
    qty: int = 1
    tags: list[str] = []


class ActiveStatus(BaseModel):
    key: str
    duration_override: StatusDuration | None = None


class Goal(BaseModel):
    id: str
    text: str
    priority: int = 1
    progress: float = 0.0
    state: str = "active"


class ScheduleEntry(BaseModel):
    when: str
    location: str


class Memory(BaseModel):
    turn: int
    fact: str


class Relationship(BaseModel):
    trust: int = 0
    fear: int = 0


class Compulsion(BaseModel):
    id: str
    action: str
    source: str
    until: dict[str, Any]
    intensity: str = "strong"


class Character(BaseModel):
    id: str
    name: str
    kind: str  # "pc" or "npc"
    ruleset_id: str
    attributes: dict[str, int] = {}
    skills: dict[str, int] = {}
    resources: dict[str, int] = {}
    inventory: list[InventoryItem] = []
    statuses: list[ActiveStatus] = []
    location: str = ""
    profile: str = ""
    goals: list[Goal] = []
    schedule: list[ScheduleEntry] = []
    memory: list[Memory] = []
    relationships: dict[str, Relationship] = {}
    compulsions: list[Compulsion] = []


# ---------------------------------------------------------------------------
# World / Location models
# ---------------------------------------------------------------------------

class WorldObject(BaseModel):
    id: str
    name: str
    interactions: list[str] = []


class WorldEvent(BaseModel):
    id: str
    description: str
    trigger: str = ""


class Location(BaseModel):
    id: str
    name: str
    description: str = ""
    connections: list[str] = []
    default_occupants: list[str] = []
    objects: list[WorldObject] = []
    events: list[WorldEvent] = []


# ---------------------------------------------------------------------------
# Scene / Campaign models
# ---------------------------------------------------------------------------

class PendingCheck(BaseModel):
    actor: str
    attribute: str
    dc: int
    skill: str | None = None


class Scene(BaseModel):
    location: str
    present: list[str] = []
    contested: bool = False
    turn_order: list[str] = []
    active_actor: str | None = None
    pending_check: PendingCheck | None = None


class GameTime(BaseModel):
    day: int = 1
    segment: str = "morning"  # morning / afternoon / evening / night


class Campaign(BaseModel):
    id: str
    name: str
    ruleset_id: str
    rng_seed: int
    rng_cursor: int = 0
    game_time: GameTime = GameTime()
    created_at: str = ""
    last_saved: str = ""
