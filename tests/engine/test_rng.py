import pytest
from dnh.engine.rng import RNG, RollResult


def test_roll_1d20_in_range():
    rng = RNG(seed=42)
    result = rng.roll("1d20")
    assert isinstance(result, RollResult)
    assert 1 <= result.total <= 20
    assert len(result.dice) == 1


def test_determinism_same_seed():
    r1 = RNG(seed=42)
    r2 = RNG(seed=42)
    assert r1.roll("1d20").total == r2.roll("1d20").total


def test_rolling_advances_cursor():
    rng = RNG(seed=42)
    assert rng.cursor == 0
    rng.roll("1d20")
    assert rng.cursor == 1
    rng.roll("2d6")
    assert rng.cursor == 3  # 1 + 2 dice


def test_cursor_replay():
    rng_full = RNG(seed=42)
    for _ in range(5):
        rng_full.roll("1d20")
    expected = rng_full.roll("1d20").total

    rng_replay = RNG(seed=42, cursor=5)
    assert rng_replay.roll("1d20").total == expected


def test_2d6_plus_3_range():
    rng = RNG(seed=123)
    result = rng.roll("2d6+3")
    assert 5 <= result.total <= 15
    assert len(result.dice) == 2
    assert result.modifier == 3


def test_1d20_minus_2_can_be_negative():
    # With seed manipulation find a case where raw=1-2=-1
    # Just verify modifier parsing and math are correct
    rng = RNG(seed=999)
    result = rng.roll("1d20-2")
    assert result.modifier == -2
    assert result.total == result.dice[0] - 2


def test_expression_stored():
    rng = RNG(seed=42)
    result = rng.roll("1d20")
    assert result.expression == "1d20"
