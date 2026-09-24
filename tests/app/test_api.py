"""Tests for the FastAPI application endpoints."""
from __future__ import annotations

import json

import pytest
from httpx import ASGITransport, AsyncClient

import dnh.app.main as main_mod
from dnh.engine.persistence import Persistence
from dnh.llm.providers.fake_provider import FakeProviderAdapter


def _simple_llm(text: str = "You look around."):
    def backend(messages, tools, system):
        return {"text": text, "tool_calls": [], "stop_reason": "stop"}
    return FakeProviderAdapter(backend=backend)


@pytest.fixture
async def client(monkeypatch, tmp_path):
    p = Persistence(base_dir=tmp_path)
    monkeypatch.setattr(main_mod, "_persistence", p)
    monkeypatch.setattr(main_mod, "_make_llm", lambda: _simple_llm())
    async with AsyncClient(
        transport=ASGITransport(app=main_mod.app),
        base_url="http://test",
    ) as c:
        yield c


async def _collect_sse(client, url: str, json_body: dict) -> list[dict]:
    """POST url, collect all SSE events as list of {event, data} dicts."""
    events: list[dict] = []
    current: dict[str, str] = {}
    async with client.stream("POST", url, json=json_body) as response:
        async for line in response.aiter_lines():
            if line.startswith("event:"):
                current["event"] = line[6:].strip()
            elif line.startswith("data:"):
                current["data"] = line[5:].strip()
            elif line == "" and current:
                events.append(dict(current))
                current = {}
    if current:
        events.append(current)
    return events


# ---------------------------------------------------------------------------
# Test 1 — create campaign returns 201 with id + name, dir is created
# ---------------------------------------------------------------------------

async def test_create_campaign(client, tmp_path):
    resp = await client.post("/campaigns", json={
        "name": "Test Campaign",
        "ruleset_id": "default-d20",
        "rng_seed": 42,
    })
    assert resp.status_code == 201
    data = resp.json()
    assert "id" in data
    assert data["name"] == "Test Campaign"
    assert (tmp_path / data["id"] / "campaign.json").exists()


# ---------------------------------------------------------------------------
# Test 2 — get campaign returns 200 with full campaign object
# ---------------------------------------------------------------------------

async def test_get_campaign(client):
    create_resp = await client.post("/campaigns", json={
        "name": "My Campaign", "ruleset_id": "default-d20", "rng_seed": 1,
    })
    cid = create_resp.json()["id"]

    resp = await client.get(f"/campaigns/{cid}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == cid
    assert data["name"] == "My Campaign"
    assert "ruleset_id" in data


# ---------------------------------------------------------------------------
# Test 3 — get nonexistent campaign → 404
# ---------------------------------------------------------------------------

async def test_get_nonexistent_campaign(client):
    resp = await client.get("/campaigns/does_not_exist")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Test — /config exposes the active LLM model
# ---------------------------------------------------------------------------

async def test_get_config(client, monkeypatch):
    monkeypatch.setenv("DNH_LLM_MODEL", "my-test-model")
    monkeypatch.setenv("DNH_LLM_BASE_URL", "http://example:9999")
    resp = await client.get("/config")
    assert resp.status_code == 200
    data = resp.json()
    assert data["model"] == "my-test-model"
    assert data["base_url"] == "http://example:9999"


# ---------------------------------------------------------------------------
# Test 4 — run a turn, collect SSE events: ≥1 token event, exactly 1 done event
# ---------------------------------------------------------------------------

async def test_run_turn_sse(client):
    create_resp = await client.post("/campaigns", json={
        "name": "SSE Test", "ruleset_id": "default-d20", "rng_seed": 1,
    })
    cid = create_resp.json()["id"]

    events = await _collect_sse(client, f"/campaigns/{cid}/turn", {
        "player_input": "look around",
        "turn_number": 0,
    })

    token_events = [e for e in events if e.get("event") == "token"]
    done_events = [e for e in events if e.get("event") == "done"]
    assert len(token_events) >= 1, f"No token events received. Events: {events}"
    assert len(done_events) == 1

    done_data = json.loads(done_events[0]["data"])
    assert "turn_number" in done_data
    assert "tool_log" in done_data


# ---------------------------------------------------------------------------
# Test 5 — get log after a turn returns array with one entry
# ---------------------------------------------------------------------------

async def test_get_log_after_turn(client):
    create_resp = await client.post("/campaigns", json={
        "name": "Log Test", "ruleset_id": "default-d20", "rng_seed": 1,
    })
    cid = create_resp.json()["id"]

    await _collect_sse(client, f"/campaigns/{cid}/turn", {
        "player_input": "wait",
        "turn_number": 0,
    })

    resp = await client.get(f"/campaigns/{cid}/log")
    assert resp.status_code == 200
    entries = resp.json()
    assert isinstance(entries, list)
    assert len(entries) == 1
    assert entries[0]["player_input"] == "wait"


# ---------------------------------------------------------------------------
# Test 6 — log ?n param limits results to last n entries
# ---------------------------------------------------------------------------

async def test_log_n_param(client, tmp_path):
    create_resp = await client.post("/campaigns", json={
        "name": "N Param", "ruleset_id": "default-d20", "rng_seed": 1,
    })
    cid = create_resp.json()["id"]

    log_path = tmp_path / cid / "log.jsonl"
    with log_path.open("w", encoding="utf-8") as f:
        for i in range(5):
            f.write(json.dumps({"turn": i, "player_input": f"step {i}"}) + "\n")

    resp = await client.get(f"/campaigns/{cid}/log?n=2")
    assert resp.status_code == 200
    entries = resp.json()
    assert len(entries) == 2
    assert entries[0]["turn"] == 3
    assert entries[1]["turn"] == 4
