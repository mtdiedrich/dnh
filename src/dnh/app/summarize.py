"""Rolling log summarizer — condenses recent turns into a persistent summary."""
from __future__ import annotations

import json

from dnh.engine.persistence import Persistence
from dnh.llm.client import LLM

_SYSTEM_PROMPT = (
    "You are a historian for an RPG campaign. "
    "Summarize what happened in these turns in 3-5 sentences of flowing prose. "
    "Be specific about who did what and what changed."
)

_FALLBACK = "No summary available."


class Summarizer:
    def __init__(
        self,
        *,
        llm: LLM,
        persistence: Persistence,
        campaign_id: str,
        window: int = 20,
    ) -> None:
        self._llm = llm
        self._persistence = persistence
        self._campaign_id = campaign_id
        self._window = window

    def maybe_summarize(self, turn_number: int) -> bool:
        if turn_number <= 0 or turn_number % self._window != 0:
            return False
        self.summarize_now()
        return True

    def summarize_now(self) -> str:
        entries = self._load_recent()
        content = self._build_prompt_content(entries)
        messages = [{"role": "user", "content": content}]
        turn = self._llm.turn(messages, [], _SYSTEM_PROMPT)
        text = (turn.text or "").strip() or _FALLBACK

        summary_path = self._persistence.campaign_dir(self._campaign_id) / "summary.md"
        summary_path.write_text(text, encoding="utf-8")
        return text

    def _load_recent(self) -> list[dict]:
        log_path = self._persistence.campaign_dir(self._campaign_id) / "log.jsonl"
        if not log_path.exists():
            return []
        lines = log_path.read_text(encoding="utf-8").strip().splitlines()
        entries: list[dict] = []
        for line in lines[-self._window:]:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                pass
        return entries

    def _build_prompt_content(self, entries: list[dict]) -> str:
        parts: list[str] = []
        for entry in entries:
            n = entry.get("turn", "?")
            player = entry.get("player_input", "")
            narration = (entry.get("narration") or "")[:200]
            parts.append(f"Turn {n}: Player: {player}. Narration: {narration}")
        return "\n".join(parts) if parts else "(no log entries)"
