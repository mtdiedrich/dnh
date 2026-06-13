import pytest
from dnh.llm.providers.fake_provider import FakeProviderAdapter
from dnh.llm.client import Turn, ToolCall


def _text_backend(messages, tools, system):
    return {"text": "Scene begins.", "tool_calls": [], "stop_reason": "stop"}


def _tool_backend(messages, tools, system):
    return {
        "text": None,
        "tool_calls": [{"id": "tc1", "name": "move_actor", "args": {"actor": "pc", "location": "loc_mall"}}],
        "stop_reason": "tool_calls",
    }


def _both_backend(messages, tools, system):
    return {
        "text": "Moving...",
        "tool_calls": [{"id": "tc2", "name": "advance_time", "args": {"amount": 1}}],
        "stop_reason": "tool_calls",
    }


def test_text_only():
    adapter = FakeProviderAdapter(backend=_text_backend)
    turn = adapter.turn(messages=[], tools=[], system=None)
    assert isinstance(turn, Turn)
    assert turn.text == "Scene begins."
    assert turn.tool_calls == []


def test_tool_calls_only():
    adapter = FakeProviderAdapter(backend=_tool_backend)
    turn = adapter.turn(messages=[], tools=[], system=None)
    assert turn.text is None
    assert len(turn.tool_calls) == 1
    tc = turn.tool_calls[0]
    assert isinstance(tc, ToolCall)
    assert tc.name == "move_actor"
    assert tc.args["actor"] == "pc"


def test_both_text_and_tool_calls():
    adapter = FakeProviderAdapter(backend=_both_backend)
    turn = adapter.turn(messages=[], tools=[], system=None)
    assert turn.text == "Moving..."
    assert len(turn.tool_calls) == 1
    assert turn.tool_calls[0].name == "advance_time"


def test_on_token_called_for_text():
    tokens = []
    adapter = FakeProviderAdapter(backend=_text_backend)
    adapter.turn(messages=[], tools=[], system=None, on_token=lambda t: tokens.append(t))
    assert "".join(tokens).strip() != ""


def test_bad_tool_call_name_raises():
    def bad_backend(messages, tools, system):
        return {"text": None, "tool_calls": [{"id": "x", "name": "", "args": {}}], "stop_reason": "tool_calls"}

    adapter = FakeProviderAdapter(backend=bad_backend)
    with pytest.raises(TypeError):
        adapter.turn(messages=[], tools=[], system=None)


def test_non_dict_tool_call_raises():
    def bad_backend(messages, tools, system):
        return {"text": None, "tool_calls": ["not_a_dict"], "stop_reason": "tool_calls"}

    adapter = FakeProviderAdapter(backend=bad_backend)
    with pytest.raises(TypeError):
        adapter.turn(messages=[], tools=[], system=None)
