"""FastAPI application — HTTP + SSE interface for the dnh engine."""
from __future__ import annotations

import asyncio
import importlib.resources
import json
import logging
import os
import pathlib
import re
import sys
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from dnh.engine.models import Campaign, Character, GameTime, Location, Ruleset, Scene
from dnh.engine.persistence import Persistence
from dnh.llm.client import LLM
from dnh.llm.providers.openai_compatible import OpenAICompatibleAdapter
from dnh.app.orchestrator import Orchestrator

_PKG = importlib.resources.files("dnh")


# ---------------------------------------------------------------------------
# Logging — emit to stderr so it shows in the terminal running `dnh`
# ---------------------------------------------------------------------------
logger = logging.getLogger("dnh")
if not logger.handlers:
    _h = logging.StreamHandler(sys.stderr)
    _h.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(name)s: %(message)s",
                                      datefmt="%H:%M:%S"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)
    logger.propagate = False


app = FastAPI(title="dnh")

# Module-level singletons — monkeypatched in tests
_persistence = Persistence(base_dir=pathlib.Path("campaigns"))


def _load_ruleset() -> Ruleset:
    data = json.loads((_PKG / "rulesets" / "default-d20.json").read_text(encoding="utf-8"))
    return Ruleset(**data)


def _make_llm() -> LLM:
    base_url = os.environ.get("DNH_LLM_BASE_URL", "http://localhost:11434")
    model = os.environ.get("DNH_LLM_MODEL", "llama3")
    logger.info("LLM config: base_url=%s  model=%s", base_url, model)
    return OpenAICompatibleAdapter(base_url=base_url, model=model, stream=True)


_ruleset = _load_ruleset()


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return slug or "campaign"


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------

class CreateCampaignRequest(BaseModel):
    name: str
    ruleset_id: str = "default-d20"
    rng_seed: int = 42


class TurnRequest(BaseModel):
    player_input: str
    turn_number: int = 0


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/config")
def get_config() -> dict[str, Any]:
    """Runtime LLM config so the UI can show which model is in use."""
    return {
        "model": os.environ.get("DNH_LLM_MODEL", "llama3"),
        "base_url": os.environ.get("DNH_LLM_BASE_URL", "http://localhost:11434"),
    }


@app.post("/campaigns", status_code=201)
def create_campaign(body: CreateCampaignRequest) -> dict[str, Any]:
    campaign_id = f"{_slugify(body.name)}_{uuid.uuid4().hex[:6]}"
    campaign = Campaign(
        id=campaign_id,
        name=body.name,
        ruleset_id=body.ruleset_id,
        rng_seed=body.rng_seed,
        game_time=GameTime(),
    )
    _persistence.init_campaign(campaign_id)
    _persistence.save_campaign(campaign)

    pc = Character(
        id="pc_hero",
        name="Hero",
        kind="pc",
        ruleset_id=body.ruleset_id,
        attributes={"str": 10, "dex": 10, "int": 10, "cha": 10, "wil": 10},
        location="loc_start",
    )
    _persistence.save_pc(campaign_id, pc)

    loc = Location(id="loc_start", name="Starting Area", description="Your adventure begins here.")
    _persistence.save_location(campaign_id, loc)

    scene = Scene(location="loc_start", present=["pc_hero"])
    _persistence.save_scene(campaign_id, scene)

    return {"id": campaign_id, "name": body.name}


@app.get("/campaigns/{campaign_id}")
def get_campaign(campaign_id: str) -> dict[str, Any]:
    try:
        campaign = _persistence.load_campaign(campaign_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign.model_dump()


@app.post("/campaigns/{campaign_id}/turn")
async def run_turn_endpoint(campaign_id: str, body: TurnRequest) -> EventSourceResponse:
    try:
        _persistence.load_campaign(campaign_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Campaign not found")

    loop = asyncio.get_running_loop()
    # queue items: (event_name, data) tuples, or None as the done sentinel
    queue: asyncio.Queue[tuple[str, str] | None] = asyncio.Queue()
    result_holder: list[Any] = []

    def on_token(token: str) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, ("token", token))

    def on_reasoning(token: str) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, ("reasoning", token))

    orchestrator = Orchestrator(
        llm=_make_llm(),
        ruleset=_ruleset,
        persistence=_persistence,
        campaign_id=campaign_id,
        on_token=on_token,
        on_reasoning=on_reasoning,
    )

    logger.info("turn %s [%s]: player_input=%r", body.turn_number, campaign_id, body.player_input)

    def run_sync() -> None:
        try:
            logger.info("turn %s: calling orchestrator…", body.turn_number)
            result = orchestrator.run_turn(body.player_input, body.turn_number)
            logger.info("turn %s: done — %d chars narration, %d tool calls",
                        body.turn_number, len(result.narration or ""), len(result.tool_log))
            result_holder.append(result)
        except Exception as exc:
            logger.exception("turn %s: orchestrator FAILED", body.turn_number)
            result_holder.append(exc)
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    loop.run_in_executor(None, run_sync)

    async def generate():
        while True:
            item = await queue.get()
            if item is None:
                result = result_holder[0] if result_holder else None
                if isinstance(result, Exception):
                    # Include the exception type so the browser shows something actionable
                    msg = f"{type(result).__name__}: {result}"
                    yield {"event": "error", "data": msg}
                else:
                    done_data: dict[str, Any] = {
                        "turn_number": result.turn_number if result else body.turn_number,
                        "tool_log": result.tool_log if result else [],
                    }
                    yield {"event": "done", "data": json.dumps(done_data)}
                break
            event_name, data = item
            yield {"event": event_name, "data": data}

    return EventSourceResponse(generate())


@app.get("/campaigns/{campaign_id}/log")
def get_log(campaign_id: str, n: int = 20) -> list[dict[str, Any]]:
    log_path = _persistence.campaign_dir(campaign_id) / "log.jsonl"
    if not log_path.exists():
        return []
    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    entries: list[dict[str, Any]] = []
    for line in lines[-n:]:
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return entries


# Serve frontend — must be last so API routes take priority
from fastapi.staticfiles import StaticFiles  # noqa: E402

_frontend_ref = _PKG / "frontend"
try:
    _frontend_path = str(_frontend_ref)
    if pathlib.Path(_frontend_path).is_dir():
        app.mount("/", StaticFiles(directory=_frontend_path, html=True), name="static")
except Exception:
    pass
