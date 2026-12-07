"""Testes sem rede das funções novas: farm ao vivo, privacidade do log, análise e leitura da wiki."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aqw_sniffer.analysis import analyze, diff, faction_list  # noqa: E402
from aqw_sniffer.collector import redact  # noqa: E402
from aqw_sniffer.farm import FarmTracker  # noqa: E402
from aqw_sniffer.planner import Planner, parse_item  # noqa: E402
from aqw_sniffer.wiki import quest_tab, node_fields  # noqa: E402

ITEM_PAGE = """<div id="page-title">Dual Thing</div><div id="page-content">
<p><strong>Locations:</strong></p><ul><li><a href="/some-shop">Some Shop</a> - <a href="/somewhere">Somewhere</a> (Rank 10 Good required)</li></ul>
<p><strong>Price:</strong></p><ul><li>0 AC</li><li>Merge the following:<ul>
<li><a href="/thing-axe">Thing (Axe)</a> x1</li><li><a href="/shard">Shard</a> x25</li><li>'Some Quest'</li></ul></li></ul>
<p><strong>Rarity:</strong> Rare Rarity<br /><strong>Description:</strong> Shiny.</p>
</div><div id="wad-aqwwiki-below-content"></div>"""

QUEST_PAGE = """<div id="page-content"><div class="yui-navset"><ul class="yui-nav"><li><em>First</em></li><li><em>Legion Fealty 4</em></li></ul>
<div class="yui-content"><div><p>a</p></div><div><p>Text</p><p><strong>Items Required:</strong></p><ul>
<li>Exalted Crown x10<ul><li>Merge from <a href="/dage-shop">Dage Shop</a></li></ul></li></ul></div></div></div></div>"""


def _page(body):
    return f'<div id="page-title">x</div><div id="page-content">{body}</div><div id="wad-aqwwiki-below-content"></div>'


PLAN_PAGES = {
    "final-class": _page("""<p><strong>Locations:</strong></p><ul><li><a href="/hero-quests">Step Two</a></li></ul>
<p><strong>Price:</strong> N/A (Reward from the '<a href="/hero-quests">Step Two</a>' quest)</p>"""),
    "hero-quests": _page("""<div class="yui-navset"><ul class="yui-nav"><li><em>Step One</em></li><li><em>Step Two</em></li></ul>
<div class="yui-content">
<div><p><strong>Requirements:</strong></p><ul><li>Must have Rank 5 Good.</li></ul>
<p><strong>Items Required:</strong></p><ul><li>N/A</li></ul></div>
<div><p><strong>Requirements:</strong></p><ul><li>Must be Level 60.</li><li>Must have completed the previous quest.</li>
<li>Must have the following items in your inventory:<ul><li><a href="/old-armor">Old Armor</a></li></ul></li></ul>
<p><strong>Items Required:</strong></p><ul><li>Boss Horn x4 (Stacks up to 10)<ul><li>Dropped by <a href="/boss">Boss</a></li></ul></li></ul></div>
</div></div>"""),
    "old-armor": _page("""<p><strong>Locations:</strong></p><ul><li><a href="/armor-merge">Armor Merge</a></li></ul>
<p><strong>Price:</strong></p><ul><li>Merge the following:<ul><li><a href="/shard">Shard</a> x10</li>
<li><a href="/gold-voucher-25k">Gold Voucher 25k</a> x2</li></ul></li></ul>"""),
    "shard": _page("""<p><strong>Locations:</strong></p><ul><li><a href="/cave">Cave</a></li></ul>
<p><strong>Price:</strong> N/A</p><ul><li>Dropped by all monsters in the following areas:<ul><li><a href="/cave">Cave</a></li></ul></li></ul>"""),
    "gold-voucher-25k": _page("""<p><strong>Locations:</strong></p><ul><li><a href="/gardenquest-merge">GardenQuest Merge</a></li></ul>
<p><strong>Price:</strong> 25,000 Gold</p>"""),
}


def run():
    # privacidade: e-mail e IP nunca vão para o log
    out = redact('{"strEmail":"a@b.com","strIP":"1.2.3.4","intGold":5}')
    assert "a@b.com" not in out and "1.2.3.4" not in out and '"intGold":5' in out

    # farm ao vivo
    f = FarmTracker(lambda i: {"sName": "Shard", "iStk": 30} if i == 7 else None)
    f.handle("addGoldExp", {"intGold": 100, "intExp": 50, "typ": "m"})
    f.handle("addGoldExp", {"intGold": 100, "intExp": 50, "typ": "m"})
    f.handle("getQuests", {"quests": {"55": {"QuestID": 55, "sName": "Q", "turnin": [{"ItemID": 7, "iQty": 30}]}}})
    f.handle("acceptQuest", {"bSuccess": 1, "QuestID": 55})
    f.handle("addItems", {"items": {"7": {"iQty": 30, "iQtyNow": 30}}})
    f.handle("ccqr", {"bSuccess": 1, "QuestID": 55, "sName": "Q", "rewardObj": {"intGold": 1000, "intExp": 0}})
    s = f.summary()
    assert s["kills"] == 2 and s["gold"] == 1200 and s["questsDone"] == 1, s
    assert s["items"][0]["name"] == "Shard" and s["capped"], s["items"]
    assert s["quests"][0]["ready"], s["quests"]

    # farm: reputação, mapa, chance de drop, daily marcada sozinha, nível
    done = []
    f = FarmTracker(lambda i: None, lambda fid: "Good" if fid == 1 else None)
    f.on_quest_done = lambda qid, name: done.append(name)
    f.handle("moveToArea", {"strMapName": "Battleunderb", "areaName": "battleunderb-9"})
    assert not f.started, "trocar de mapa não começa sessão"
    for _ in range(4):
        f.handle("addGoldExp", {"intGold": 10, "intExp": 5, "typ": "m", "iRep": 50, "FactionID": 1})
    f.handle("addItems", {"items": {"9": {"sName": "Bone", "iQty": 1}}})
    f.handle("ccqr", {"bSuccess": 1, "QuestID": 3, "sName": "Mine Crafting", "rewardObj": {"intGold": 5, "iRep": 100, "FactionID": 1}})
    s = f.summary()
    assert s["map"] == "battleunderb" and s["maps"][0]["kills"] == 4 and s["maps"][0]["rep"] == 300, s["maps"]
    assert s["rep"][0] == {"id": 1, "name": "Good", "gained": 300, "perHour": s["rep"][0]["perHour"]}, s["rep"]
    assert s["items"][0]["killsPer"] == 4.0 and done == ["Mine Crafting"], (s["items"], done)

    # coleta: só o nosso equipItem conta; reputação e XP ao vivo
    import tempfile
    from aqw_sniffer.app import CaptureSession, Dailies
    from aqw_sniffer.collector import Collector
    from aqw_sniffer.protocol import Message
    with tempfile.TemporaryDirectory() as d:
        col = Collector(Path(d), on_event=lambda _t: None)
        col.uid = 7
        col.factions = [{"id": 1, "name": "Good", "rep": 1000}]
        col.player = {"level": 10, "exp": 100, "expToLevel": 1000}
        col.sections["inventory"] = {1: {"ItemID": 50, "sName": "Old Helm", "sType": "Helm", "bEquip": 1, "sMeta": "gold:1.1"},
                                     2: {"ItemID": 51, "sName": "Gold Helm", "sType": "Helm", "sMeta": "gold:1.5"}}

        def send(o):
            import json as _j
            col.handle(Message(direction="in", kind="json", cmd=o["cmd"], raw=_j.dumps(o), data={"b": {"o": o}}))
        send({"cmd": "equipItem", "uid": 99, "ItemID": 51, "sType": "Helm"})
        assert col.equipped_now()["Helm"]["ItemID"] == 50, "equip de outro jogador não conta"
        send({"cmd": "addGoldExp", "typ": "m", "intGold": 1, "intExp": 50, "iRep": 200, "FactionID": 1})
        assert col.factions[0]["rep"] == 1200 and col.player["exp"] == 150, (col.factions, col.player)
        sess = CaptureSession.__new__(CaptureSession)
        sess._gear_cache = None
        gear = sess._gear(col)
        assert gear[0]["key"] == "gold" and gear[0]["current"] == 10 and gear[0]["swaps"][0]["name"] == "Gold Helm", gear
        send({"cmd": "equipItem", "uid": 7, "ItemID": 51, "sType": "Helm", "sMeta": "gold:1.5"})
        assert sess._gear(col)[0]["swaps"] == [], "já usa o melhor"

        dl = Dailies(Path(d) / "dailies.json")
        dl.write({"items": [{"id": "a", "name": "Embrace Your Chaos (Daily)", "freq": "daily", "doneAt": None}], "weeklyDay": 1})
        assert dl.mark_done("Embrace Your Chaos") == "Embrace Your Chaos (Daily)" and dl.read()["items"][0]["doneAt"]
        assert dl.mark_done("Outra Quest") is None and dl.rev == 1

    # reputação: mesma tabela das classes
    fl = faction_list([{"name": "Good", "rep": 302500}, {"name": "Evil", "rep": 1000}])
    assert fl[0]["rank"] == 10 and fl[1]["rank"] == 2 and fl[1]["next"] == 2600, fl

    # diferença entre capturas
    a = {"inventory": [{"ItemID": 1, "sName": "Ore", "iQty": 5, "iStk": 99, "sType": "Item"}]}
    b = {"inventory": [{"ItemID": 1, "sName": "Ore", "iQty": 9, "iStk": 99, "sType": "Item"},
                       {"ItemID": 2, "sName": "Hat", "iQty": 1, "sType": "Helm", "sMeta": "gold:1.25"}]}
    d = diff(a, b, {"player": {"gold": 10}}, {"player": {"gold": 25}})
    assert [i["name"] for i in d["added"]] == ["Hat"] and d["changed"][0]["delta"] == 4 and d["gold"] == 15, d
    g = analyze(b)["gear"]
    assert g[0]["key"] == "gold" and g[0]["picks"][0]["slotLabel"] == "Elmo", g

    # leitura de página de item (merge + rank) e de aba de quest
    info = parse_item(ITEM_PAGE)
    names = [m["name"] for m in info["materials"]]
    assert names == ["Thing (Axe)", "Shard"], names
    assert info["materials"][1]["need"] == 25 and info["materials"][1]["slug"] == "shard"
    assert info["ranks"] == [{"rank": 10, "faction": "Good"}], info["ranks"]
    body = quest_tab(QUEST_PAGE, "Legion Fealty 4")
    assert body is not None and node_fields(body)["Items Required"]["lists"]

    # planejador: segue a quest, a quest anterior, item no inventário, merge e drop até o fim
    class FakeWiki:
        def fetch(self, slug, ttl=0):
            return PLAN_PAGES.get(slug)

    r = Planner(FakeWiki()).plan("Final Class", {"shard": 3}, {"Good": 4}, level=50)
    root = r["root"]
    q = root["quest"]
    assert root["via"] == "quest" and q["name"] == "Step Two" and q["level"] == 60 and q["levelOk"] is False, q
    kinds = [c.get("kind") + ":" + c["name"] for c in q["children"]]
    assert kinds == ["quest:Step One", "item:Old Armor", "item:Boss Horn"], kinds
    armor = q["children"][1]
    assert armor["role"] == "inventory" and armor["via"] == "merge", armor
    assert [(m["name"], m["need"], m["have"], m["via"]) for m in armor["children"]] == [
        ("Shard", 10, 3, "drop"), ("Gold Voucher 25k", 2, 0, "shop")], armor["children"]
    assert q["children"][0]["ranks"] == [{"rank": 5, "faction": "Good", "have": 4}], q["children"][0]
    assert q["children"][2]["need"] == 4 and q["children"][2]["hints"], q["children"][2]
    print("OK: farm, privacidade, reputação, histórico, equipamento, wiki e planejador funcionando")


if __name__ == "__main__":
    run()
