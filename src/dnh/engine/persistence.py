from __future__ import annotations
import json
import pathlib
from dnh.engine.models import Campaign, Character, Location, Scene

CAMPAIGNS_DIR = pathlib.Path("campaigns")


class Persistence:
    def __init__(self, base_dir: pathlib.Path = CAMPAIGNS_DIR) -> None:
        self._base = base_dir

    def campaign_dir(self, campaign_id: str) -> pathlib.Path:
        return self._base / campaign_id

    def init_campaign(self, campaign_id: str) -> None:
        d = self.campaign_dir(campaign_id)
        (d / "npcs").mkdir(parents=True, exist_ok=True)
        (d / "world").mkdir(parents=True, exist_ok=True)

    def save_campaign(self, campaign: Campaign) -> None:
        path = self.campaign_dir(campaign.id) / "campaign.json"
        path.write_text(campaign.model_dump_json(indent=2), encoding="utf-8")

    def load_campaign(self, campaign_id: str) -> Campaign:
        path = self.campaign_dir(campaign_id) / "campaign.json"
        return Campaign.model_validate_json(path.read_text(encoding="utf-8"))

    def save_pc(self, campaign_id: str, pc: Character) -> None:
        path = self.campaign_dir(campaign_id) / "pc.json"
        path.write_text(pc.model_dump_json(indent=2), encoding="utf-8")

    def load_pc(self, campaign_id: str) -> Character:
        path = self.campaign_dir(campaign_id) / "pc.json"
        return Character.model_validate_json(path.read_text(encoding="utf-8"))

    def save_npc(self, campaign_id: str, npc: Character) -> None:
        path = self.campaign_dir(campaign_id) / "npcs" / f"{npc.id}.json"
        path.write_text(npc.model_dump_json(indent=2), encoding="utf-8")

    def load_npc(self, campaign_id: str, npc_id: str) -> Character:
        path = self.campaign_dir(campaign_id) / "npcs" / f"{npc_id}.json"
        return Character.model_validate_json(path.read_text(encoding="utf-8"))

    def list_npcs(self, campaign_id: str) -> list[str]:
        d = self.campaign_dir(campaign_id) / "npcs"
        return [p.stem for p in d.glob("*.json")]

    def save_location(self, campaign_id: str, loc: Location) -> None:
        path = self.campaign_dir(campaign_id) / "world" / f"{loc.id}.json"
        path.write_text(loc.model_dump_json(indent=2), encoding="utf-8")

    def load_location(self, campaign_id: str, loc_id: str) -> Location:
        path = self.campaign_dir(campaign_id) / "world" / f"{loc_id}.json"
        return Location.model_validate_json(path.read_text(encoding="utf-8"))

    def list_locations(self, campaign_id: str) -> list[str]:
        d = self.campaign_dir(campaign_id) / "world"
        return [p.stem for p in d.glob("*.json")]

    def save_scene(self, campaign_id: str, scene: Scene) -> None:
        path = self.campaign_dir(campaign_id) / "scene.json"
        path.write_text(scene.model_dump_json(indent=2), encoding="utf-8")

    def load_scene(self, campaign_id: str) -> Scene:
        path = self.campaign_dir(campaign_id) / "scene.json"
        return Scene.model_validate_json(path.read_text(encoding="utf-8"))

    def append_log(self, campaign_id: str, entry: dict) -> None:
        path = self.campaign_dir(campaign_id) / "log.jsonl"
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, separators=(",", ":")) + "\n")
