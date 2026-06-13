import json
import pathlib
import pytest

from dnh.engine.models import Campaign, Character, Location, Scene, GameTime
from dnh.engine.persistence import Persistence


@pytest.fixture
def store(tmp_path):
    return Persistence(base_dir=tmp_path)


@pytest.fixture
def campaign():
    return Campaign(
        id="camp_test", name="Test Campaign",
        ruleset_id="default-d20", rng_seed=42,
        game_time=GameTime(day=1, segment="morning"),
        created_at="2026-06-13T00:00:00",
        last_saved="2026-06-13T00:00:00",
    )


@pytest.fixture
def pc():
    return Character(
        id="pc_hero", name="Hero", kind="pc",
        ruleset_id="default-d20",
        attributes={"str": 3, "dex": 2, "int": 4, "cha": 3, "wil": 5},
        resources={"hp": 20},
    )


@pytest.fixture
def npc():
    return Character(
        id="npc_mara", name="Mara", kind="npc",
        ruleset_id="default-d20",
        attributes={"str": 2, "dex": 3, "int": 4, "cha": 5, "wil": 3},
    )


@pytest.fixture
def location():
    return Location(
        id="loc_mall", name="Mall",
        description="A shopping mall.",
        connections=["loc_street"],
    )


@pytest.fixture
def scene():
    return Scene(
        location="loc_mall",
        present=["pc_hero", "npc_mara"],
        contested=False,
    )


def test_init_campaign_creates_dirs(store, campaign):
    store.init_campaign(campaign.id)
    d = store.campaign_dir(campaign.id)
    assert (d / "npcs").is_dir()
    assert (d / "world").is_dir()


def test_save_load_campaign_roundtrip(store, campaign):
    store.init_campaign(campaign.id)
    store.save_campaign(campaign)
    loaded = store.load_campaign(campaign.id)
    assert loaded.id == campaign.id
    assert loaded.rng_seed == campaign.rng_seed
    assert loaded.game_time.segment == "morning"


def test_save_load_pc_roundtrip(store, campaign, pc):
    store.init_campaign(campaign.id)
    store.save_pc(campaign.id, pc)
    loaded = store.load_pc(campaign.id)
    assert loaded.id == pc.id
    assert loaded.attributes["str"] == 3


def test_save_load_npc_roundtrip(store, campaign, npc):
    store.init_campaign(campaign.id)
    store.save_npc(campaign.id, npc)
    loaded = store.load_npc(campaign.id, npc.id)
    assert loaded.id == npc.id
    assert loaded.name == "Mara"


def test_list_npcs(store, campaign, npc):
    store.init_campaign(campaign.id)
    store.save_npc(campaign.id, npc)
    ids = store.list_npcs(campaign.id)
    assert npc.id in ids


def test_save_load_location_roundtrip(store, campaign, location):
    store.init_campaign(campaign.id)
    store.save_location(campaign.id, location)
    loaded = store.load_location(campaign.id, location.id)
    assert loaded.id == location.id
    assert "loc_street" in loaded.connections


def test_list_locations(store, campaign, location):
    store.init_campaign(campaign.id)
    store.save_location(campaign.id, location)
    ids = store.list_locations(campaign.id)
    assert location.id in ids


def test_save_load_scene_roundtrip(store, campaign, scene):
    store.init_campaign(campaign.id)
    store.save_scene(campaign.id, scene)
    loaded = store.load_scene(campaign.id)
    assert loaded.location == "loc_mall"
    assert "pc_hero" in loaded.present


def test_append_log_creates_file(store, campaign):
    store.init_campaign(campaign.id)
    store.append_log(campaign.id, {"turn": 1, "input": "hello"})
    log_path = store.campaign_dir(campaign.id) / "log.jsonl"
    assert log_path.exists()
    lines = log_path.read_text().strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["turn"] == 1


def test_append_log_appends_multiple(store, campaign):
    store.init_campaign(campaign.id)
    store.append_log(campaign.id, {"turn": 1})
    store.append_log(campaign.id, {"turn": 2})
    log_path = store.campaign_dir(campaign.id) / "log.jsonl"
    lines = log_path.read_text().strip().splitlines()
    assert len(lines) == 2
