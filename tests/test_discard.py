"""Testes sem rede da limpeza: o que dá para descartar sem perder o item de vez."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aqw_sniffer.discard import Checker, parse_availability, verdict  # noqa: E402

TAG = '<img src="https://aqwwiki.wdfiles.com/local--files/image-tags/{}.png" class="image" />'


def page(title, body):
    return f'<div id="page-title">{title}</div><div id="page-content">{body}</div>'


def item_page(title, locations, price="N/A", head="", rarity="Awesome Rarity", sellback="0 Gold", notes=""):
    lis = "".join(f"<li>{loc}</li>" for loc in locations)
    return page(title, f"""{head}<p><strong>Locations:</strong></p><ul>{lis}</ul>
<p><strong>Price:</strong> {price}<br /><strong>Sellback:</strong> {sellback}<br />
<strong>Rarity:</strong> {rarity}<br /><strong>Description:</strong> x.</p>{notes}""")


PAGES = {
    "free-sword": item_page("Free Sword", ['<a href="/battleon">Battleon</a>']),
    "gone-helm": item_page("Gone Helm", ['<a href="/old-war">Old War</a>'], head=TAG.format("rarelarge")),
    "candy": item_page("Candy", ['<a href="/candy-farm">Candy Farm</a>'],
                       head='<a href="/mogloween">' + TAG.format("mogloween") + "</a>" + TAG.format("seasonallarge")),
    # Item sem etiqueta no topo, mas os dois lugares que davam ele foram removidos.
    "old-cape": item_page("Old Cape", ['<a href="/a">A</a> ' + TAG.format("raresmall"),
                                       '<a href="/b">B</a> ' + TAG.format("raresmall")]),
    # Um lugar raro e outro normal: ainda dá para pegar.
    "mixed-axe": item_page("Mixed Axe", ['<a href="/a">A</a> ' + TAG.format("raresmall"), '<a href="/c">C</a>']),
    "member-armor": item_page("Member Armor", ['<a href="/m">M</a> ' + TAG.format("legendsmall")],
                              head=TAG.format("legendlarge")),
    "leaving-pet": item_page("Leaving Pet", ['<a href="/p">P</a>'], head=TAG.format("pseudolarge")),
    "noted": item_page("Noted", ['<a href="/x">X</a>'],
                       notes="<p><strong>Notes:</strong> This item is no longer available.</p>"),
    "wendigo": page("Wendigo", '<p>Wendigo usually refers to:</p><ul><li><a href="/wendigo-armor">Wendigo (Armor)</a></li>'
                               '<li><a href="/wendigo-monster">Wendigo (Monster)</a></li></ul>'),
    "wendigo-armor": item_page("Wendigo (Armor)", ['<a href="/cloister">The Cloister</a>']),
    # Duas versões com o mesmo nome; o preço de venda (custo/4) aponta qual é a do jogo.
    "twin": page("Twin", '<p>Twin usually refers to:</p><ul><li><a href="/twin-1">Twin (1)</a></li>'
                         '<li><a href="/twin-2">Twin (2)</a></li></ul>'),
    # Versão AC normal e versão de teste (PTR, só membro): a sua é a AC de jogador livre.
    "necro": page("Necro", '<p>Necro usually refers to:</p><ul><li><a href="/necro-ac">Necro (AC)</a></li>'
                           '<li><a href="/necro-ptr">Necro (PTR)</a></li></ul>'),
    "necro-ac": item_page("Necro (AC)", ['<a href="/s">Shop</a>'], head=TAG.format("aclarge")),
    "necro-ptr": item_page("Necro (PTR)", ['<a href="/t">Test</a>'],
                           head=TAG.format("legendlarge") + TAG.format("ptrlarge") + TAG.format("rarelarge")),
    "twin-1": item_page("Twin (1)", ['<a href="/a">A</a>'], sellback="250 Gold"),
    "twin-2": item_page("Twin (2)", ['<a href="/a">A</a>'], head=TAG.format("rarelarge"), sellback="5,000 Gold"),
}


class FakeWiki:
    def parsed(self, kind, slug, ver, parse):
        raw = PAGES.get(slug)
        return parse(raw) if raw is not None else None


def item(name, stype="Sword", **kw):
    base = {"id": 1, "itemId": 1, "name": name, "type": stype, "section": "inventory", "qty": 1, "stack": 1,
            "ac": False, "member": False, "rarity": 13, "rarityName": "Awesome", "cost": 0, "equipped": False}
    return {**base, **kw}


def status(name, member=False, **kw):
    return Checker(FakeWiki()).check(item(name, **kw), member)["status"]


def test_tags():
    info = parse_availability(PAGES["candy"])
    assert info["itemTags"] == ["seasonal"] and info["events"] == ["mogloween"]
    info = parse_availability(PAGES["old-cape"])
    assert [r["tags"] for r in info["locations"]] == [["rare"], ["rare"]]


def test_verdicts():
    assert status("Free Sword") == "safe"
    assert status("Gone Helm") == "keep"
    assert status("Old Cape") == "keep"
    assert status("Mixed Axe") == "safe"
    assert status("Candy", stype="Item") == "seasonal"
    assert status("Leaving Pet", stype="Pet") == "caution"
    assert status("Noted") == "keep"
    assert status("Not On Wiki") == "check"


def test_member_and_ac():
    assert status("Member Armor", stype="Armor", member=False) == "caution"
    assert status("Member Armor", stype="Armor", member=True) == "safe"
    assert status("Free Sword", ac=True) == "caution"  # recuperar custa AC de novo
    assert status("Free Sword", rarity=50, rarityName="Seasonal") == "check"  # jogo e wiki discordam


def test_disambiguation():
    r = Checker(FakeWiki()).check(item("Wendigo", stype="Armor"), False)
    assert r["status"] == "safe" and r["slug"] == "wendigo-armor"
    # custo 1000 -> venda 250: é a versão (1), que não é rara
    assert status("Twin", cost=1000) == "safe"
    # sem como saber qual versão: fica a mais cautelosa
    assert status("Twin", cost=0) == "keep"
    # a versão de membro/PTR não é a de quem tem o item AC sem ser membro
    r = Checker(FakeWiki()).check(item("Necro", stype="Class", ac=True), False)
    assert r["slug"] == "necro-ac" and r["status"] == "caution"


def test_verdict_reason_mentions_event_month():
    v = verdict(item("Candy"), parse_availability(PAGES["candy"]), False)
    assert "outubro" in v["reason"]


def test_bank_scope_skips_ac_and_classes():
    from aqw_sniffer.discard import check_inventory
    items = [item("Free Sword", section="bank"), item("Gone Helm", section="bank"),
             item("Necro", stype="Class", section="bank", ac=True), item("Old Cape", section="bank", ac=True),
             item("Wendigo", stype="Class", section="bank"), item("Candy", stype="Item")]
    r = check_inventory(FakeWiki(), items, {"bankSlots": 3}, scope="bank")
    names = sorted(i["name"] for g in r["groups"].values() for i in g)
    assert names == ["Free Sword", "Gone Helm"]  # AC não ocupa espaço; classe e inventário ficam de fora
    assert r["skipped"] == {"classes": 1, "equipped": 0, "ac": 2}
    assert r["slots"] == {"used": 2, "max": 3}


def test_inventory_pools():
    from aqw_sniffer.analysis import cleanup
    items = [item("Free Sword"), item("Ac Helm", stype="Helm", ac=True), item("Warrior", stype="Class"),
             item("Potion", stype="Item"), item("Quest Thing", stype="Quest Item"), item("Ore", stype="Resource"),
             item("Bank Sword", section="bank"), item("Bank Potion", stype="Item", section="bank"),
             item("Bank AC", section="bank", ac=True)]
    inv, bank, _ = cleanup(items, {"bagSlots": 10, "bankSlots": 5})["slots"]
    # só a espada gasta espaço da mochila; classe, Misc e AC ficam fora
    assert (inv["used"], inv["classes"], inv["misc"], inv["free"]) == (1, 1, 3, 1)
    assert (bank["used"], bank["free"]) == (2, 1)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
