import pytest
from dnh.engine.models import Scene
from dnh.engine.rng import RNG
from dnh.engine.turns import TurnManager


@pytest.fixture
def rng():
    return RNG(seed=42)


@pytest.fixture
def scene():
    return Scene(location="loc_test", present=["pc", "npc_a", "npc_b"])


def test_begin_contest_sets_contested(rng, scene):
    mgr = TurnManager(rng=rng)
    mgr.begin_contest(scene, ["pc", "npc_a"])
    assert scene.contested is True


def test_begin_contest_sets_turn_order(rng, scene):
    mgr = TurnManager(rng=rng)
    mgr.begin_contest(scene, ["pc", "npc_a"])
    assert set(scene.turn_order) == {"pc", "npc_a"}
    assert len(scene.turn_order) == 2


def test_begin_contest_sets_active_actor(rng, scene):
    mgr = TurnManager(rng=rng)
    mgr.begin_contest(scene, ["pc", "npc_a"])
    assert scene.active_actor == scene.turn_order[0]


def test_advance_cycles_to_next(rng, scene):
    mgr = TurnManager(rng=rng)
    mgr.begin_contest(scene, ["pc", "npc_a"])
    first = scene.active_actor
    second = mgr.advance(scene)
    assert second != first
    assert second in scene.turn_order


def test_advance_wraps_around(rng, scene):
    mgr = TurnManager(rng=rng)
    mgr.begin_contest(scene, ["pc", "npc_a"])
    first = scene.active_actor
    mgr.advance(scene)       # → second actor
    third = mgr.advance(scene)  # → wraps back to first
    assert third == first


def test_end_contest_clears_state(rng, scene):
    mgr = TurnManager(rng=rng)
    mgr.begin_contest(scene, ["pc", "npc_a"])
    mgr.end_contest(scene)
    assert scene.contested is False
    assert scene.turn_order == []
    assert scene.active_actor is None


def test_advance_on_non_contested_raises(rng, scene):
    mgr = TurnManager(rng=rng)
    with pytest.raises(ValueError, match="contested"):
        mgr.advance(scene)
