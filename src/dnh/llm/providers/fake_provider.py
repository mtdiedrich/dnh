"""Simple provider adapter used to normalize backend payloads into Turn objects."""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, Sequence

from dnh.llm.client import LLM, Message, ToolCall, Turn


BackendFn = Callable[
    [Sequence[Message], Sequence[dict[str, Any]], str | None], dict[str, Any]
]


class FakeProviderAdapter(LLM):
    def __init__(self, backend: BackendFn) -> None:
        self._backend = backend

    def turn(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]],
        system: str | None,
        on_token: Callable[[str], None] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> Turn:
        payload = self._backend(messages, tools, system)

        text = payload.get("text")
        if text is not None and not isinstance(text, str):
            raise TypeError("text must be a string or None")

        stop_reason = payload.get("stop_reason")
        if stop_reason is not None and not isinstance(stop_reason, str):
            raise TypeError("stop_reason must be a string or None")

        raw_tool_calls = payload.get("tool_calls", [])
        if not isinstance(raw_tool_calls, list):
            raise TypeError("tool_calls must be a list")

        tool_calls = [self._normalize_tool_call(item) for item in raw_tool_calls]

        if on_token is not None and text:
            for word in text.split(" "):
                on_token(word + " ")

        return Turn(text=text, tool_calls=tool_calls, stop_reason=stop_reason)

    def _normalize_tool_call(self, raw: Any) -> ToolCall:
        if not isinstance(raw, dict):
            raise TypeError("tool call entries must be objects")

        name = raw.get("name")
        if not isinstance(name, str) or name == "":
            raise TypeError("tool call name must be a non-empty string")

        call_id = raw.get("id", "")
        if call_id is None:
            call_id = ""
        if not isinstance(call_id, str):
            raise TypeError("tool call id must be a string")

        args = self._normalize_args(raw.get("args", {}))
        return ToolCall(id=call_id, name=name, args=args)

    def _normalize_args(self, args: Any) -> dict[str, Any]:
        if isinstance(args, dict):
            return dict(args)
        if isinstance(args, str):
            try:
                parsed = json.loads(args)
            except json.JSONDecodeError as exc:
                raise TypeError(
                    "tool call args must be valid JSON when provided as a string"
                ) from exc
            if not isinstance(parsed, dict):
                raise TypeError("tool call args JSON must decode to an object")
            return parsed
        raise TypeError("tool call args must be an object or a JSON object string")
