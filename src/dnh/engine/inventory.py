from __future__ import annotations
from dnh.engine.models import Character, InventoryItem


class InventoryManager:
    def add(self, actor: Character, item: InventoryItem) -> None:
        for existing in actor.inventory:
            if existing.id == item.id:
                existing.qty += item.qty
                return
        actor.inventory.append(item.model_copy())

    def remove(self, actor: Character, item_id: str, qty: int = 1) -> None:
        for i, existing in enumerate(actor.inventory):
            if existing.id == item_id:
                if existing.qty < qty:
                    raise ValueError(
                        f"insufficient qty for '{item_id}': have {existing.qty}, need {qty}"
                    )
                existing.qty -= qty
                if existing.qty == 0:
                    actor.inventory.pop(i)
                return
        raise ValueError(f"Item '{item_id}' not found in inventory")

    def transfer(self, src: Character, dst: Character, item_id: str, qty: int = 1) -> None:
        item = next((it for it in src.inventory if it.id == item_id), None)
        if item is None:
            raise ValueError(f"Item '{item_id}' not found in source inventory")
        self.remove(src, item_id, qty)
        self.add(dst, InventoryItem(id=item_id, name=item.name, qty=qty, tags=item.tags))
