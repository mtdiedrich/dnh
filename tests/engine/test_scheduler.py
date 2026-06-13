import pytest
from dnh.engine.models import Character, Location, GameTime, Goal, ScheduleEntry
from dnh.engine.scheduler import NpcScheduler


def make_npc(npc_id: str, location: str = "", schedule: list | None = None) -> Character:
    npc = Character(
        id=npc_id, name=npc_id, kind="npc",
        ruleset_id="default-d20", location=location,
    )
    if schedule:
        npc.schedule = [ScheduleEntry(**e) for e in schedule]
    return npc


@pytest.fixture
def mall():
    return Location(
        id="loc_mall", name="Mall",
        connections=[], default_occupants=["npc_mara"],
    )


@pytest.fixture
def morning():
    return GameTime(day=1, segment="morning")


def test_npc_with_matching_schedule_included(mall, morning):
    npc = make_npc("npc_mara", schedule=[
        {"when": "morning", "location": "loc_mall"},
        {"when": "night", "location": "loc_home"},
    ])
    sched = NpcScheduler()
    result = sched.resolve_presence(mall, [npc], morning)
    assert "npc_mara" in result


def test_npc_with_non_matching_schedule_excluded(mall, morning):
    npc = make_npc("npc_away", schedule=[
        {"when": "morning", "location": "loc_elsewhere"},
    ])
    sched = NpcScheduler()
    result = sched.resolve_presence(mall, [npc], morning)
    assert "npc_away" not in result


def test_npc_no_schedule_uses_location_field(mall, morning):
    npc = make_npc("npc_local", location="loc_mall")
    sched = NpcScheduler()
    result = sched.resolve_presence(mall, [npc], morning)
    assert "npc_local" in result


def test_npc_no_schedule_wrong_location_excluded(mall, morning):
    npc = make_npc("npc_elsewhere", location="loc_home")
    sched = NpcScheduler()
    result = sched.resolve_presence(mall, [npc], morning)
    assert "npc_elsewhere" not in result


def test_npc_in_default_occupants_no_schedule_included(mall, morning):
    # npc_mara is in mall.default_occupants and has no schedule or location set
    npc = make_npc("npc_mara")  # no location, no schedule
    sched = NpcScheduler()
    result = sched.resolve_presence(mall, [npc], morning)
    assert "npc_mara" in result


def test_advance_goals_increments_progress():
    npc = make_npc("npc_mara")
    npc.goals = [Goal(id="goal_1", text="Do thing", progress=0.0, state="active")]
    sched = NpcScheduler()
    updates = sched.advance_goals(npc, elapsed_segments=4)
    assert len(updates) == 1
    assert updates[0]["goal_id"] == "goal_1"
    assert updates[0]["new_progress"] == pytest.approx(0.20)


def test_advance_goals_caps_at_1():
    npc = make_npc("npc_mara")
    npc.goals = [Goal(id="goal_1", text="Do thing", progress=0.9, state="active")]
    sched = NpcScheduler()
    updates = sched.advance_goals(npc, elapsed_segments=100)
    assert updates[0]["new_progress"] == pytest.approx(1.0)


def test_advance_goals_skips_inactive():
    npc = make_npc("npc_mara")
    npc.goals = [
        Goal(id="g1", text="Active", progress=0.0, state="active"),
        Goal(id="g2", text="Done", progress=1.0, state="completed"),
    ]
    sched = NpcScheduler()
    updates = sched.advance_goals(npc, elapsed_segments=4)
    ids = [u["goal_id"] for u in updates]
    assert "g1" in ids
    assert "g2" not in ids
