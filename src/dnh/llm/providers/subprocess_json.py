"""No-server local adapter that invokes a model CLI and parses JSON turns."""
from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from typing import Any, Sequence

from dnh.llm.client import LLM, Message, ToolCall, Turn


BackendFn = Callable[[str, Sequence[str]], str]


class SubprocessJSONAdapter(LLM):
    def __init__(
        self,
        *,
        model_path: str,
        command: str = "llama-cli",
        n_predict: int = 384,
        temperature: float = 0.35,
        top_p: float = 0.9,
        repeat_penalty: float = 1.08,
        backend: BackendFn | None = None,
    ) -> None:
        self._model_path = model_path
        self._command = command
        self._n_predict = n_predict
        self._temperature = temperature
        self._top_p = top_p
        self._repeat_penalty = repeat_penalty
        self._backend = backend or self._run_subprocess

    def turn(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]],
        system: str | None,
        on_token: Callable[[str], None] | None = None,
    ) -> Turn:
        prompt = self._build_prompt(messages, tools, system)
        raw = self._backend(prompt, self._build_command(prompt))
        payload = self._extract_payload(raw)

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
        return Turn(text=text, tool_calls=tool_calls, stop_reason=stop_reason)

    def _build_command(self, prompt: str) -> list[str]:
        return [
            self._command,
            "-m", self._model_path,
            "-p", prompt,
            "-n", str(self._n_predict),
            "--temp", str(self._temperature),
            "--top-p", str(self._top_p),
            "--repeat-penalty", str(self._repeat_penalty),
            "--no-display-prompt",
        ]

    def _run_subprocess(self, prompt: str, command: Sequence[str]) -> str:
        _ = prompt
        result = subprocess.run(
            list(command),
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            stderr = (result.stderr or "").strip()
            raise RuntimeError(f"model command failed: {stderr}")
        return result.stdout

    def _build_prompt(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]],
        system: str | None,
    ) -> str:
        instruction = (
            "Return only JSON with keys text, tool_calls, stop_reason. "
            "text must be string or null. "
            "tool_calls must be an array of objects {id,name,args}. "
            "args must be a JSON object. "
            "When calling tools, set text to null and stop_reason to tool_calls. "
            "When done narrating, set stop_reason to stop and tool_calls to []."
        )
        return "\n\n".join([
            f"SYSTEM:\n{system or ''}",
            f"INSTRUCTION:\n{instruction}",
            "TOOLS_JSON:",
            json.dumps(list(tools), indent=2, sort_keys=True),
            "MESSAGES_JSON:",
            json.dumps(list(messages), indent=2, sort_keys=True),
        ])

    def _extract_payload(self, raw: str) -> dict[str, Any]:
        text = raw.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if len(lines) >= 3 and lines[0].startswith("```") and lines[-1] == "```":
                text = "\n".join(lines[1:-1]).strip()
        parsed = self._extract_first_json_object(text)
        if not isinstance(parsed, dict):
            raise TypeError("provider output must contain a JSON object")
        return parsed

    def _extract_first_json_object(self, text: str) -> Any:
        decoder = json.JSONDecoder()
        for index, char in enumerate(text):
            if char != "{":
                continue
            try:
                value, _ = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue
            return value
        raise TypeError("provider output does not contain valid JSON object")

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
