import pytest
from dnh.llm.client import Turn, ToolCall


def test_toolcall_is_frozen():
    tc = ToolCall(id="1", name="request_check", args={"actor": "pc"})
    assert tc.name == "request_check"
    with pytest.raises((AttributeError, TypeError)):
        tc.name = "other"  # type: ignore


def test_turn_is_frozen():
    turn = Turn(text="hello", tool_calls=[], stop_reason="stop")
    assert turn.text == "hello"
    with pytest.raises((AttributeError, TypeError)):
        turn.text = "changed"  # type: ignore


def test_turn_with_tool_calls():
    tc = ToolCall(id="tc1", name="move_actor", args={"actor": "pc", "location": "loc_mall"})
    turn = Turn(text=None, tool_calls=[tc], stop_reason="tool_calls")
    assert len(turn.tool_calls) == 1
    assert turn.tool_calls[0].name == "move_actor"


def test_turn_reasoning_defaults_none():
    turn = Turn(text="hi", tool_calls=[], stop_reason="stop")
    assert turn.reasoning is None


def test_turn_with_reasoning():
    turn = Turn(text="hi", tool_calls=[], stop_reason="stop", reasoning="I thought about it")
    assert turn.reasoning == "I thought about it"
