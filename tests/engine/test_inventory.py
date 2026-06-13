import pytest
from dnh.engine.models import Character, InventoryItem
from dnh.engine.inventory import InventoryManager


def make_char(char_id: str) -> Character:
    return Character(id=char_id, name=char_id, kind="pc", ruleset_id="default-d20")


def test_add_new_item():
    mgr = InventoryManager()
    actor = make_char("pc")
    item = InventoryItem(id="item_sword", name="Sword", qty=1)
    mgr.add(actor, item)
    assert len(actor.inventory) == 1
    assert actor.inventory[0].id == "item_sword"


def test_add_same_id_increments_qty():
    mgr = InventoryManager()
    actor = make_char("pc")
    mgr.add(actor, InventoryItem(id="item_potion", name="Potion", qty=1))
    mgr.add(actor, InventoryItem(id="item_potion", name="Potion", qty=2))
    assert len(actor.inventory) == 1
    assert actor.inventory[0].qty == 3


def test_remove_decrements_qty():
    mgr = InventoryManager()
    actor = make_char("pc")
    mgr.add(actor, InventoryItem(id="item_arrow", name="Arrow", qty=10))
    mgr.remove(actor, "item_arrow", qty=3)
    assert actor.inventory[0].qty == 7


def test_remove_to_zero_removes_entry():
    mgr = InventoryManager()
    actor = make_char("pc")
    mgr.add(actor, InventoryItem(id="item_key", name="Key", qty=1))
    mgr.remove(actor, "item_key", qty=1)
    assert len(actor.inventory) == 0


def test_remove_excess_qty_raises():
    mgr = InventoryManager()
    actor = make_char("pc")
    mgr.add(actor, InventoryItem(id="item_coin", name="Coin", qty=2))
    with pytest.raises(ValueError, match="insufficient"):
        mgr.remove(actor, "item_coin", qty=5)


def test_remove_unknown_item_raises():
    mgr = InventoryManager()
    actor = make_char("pc")
    with pytest.raises(ValueError, match="not found"):
        mgr.remove(actor, "item_ghost")


def test_transfer_moves_item():
    mgr = InventoryManager()
    src = make_char("pc")
    dst = make_char("npc_mara")
    mgr.add(src, InventoryItem(id="item_ledger", name="Ledger", qty=1))
    mgr.transfer(src, dst, "item_ledger", qty=1)
    assert len(src.inventory) == 0
    assert len(dst.inventory) == 1
    assert dst.inventory[0].id == "item_ledger"
