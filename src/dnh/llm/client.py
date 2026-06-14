"""Provider-agnostic LLM turn interfaces and normalized response models."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol, Sequence, TypeAlias


Message: TypeAlias = dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class Turn:
    text: str | None
    tool_calls: list[ToolCall]
    stop_reason: str | None
    reasoning: str | None = None


class LLM(Protocol):
    def turn(
        self,
        messages: Sequence[Message],
        tools: Sequence[dict[str, Any]],
        system: str | None,
        on_token: Callable[[str], None] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> Turn: ...
