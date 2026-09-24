"""Adapter for OpenAI-compatible chat completion endpoints."""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any, Sequence
from urllib import request

from dnh.llm.client import LLM, Message, ToolCall, Turn


_STREAM_HOLDBACK_CHARS = 150

BackendFn = Callable[
    [Sequence[Message], Sequence[dict[str, Any]], str | None, str], dict[str, Any]
]

StreamBackendFn = Callable[
    [
        Sequence[Message],
        Sequence[dict[str, Any]],
        str | None,
        str,
        Callable[[str], None] | None,
        Callable[[str], None] | None,
    ],
    dict[str, Any],
]


class OpenAICompatibleAdapter(LLM):
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_s: float = 120.0,
        max_tokens: int = 1024,
        temperature: float = 0.35,
        top_p: float = 0.9,
        stream: bool = False,
        backend: BackendFn | None = None,
        backend_stream: StreamBackendFn | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._api_key = api_key
        self._timeout_s = timeout_s
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._top_p = top_p
        self._stream = stream
        self._backend = backend or self._post_chat_completion
        self._backend_stream = backend_stream or self._post_chat_completion_stream

    def turn(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]],
        system: str | None,
        on_token: Callable[[str], None] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> Turn:
        if self._stream:
            payload = self._backend_stream(
                messages, tools, system, self._model, on_token, on_reasoning
            )
        else:
            payload = self._backend(messages, tools, system, self._model)

        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise TypeError("choices must be a non-empty list")

        choice = choices[0]
        if not isinstance(choice, dict):
            raise TypeError("choice entries must be objects")

        message = choice.get("message")
        if not isinstance(message, dict):
            raise TypeError("choice message must be an object")

        raw_text = message.get("content")
        if raw_text is None:
            text = None
        elif isinstance(raw_text, str):
            text = raw_text
        else:
            raise TypeError("message content must be a string or None")

        if text is not None:
            text = self._sanitize_narration(text)

        raw_reasoning = message.get("reasoning_content")
        reasoning: str | None = (
            raw_reasoning if isinstance(raw_reasoning, str) else None
        )

        raw_tool_calls = message.get("tool_calls", [])
        if not isinstance(raw_tool_calls, list):
            raise TypeError("tool_calls must be a list")

        tool_calls = [self._normalize_tool_call(item) for item in raw_tool_calls]

        stop_reason = choice.get("finish_reason")
        if stop_reason is not None and not isinstance(stop_reason, str):
            raise TypeError("finish_reason must be a string or None")

        return Turn(
            text=text,
            tool_calls=tool_calls,
            stop_reason=stop_reason,
            reasoning=reasoning,
        )

    def _post_chat_completion(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]],
        system: str | None,
        model: str,
    ) -> dict[str, Any]:
        provider_messages = self._to_provider_messages(messages, system)
        provider_tools = self._to_provider_tools(tools)

        payload: dict[str, Any] = {
            "model": model,
            "messages": provider_messages,
            "temperature": self._temperature,
            "top_p": self._top_p,
            "max_tokens": self._max_tokens,
        }
        if provider_tools:
            payload["tools"] = provider_tools
            payload["tool_choice"] = "auto"

        encoded = json.dumps(payload).encode("utf-8")

        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        req = request.Request(
            url=f"{self._base_url}/v1/chat/completions",
            data=encoded,
            headers=headers,
            method="POST",
        )

        with request.urlopen(req, timeout=self._timeout_s) as response:
            body = response.read().decode("utf-8")

        parsed = json.loads(body)
        if not isinstance(parsed, dict):
            raise TypeError("chat completion response must be a JSON object")
        return parsed

    def _post_chat_completion_stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]],
        system: str | None,
        model: str,
        on_token: Callable[[str], None] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        provider_messages = self._to_provider_messages(messages, system)
        provider_tools = self._to_provider_tools(tools)

        payload: dict[str, Any] = {
            "model": model,
            "messages": provider_messages,
            "temperature": self._temperature,
            "top_p": self._top_p,
            "max_tokens": self._max_tokens,
            "stream": True,
        }
        if provider_tools:
            payload["tools"] = provider_tools
            payload["tool_choice"] = "auto"

        encoded = json.dumps(payload).encode("utf-8")

        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        req = request.Request(
            url=f"{self._base_url}/v1/chat/completions",
            data=encoded,
            headers=headers,
            method="POST",
        )

        accumulated_text: list[str] = []
        accumulated_reasoning: list[str] = []
        finish_reason: str | None = None
        tool_calls_map: dict[int, dict[str, Any]] = {}
        notify = getattr(on_token, "on_activity", None)

        held: list[str] = []
        held_len = 0
        display_flushed = False
        saw_tool_call = False

        with request.urlopen(req, timeout=self._timeout_s) as response:
            for raw_line in response:
                line = raw_line.decode("utf-8").rstrip()
                if not line.startswith("data: "):
                    continue
                data_str = line[6:]
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                if not isinstance(chunk, dict):
                    continue
                choices = chunk.get("choices")
                if not isinstance(choices, list) or not choices:
                    continue
                choice = choices[0]
                if not isinstance(choice, dict):
                    continue
                if finish_reason is None:
                    fr = choice.get("finish_reason")
                    if fr is not None:
                        finish_reason = str(fr)
                delta = choice.get("delta", {})
                if not isinstance(delta, dict):
                    continue
                content_fragment = delta.get("content")
                if isinstance(content_fragment, str) and content_fragment:
                    accumulated_text.append(content_fragment)
                    if on_token is not None:
                        if display_flushed:
                            on_token(content_fragment)
                        elif saw_tool_call:
                            if notify is not None:
                                notify()
                        else:
                            held.append(content_fragment)
                            held_len += len(content_fragment)
                            if held_len > _STREAM_HOLDBACK_CHARS:
                                on_token("".join(held))
                                held = []
                                display_flushed = True
                            elif notify is not None:
                                notify()
                reasoning_fragment = delta.get("reasoning_content")
                if isinstance(reasoning_fragment, str) and reasoning_fragment:
                    accumulated_reasoning.append(reasoning_fragment)
                    if on_reasoning is not None:
                        on_reasoning(reasoning_fragment)
                    elif notify is not None:
                        notify()
                for tc_delta in delta.get("tool_calls") or []:
                    saw_tool_call = True
                    held = []
                    if not isinstance(tc_delta, dict):
                        continue
                    idx = tc_delta.get("index", 0)
                    if not isinstance(idx, int):
                        continue
                    if idx not in tool_calls_map:
                        tool_calls_map[idx] = {"id": "", "name": "", "args_parts": []}
                    entry = tool_calls_map[idx]
                    tc_id = tc_delta.get("id")
                    if isinstance(tc_id, str) and tc_id:
                        entry["id"] = tc_id
                    func = tc_delta.get("function", {})
                    if isinstance(func, dict):
                        name = func.get("name")
                        if isinstance(name, str) and name:
                            entry["name"] = name
                        args_frag = func.get("arguments")
                        if isinstance(args_frag, str):
                            entry["args_parts"].append(args_frag)
                    if notify is not None:
                        notify()

        if on_token is not None and held and not saw_tool_call:
            on_token("".join(held))

        full_text: str | None = "".join(accumulated_text) or None
        reconstructed_tool_calls = [
            {
                "id": entry["id"],
                "function": {
                    "name": entry["name"],
                    "arguments": "".join(entry["args_parts"]),
                },
            }
            for entry in (tool_calls_map[k] for k in sorted(tool_calls_map))
        ]

        message: dict[str, Any] = {
            "content": full_text,
            "tool_calls": reconstructed_tool_calls,
        }
        if accumulated_reasoning:
            message["reasoning_content"] = "".join(accumulated_reasoning)

        return {
            "choices": [
                {
                    "finish_reason": finish_reason,
                    "message": message,
                }
            ]
        }

    def _to_provider_messages(
        self, messages: Sequence[Message], system: str | None
    ) -> list[dict[str, Any]]:
        provider_messages: list[dict[str, Any]] = []

        output_contract = (
            "Respond only with player-facing narration or valid tool calls. "
            "Never reveal internal reasoning, planning, tool selection rationale, "
            "state inspection notes, or phrases like 'The user wants'/'I should'."
        )

        if system:
            provider_messages.append(
                {"role": "system", "content": f"{system}\n\n{output_contract}"}
            )
        else:
            provider_messages.append({"role": "system", "content": output_contract})

        for message in messages:
            role = str(message.get("role", "user"))
            tool_calls = message.get("tool_calls")
            has_tool_calls = isinstance(tool_calls, list) and bool(tool_calls)
            content = message.get("content")
            provider_message: dict[str, Any] = {
                "role": role,
                "content": ""
                if (has_tool_calls and content is None)
                else self._stringify_content(content),
            }
            name = message.get("name")
            if isinstance(name, str) and name:
                provider_message["name"] = name

            tool_call_id = message.get("tool_call_id")
            if isinstance(tool_call_id, str) and tool_call_id:
                provider_message["tool_call_id"] = tool_call_id

            if has_tool_calls:
                provider_message["tool_calls"] = tool_calls

            provider_messages.append(provider_message)

        return provider_messages

    def _to_provider_tools(
        self, tools: Sequence[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        normalized_tools: list[dict[str, Any]] = []
        for tool in tools:
            name = tool.get("name")
            parameters = tool.get("parameters")
            if not isinstance(name, str) or not isinstance(parameters, dict):
                continue
            normalized_tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": str(tool.get("description", "")),
                        "parameters": dict(parameters),
                    },
                }
            )
        return normalized_tools

    def _normalize_tool_call(self, raw: Any) -> ToolCall:
        if not isinstance(raw, dict):
            raise TypeError("tool call entries must be objects")

        function = raw.get("function")
        if not isinstance(function, dict):
            raise TypeError("tool call function must be an object")

        name = function.get("name")
        if not isinstance(name, str) or not name:
            raise TypeError("tool call function name must be a non-empty string")

        call_id = raw.get("id", "")
        if call_id is None:
            call_id = ""
        if not isinstance(call_id, str):
            raise TypeError("tool call id must be a string")

        args = self._normalize_args(function.get("arguments", {}))
        return ToolCall(id=call_id, name=name, args=args)

    def _normalize_args(self, args: Any) -> dict[str, Any]:
        if isinstance(args, dict):
            return dict(args)
        if isinstance(args, str):
            try:
                parsed = json.loads(args)
            except json.JSONDecodeError as exc:
                raise TypeError(
                    "tool call arguments must be valid JSON when provided as a string"
                ) from exc
            if not isinstance(parsed, dict):
                raise TypeError("tool call arguments JSON must decode to an object")
            return parsed
        raise TypeError("tool call arguments must be an object or a JSON object string")

    def _stringify_content(self, content: Any) -> str:
        if isinstance(content, str):
            return content
        return json.dumps(content, separators=(",", ":"), sort_keys=True)

    def _sanitize_narration(self, text: str) -> str:
        cleaned = text.strip()
        if not cleaned:
            return cleaned

        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 3 and lines[-1].strip() == "```":
                cleaned = "\n".join(lines[1:-1]).strip()

        paragraphs = [segment.strip() for segment in re.split(r"\n\s*\n", cleaned)]
        filtered: list[str] = []
        meta_patterns = [
            r"^thinking process",
            r"^the user wants",
            r"^i should",
            r"^i need to",
            r"^let me",
            r"^looking at",
            r"^from the current state",
            r"^actually, looking at",
            r"^there('?s| is) no .*current state",
        ]

        for paragraph in paragraphs:
            lowered = paragraph.lower()
            if any(re.match(pattern, lowered) for pattern in meta_patterns):
                continue
            filtered.append(paragraph)

        if not filtered:
            return "You pause for a moment as the scene settles around you."

        return "\n\n".join(filtered).strip()
