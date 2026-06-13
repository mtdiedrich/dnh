import pytest
from dnh.engine.models import GameTime
from dnh.engine.clock import Clock, SEGMENTS


def test_now_returns_copy():
    clock = Clock(GameTime(day=1, segment="morning"))
    t = clock.now()
    assert t.day == 1
    assert t.segment == "morning"


def test_advance_one_segment():
    clock = Clock(GameTime(day=1, segment="morning"))
    clock.advance(1)
    assert clock.now().segment == "afternoon"
    assert clock.now().day == 1


def test_advance_rolls_over_to_next_day():
    clock = Clock(GameTime(day=1, segment="night"))
    clock.advance(1)
    assert clock.now().segment == "morning"
    assert clock.now().day == 2


def test_advance_four_segments_same_day():
    clock = Clock(GameTime(day=1, segment="morning"))
    clock.advance(4)
    assert clock.now().day == 2
    assert clock.now().segment == "morning"


def test_advance_zero_is_noop():
    clock = Clock(GameTime(day=3, segment="evening"))
    clock.advance(0)
    assert clock.now().day == 3
    assert clock.now().segment == "evening"


def test_advance_multi_day():
    clock = Clock(GameTime(day=1, segment="morning"))
    clock.advance(9)  # 4 segments/day → 2 days + 1 segment
    assert clock.now().day == 3
    assert clock.now().segment == "afternoon"


def test_segment_index():
    clock = Clock(GameTime(day=1, segment="evening"))
    assert clock.segment_index() == SEGMENTS.index("evening")
