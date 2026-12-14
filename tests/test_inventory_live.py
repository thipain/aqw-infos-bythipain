"""Inventário ao vivo: venda, descarte, banco e fichas de item que não são suas."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aqw_sniffer.analysis import analyze  # noqa: E402
from aqw_sniffer.collector import Collector  # noqa: E402
from aqw_sniffer.protocol import Message  # noqa: E402


def msg(cmd, **o):
    return Message("in", "json", cmd, "", {"b": {"o": {"cmd": cmd, **o}}})


def item(iid, cid, name, stype="Sword", qty=1, stk=1):
    return {"ItemID": iid, "CharItemID": cid, "sName": name, "sType": stype, "iQty": qty, "iStk": stk}


def collector():
    c = Collector(Path(tempfile.mkdtemp()), on_event=lambda _t: None)
    c.character = "Teste"
    c.handle(msg("loadInventoryBig", items=[item(1, 101, "Espada"), item(2, 102, "Bone", "Item", 16, 20),
                                            item(3, 103, "Elmo", "Helm"),
                                            {"ItemID": 9, "sName": "Ficha de loja", "sType": "Polearm"}]))
    return c


def inv(c):
    return sorted(i["sName"] for i in c.sections["inventory"].values())


def test_ghost_items_are_not_inventory():
    c = collector()
    assert inv(c) == ["Bone", "Elmo", "Espada"]
    assert c.item_def(9)["sName"] == "Ficha de loja"  # o farm ainda acha o nome


def test_sell_and_remove():
    c = collector()
    c.handle(msg("sellItem", CharItemID=101, bitSuccess=1))
    c.handle(msg("removeItem", CharItemID=102, iQty=6, bitSuccess=1))
    assert inv(c) == ["Bone", "Elmo"]
    assert c.sections["inventory"][102]["iQty"] == 10
    c.handle(msg("removeItem", CharItemID=102, iQty=10, bitSuccess=1))
    assert inv(c) == ["Elmo"]
    c.handle(msg("sellItem", CharItemID=103, bitSuccess=0))  # falhou no servidor: nada muda
    assert inv(c) == ["Elmo"]


def test_bank_moves():
    c = collector()
    c.handle(msg("bankFromInv", ItemID=3, CharItemID=103, bSuccess=1))
    assert inv(c) == ["Bone", "Espada"]
    assert [i["sName"] for i in c.sections["bank"].values()] == ["Elmo"]
    c.handle(msg("bankToInv", ItemID=3, CharItemID=103, bSuccess=1))
    assert inv(c) == ["Bone", "Elmo", "Espada"] and not c.sections["bank"]


def test_old_captures_skip_ghosts():
    data = analyze({"inventory": [item(1, 101, "Espada"), {"ItemID": 9, "sName": "Ficha", "sType": "Item"}]})
    assert [i["name"] for i in data["items"]] == ["Espada"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
