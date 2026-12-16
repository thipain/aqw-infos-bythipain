"""Testes sem rede e sem o jogo das funções novas: medidor de dano e avisos dos Ultras, semanais dos Ultras,
busca entre personagens, evolução, Forge, diagnóstico, card da build e as rotas novas do servidor."""
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aqw_sniffer import diagnostics, ultras  # noqa: E402
from aqw_sniffer.app import Dailies  # noqa: E402
from aqw_sniffer.characters import Characters  # noqa: E402
from aqw_sniffer.combat import CombatTracker  # noqa: E402
from aqw_sniffer.forge import Forge, parse_enhancements, parse_quests  # noqa: E402

GUIDE = json.loads((Path(__file__).resolve().parents[1] / "aqw_sniffer" / "web" / "ultra_guide.json").read_text(encoding="utf-8"))


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def area(*mons):
    """moveToArea com (MonMapID, MonID, nome, HP máximo)."""
    return {"strMapName": "teste", "monBranch": [{"MonMapID": mm, "MonID": mid, "intHPMax": hp, "intHP": hp} for mm, mid, _, hp in mons],
            "mondef": [{"MonID": mid, "strMonName": name, "intHPMax": hp} for _, mid, name, hp in mons]}


def hit(target, *dmg, typ="hit"):
    return {"sarsa": [{"cInf": "p:7", "a": [{"hp": d, "type": typ, "tInf": f"m:{target}"} for d in dmg]}]}


def new_tracker():
    clock = Clock()
    t = CombatTracker(lambda: (7, "Hero"), lambda: "Void Highlord", clock=clock)
    return t, clock


def test_combat_meter():
    t, clock = new_tracker()
    t.handle("moveToArea", area((1, 10, "Slime", 1000)))
    t.attack(["%xt%zm%gar%1%0%aa>m:1%wvz%"])
    t.handle("ct", {**hit(1, 100, 50), "m": {"1": {"intHP": 850}}})
    clock.t += 2
    t.handle("ct", {**hit(1, 300, typ="crit"), "m": {"1": {"intHP": 550}}})
    t.handle("ct", hit(1, 0, typ="miss"))
    t.handle("ct", {"sara": [{"actionResult": {"tInf": "p:7", "hp": 40}}]})
    s = t.summary()
    cur = s["current"]
    assert cur["active"] and cur["class"] == "Void Highlord" and cur["target"] == "Slime", cur
    assert cur["damage"] == 450 and cur["maxHit"] == 300 and cur["crits"] == 1 and cur["hits"] == 2 and cur["misses"] == 1, cur
    assert cur["targetDamage"] == 450 and cur["taken"] == 40 and cur["critPct"] == 25, cur
    assert cur["dps"] == 225, cur  # 450 de dano em 2 s

    # 8 s sem dano: a luta acaba e vai para o histórico
    clock.t += 9
    s = t.summary()
    assert s["current"] is None and len(s["fights"]) == 1 and s["fights"][0]["damage"] == 450
    assert s["byClass"][0]["class"] == "Void Highlord"

    # outros jogadores batendo em monstros que você não atacou não contam
    t.handle("ct", {"sarsa": [{"cInf": "p:99", "a": [{"hp": 999, "tInf": "m:1"}]}], "m": {"1": {"intHP": 100}}})
    assert t.summary()["current"] is None
    print("ok  medidor de dano (DPS, crítico, recebido, fim da luta)")


def test_counter_attack_and_party():
    t, clock = new_tracker()
    t.handle("moveToArea", area((1, 10, "Ultra Warden", 5000000)))
    t.attack(["%xt%zm%gar%1%0%aa>m:1%"])
    t.handle("ct", {"anims": [{"cInf": "m:1", "tInf": "p:7", "animStr": "Attack1", "msg": "Ultra Warden prepares a counter attack!!"}]})
    a = t.active_alerts()
    assert a and a[-1]["level"] == "danger" and "Counter Attack" in a[-1]["text"], a
    t.handle("ct", {"a": [{"cmd": "aura+", "tInf": "m:1", "cInf": "m:1", "auras": [{"nam": "Counter Attack", "dur": 5}]}]})
    assert len([x for x in t.active_alerts() if x["key"] == "counter"]) == 1  # o mesmo aviso não empilha
    clock.t += 9
    assert not t.active_alerts()

    t.handle("ct", {"p": {"hero": {"intHP": 2000, "intHPMax": 2000}, "friend": {"intHP": 500, "intHPMax": 1000}}})
    t.handle("ct", {"p": {"hero": {"intHP": 300}}})
    low = [x for x in t.active_alerts() if x["key"] == "lowhp"]
    assert low and low[0]["level"] == "danger", t.active_alerts()
    party = {p["name"]: p for p in t.summary()["party"]}
    assert party["friend"]["pct"] == 50 and party["hero"]["pct"] == 15, party
    t.handle("ct", {"p": {"hero": {"intHP": 0}}})
    assert t.summary()["deaths"] == 1
    print("ok  Counter Attack, HP baixo e vida do grupo")


def test_ultra_rules():
    # Drakath: avisos por marca de HP (20M de vida)
    t, clock = new_tracker()
    t.load_rules(GUIDE)
    assert any(r["boss"] == "Champion Drakath" for r in t.rules)
    t.handle("moveToArea", area((1, 10, "Champion Drakath", 20000000)))
    t.attack(["%xt%zm%gar%1%0%aa>m:1%"])
    t.handle("ct", {**hit(1, 1000000), "m": {"1": {"intHP": 19000000}}})
    assert not [a for a in t.active_alerts() if "18M" in a["text"]]
    clock.t += 1
    t.handle("ct", {**hit(1, 900000), "m": {"1": {"intHP": 18200000}}})
    got = [a for a in t.active_alerts() if "18M" in a["text"]]
    assert got and got[0]["level"] == "danger", t.active_alerts()
    clock.t += 1
    t.handle("ct", {**hit(1, 10000), "m": {"1": {"intHP": 18190000}}})
    assert len([a for a in t.alerts if "18M" in a["text"]]) == 1  # uma vez por luta
    boss = t.summary()["boss"]
    assert boss["name"] == "Champion Drakath" and 90 < boss["pct"] < 92, boss

    # Quem entra com a luta no meio não recebe os avisos das marcas que já passaram.
    t, clock = new_tracker()
    t.load_rules(GUIDE)
    t.handle("moveToArea", area((1, 10, "Champion Drakath", 20000000)))
    t.attack(["%xt%zm%gar%1%0%aa>m:1%"])
    t.handle("ct", {**hit(1, 1000), "m": {"1": {"intHP": 10000000}}})
    assert not t.active_alerts(), t.active_alerts()
    clock.t += 1
    t.handle("ct", {**hit(1, 1000), "m": {"1": {"intHP": 8250000}}})
    assert [a for a in t.active_alerts() if "8M" in a["text"]], t.active_alerts()

    # Nulgath: aviso por tempo desde o primeiro golpe na Overfiend Blade
    t, clock = new_tracker()
    t.load_rules(GUIDE)
    t.handle("moveToArea", area((1, 10, "Nulgath the ArchFiend", 9000000), (2, 11, "Overfiend Blade", 300000)))
    t.attack(["%xt%zm%gar%1%0%aa>m:2%"])
    t.handle("ct", hit(2, 5000))
    for _ in range(7):
        clock.t += 5
        t.handle("ct", hit(2, 5000))
    assert [a for a in t.alerts if "Blade" in a["text"] or "Overfiend" in a["text"]], [a["text"] for a in t.alerts]

    # Boss morto: avisa quem cuida das semanais
    killed = []
    t, clock = new_tracker()
    t.load_rules(GUIDE)
    t.on_boss_kill = killed.append
    t.handle("moveToArea", area((1, 10, "Champion Drakath", 20000000)))
    t.attack(["%xt%zm%gar%1%0%aa>m:1%"])
    t.handle("ct", {**hit(1, 5000), "m": {"1": {"intHP": 0, "intState": 0}}})
    assert killed == ["Champion Drakath"], killed
    print("ok  avisos dos Ultras (marca de HP, entrar no meio, tempo, boss morto)")


def test_ultra_weeklies(tmp: Path):
    d = Dailies(tmp / "dailies.json")
    added = d.add_ultra_weeklies(ultras.load_guide(tmp))
    weekly = [b["name"] for b in GUIDE["bosses"] if b.get("status") == "weekly"]
    assert added and sorted(added) == sorted(weekly), (added, weekly)
    assert d.add_ultra_weeklies(ultras.load_guide(tmp)) == []  # não duplica
    items = d.read()["items"]
    assert all(i["freq"] == "weekly" and i["note"].startswith("/join ") for i in items)
    drakath = next(i for i in items if i["boss"] == "Champion Drakath")
    assert d.mark_boss("Champion Drakath") == "Champion Drakath"
    assert next(i for i in d.read()["items"] if i["id"] == drakath["id"])["doneAt"]
    assert d.mark_boss("Slime") is None
    print("ok  semanais dos Ultras na lista de Dailies")


def write_capture(folder: Path, name: str, when: str, level: int, gold: int, inv: list, bank: list, factions: list, mtime: float):
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"captura_{when.replace('-', '').replace(':', '').replace('T', '_')}.json"
    f.write_text(json.dumps({"character": name, "captured_at": when, "player": {"level": level, "gold": gold, "coins": 10},
                             "factions": factions, "sections": {"inventory": inv, "bank": bank, "house": []}}), encoding="utf-8")
    os.utime(f, (mtime, mtime))
    return f


def item(name, qty=1, typ="Resource", stk=500, **kw):
    return {"ItemID": abs(hash(name)) % 100000, "sName": name, "iQty": qty, "iStk": stk, "sType": typ, "sES": "None", **kw}


def make_characters(out: Path):
    base = time.time() - 86400 * 5
    write_capture(out / "alpha", "Alpha", "2026-12-01T10:00:00", 99, 1000,
                  [item("Dark Crystal Shard", 100)], [item("Gold Voucher 100k", 2)],
                  [{"id": "1", "name": "Blacksmithing", "rep": 0}], base)
    write_capture(out / "alpha", "Alpha", "2026-12-03T10:00:00", 100, 5000,
                  [item("Dark Crystal Shard", 150), item("Void Highlord", 302500, typ="Class", stk=1),
                   item("Shadow Blade", typ="Sword", stk=1, bEquip=True, EnhPatternID=10, EnhLvl=100, ProcID=3,
                        sMeta="dmgAll:1.1")],
                  [item("Gold Voucher 100k", 3)], [{"id": "1", "name": "Blacksmithing", "rep": 302500}], base + 86400 * 2)
    write_capture(out / "beta", "Beta", "2026-12-02T10:00:00", 60, 70,
                  [item("Dark Crystal Shard", 40)], [], [], base + 86400)


def test_characters(tmp: Path):
    out = tmp / "capturas"
    make_characters(out)
    ch = Characters(out)
    ov = {c["character"]: c for c in ch.overview()}
    assert set(ov) == {"Alpha", "Beta"} and ov["Alpha"]["level"] == 100 and ov["Alpha"]["gold"] == 5000, ov
    assert ov["Alpha"]["classesR10"] == 1 and ov["Alpha"]["factionsR10"] == 1, ov["Alpha"]
    r = ch.search("crystal")
    shard = r["items"][0]
    assert shard["name"] == "Dark Crystal Shard" and shard["total"] == 190, shard  # 150 (Alpha) + 40 (Beta)
    assert {w["character"] for w in shard["where"]} == {"Alpha", "Beta"}
    c = ch.counts(["Dark Crystal Shard", "Gold Voucher 100k"])
    assert c["Gold Voucher 100k"]["Alpha"]["bank"] == 3 and c["Dark Crystal Shard"]["Beta"]["inventory"] == 40, c
    tl = ch.timeline("Alpha")
    assert [p["date"][:10] for p in tl["points"]] == ["2026-12-01", "2026-12-03"], tl
    assert tl["delta"]["gold"] == 4000 and tl["delta"]["level"] == 1, tl["delta"]
    print("ok  personagens: resumo, busca, materiais e evolução")


ENH_HTML = """<div id="page-title">Forge Weapon Enhancements</div><div id="page-content">
<div class="collapsible-block"><div class="collapsible-block-folded"><a class="collapsible-block-link" href="#">+ Acheron</a></div>
<div class="collapsible-block-unfolded"><div class="collapsible-block-content">
<p>Must have completed the '<a href="/cysero-s-forge-s-quests#Weapons">Acheron</a>' quest to purchase these enhancements.</p>
<p>Depths, Acheron Special skill on third skill:</p><ul><li>100% chance to activate on third skill (no cooldown).</li>
<li>Deals 80% Magic Damage to up to 2 targets.</li></ul>
<table>
<tr>
<td>Level</td>
<td>STR</td>
<td>INT</td>
<td>DEX</td>
<td>WIS</td>
<td>END</td>
<td>LUK</td>
<td>Cost</td>
</tr>
<tr>
<td>100</td>
<td>-</td>
<td>1</td>
<td>2</td>
<td>3</td>
<td>4</td>
<td>5</td>
<td>150,000 Gold</td>
</tr>
</table>
</div></div></div>
<div class="collapsible-block"><div class="collapsible-block-folded"><a class="collapsible-block-link" href="#">+ Valiance</a></div>
<div class="collapsible-block-unfolded"><div class="collapsible-block-content">
<p>Must have completed the '<a href="/cysero-s-forge-s-quests#Weapons">Hero's Valiance</a>' quest.</p>
<p>Special skill on auto attack:</p></div></div></div>
</div><div id="wad-aqwwiki-below-content"></div>"""

QUESTS_HTML = """<div id="page-title">Cysero's Forge's Quests</div><div id="page-content"><div class="yui-navset">
<ul class="yui-nav"><li><em>Acheron</em></li><li><em>Hero's Valiance</em></li></ul><div class="yui-content">
<div><p><strong>Requirements:</strong></p><ul><li>Must have completed the 'Avatar of Fire' quest.</li><li>Must be Level 80.</li>
<li>Must have Rank 8 Blacksmithing.</li><li>Must have Void Lodestone in your inventory.</li></ul>
<p><strong>Items Required:</strong></p><ul><li>Dark Crystal Shard x100</li><li>The Mortal Coil</li></ul>
<p><strong>Note:</strong> This quest can only be completed once.</p></div>
<div><p><strong>Requirements:</strong></p><ul><li>Must have completed the previous quest.</li><li>Must be Level 100.</li>
<li>Must have Rank 10 Blacksmithing.</li><li>Must have Void Highlord Rank 10 in your inventory.</li></ul>
<p><strong>Items Required:</strong></p><ul><li>Gold Voucher 100k x5</li></ul></div>
</div></div></div><div id="wad-aqwwiki-below-content"></div>"""


class FakeWiki:
    def parsed(self, kind, slug, ver, fn):
        if slug == "cysero-s-forge-s-quests":
            return fn(QUESTS_HTML)
        return fn(ENH_HTML) if slug == "forge-weapon-enhancements" else []


def test_forge(tmp: Path):
    enh = parse_enhancements(ENH_HTML)
    assert [e["name"] for e in enh] == ["Acheron", "Valiance"], enh
    assert enh[0]["quest"] == "Acheron" and enh[1]["quest"] == "Hero's Valiance"
    assert enh[0]["costs"] == [{"level": 100, "gold": 150000}], enh[0]["costs"]
    assert any("80% Magic Damage" in line for line in enh[0]["effect"]), enh[0]["effect"]
    q = parse_quests(QUESTS_HTML)
    a = q["acheron"]
    assert a["level"] == 80 and a["blacksmithing"] == 8 and a["after"] == ["Avatar of Fire"] and a["hold"] == ["Void Lodestone"], a
    assert a["items"] == [{"name": "Dark Crystal Shard", "qty": 100}, {"name": "The Mortal Coil", "qty": 1}], a["items"]
    v = q["herosvaliance"]
    assert v["after"] == ["Acheron"] and v["classes"] == [{"name": "Void Highlord", "rank": 10}], v

    f = Forge(FakeWiki(), tmp)
    f.data = f._load()
    owned = {"dark crystal shard": 150, "void lodestone": 1, "the mortal coil": 1, "gold voucher 100k": 3}
    st = f.status("Alpha", owned, 100, 10, class_ranks={"void highlord": 10})
    rows = {e["name"]: e for s in st["slots"] for e in s["enhancements"]}
    assert st["total"] == 2 and st["unlocked"] == 0
    # Acheron: falta só a quest anterior (fora da Forge, então "desconhecida") -> não pronto
    assert not rows["Acheron"]["ready"] and [c["label"] for c in rows["Acheron"]["checks"] if not c["ok"]] == ["Quest 'Avatar of Fire'"]
    assert f.quest_done("Alpha", "Acheron") and not f.quest_done("Alpha", "Some Other Quest")
    st = f.status("Alpha", owned, 100, 10, class_ranks={"void highlord": 10})
    rows = {e["name"]: e for s in st["slots"] for e in s["enhancements"]}
    assert rows["Acheron"]["unlocked"] and st["unlocked"] == 1
    assert not rows["Valiance"]["ready"] and [i["name"] for i in rows["Valiance"]["items"] if not i["ok"]] == ["Gold Voucher 100k"]
    owned["gold voucher 100k"] = 5
    st = f.status("Alpha", owned, 100, 10, class_ranks={"void highlord": 10})
    assert st["ready"] == 1, st
    f.set_unlocked("Alpha", "Acheron", False)
    assert f.status("Alpha", owned, 100, 10)["unlocked"] == 0
    print("ok  Forge: páginas da wiki, requisitos, liberados e prontos")


def test_diagnostics(tmp: Path):
    d = diagnostics.run({"running": True, "character": None}, {"in": 0, "out": 0}, time.time(), tmp, 0,
                        admin_only=True, is_admin=False, ports={5588}, version="9.9")
    ids = {c["id"]: c for c in d["checks"]}
    assert {"npcap", "admin", "ifaces", "game", "capture", "data", "wiki"} <= set(ids), ids.keys()
    assert ids["admin"]["status"] == "fail" and ids["admin"]["fix"], ids["admin"]
    assert ids["wiki"]["status"] == "warn" and ids["data"]["status"] == "ok"
    assert d["overall"] == "fail" and d["version"] == "9.9"
    assert all(c["status"] in ("ok", "warn", "fail", "info") for c in d["checks"])
    d = diagnostics.run({"running": True, "character": "Hero"}, {"in": 50, "out": 10, "last": time.time()}, time.time(), tmp,
                        100, admin_only=False, is_admin=False)
    cap = next(c for c in d["checks"] if c["id"] == "capture")
    assert cap["status"] == "ok" and "50 mensagens" in cap["detail"], cap
    print("ok  diagnóstico da captura")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_api(tmp: Path):
    import uvicorn
    from aqw_sniffer.app import create_app
    out = tmp / "api" / "capturas"
    make_characters(out)
    app = create_app(out)
    port = free_port()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)

    def call(path, method="GET", body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, None

    try:
        code, c = call("/api/combat")
        assert code == 200 and {"current", "fights", "byClass", "party", "alerts"} <= set(c), c
        assert call("/api/combat/test-alert", "POST", {})[0] == 200
        assert call("/api/combat")[1]["alerts"][0]["key"] == "test"
        assert call("/api/overlay/data")[1]["combat"]["alerts"], "overlay sem o aviso de teste"
        assert call("/api/combat/reset", "POST")[0] == 200
        assert call("/api/combat/history")[1] == {"byClass": [], "sessions": 0}

        chars = call("/api/characters")[1]["characters"]
        assert [c["character"] for c in chars] == ["Alpha", "Beta"], chars
        assert call("/api/characters/search?q=voucher")[1]["items"][0]["total"] == 3
        assert len(call("/api/timeline?character=Alpha")[1]["points"]) == 2
        assert call("/api/characters/goal")[1] == {"active": False}
        call("/api/goal", "POST", {"name": "Teste", "materials": [{"name": "Dark Crystal Shard", "need": 200}]})
        g = call("/api/characters/goal")[1]
        assert g["active"] and g["materials"][0]["total"] == 190, g

        code, d = call("/api/dailies/ultras", "POST")
        assert code == 200 and d["added"] and all(i["freq"] == "weekly" for i in d["items"]), d

        code, d = call("/api/diagnostics")
        assert code == 200 and d["checks"] and d["overall"] in ("ok", "warn", "fail"), d

        code, b = call("/api/build-card?path=alpha/" + next((out / "alpha").glob("captura_20261203*")).name)
        assert code == 200 and b["character"] == "Alpha" and b["level"] == 100, b
        weapon = next(s for s in b["slots"] if s["slot"] == "Weapon")
        assert weapon["name"] == "Shadow Blade" and weapon["enh"] == "Forge" and weapon["special"], weapon

        assert call("/api/open-url", "POST", {"url": "https://example.com/x"})[0] == 400
        assert call("/api/forge", "PUT", {"character": "", "quest": ""})[0] == 400
        cfg = call("/api/overlay/config")[1]
        assert cfg.get("show_combat") is True and cfg.get("alert_sound") is True, cfg
    finally:
        # O app importa o pacote da wiki na primeira abertura: espera terminar para não sair no meio.
        for _ in range(600):
            st = call("/api/wiki/index")[1] or {}
            if not (st.get("pack") or {}).get("running"):
                break
            time.sleep(0.2)
        srv.should_exit = True
    print("ok  rotas novas do servidor")


def run():
    test_combat_meter()
    test_counter_attack_and_party()
    test_ultra_rules()
    tmp = Path(tempfile.mkdtemp(prefix="aqwinfos_test_"))
    try:
        test_ultra_weeklies(tmp)
        test_characters(tmp)
        test_forge(tmp)
        test_diagnostics(tmp)
        test_api(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # o banco da wiki do servidor fica aberto no Windows
    print("todos os testes extras passaram")


if __name__ == "__main__":
    run()
