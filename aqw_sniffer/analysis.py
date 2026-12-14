"""Transforma os itens crus do servidor em dados prontos para a interface."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

# Nomes conferidos na AQW Wiki (campo "Rarity" das páginas dos itens da conta).
# Os marcados com * não têm página com raridade na Wiki e seguem a lista do jogo.
RARITY_NAMES = {
    0: "Sem raridade",
    10: "Unknown*", 11: "Common*", 12: "Weird", 13: "Awesome", 14: "1% Drop",
    15: "5% Drop*", 16: "Boss Drop", 17: "Hidden Secret", 18: "Junk", 19: "Impossible*",
    20: "Artifact", 21: "Limited Time Drop*", 22: "Dumb*", 23: "Crazy*", 24: "Expensive*",
    30: "Rare", 35: "Epic", 36: "Champion", 40: "Import*", 50: "Seasonal",
    55: "Seasonal Rare", 60: "Event", 65: "Event Rare", 70: "Limited Rare",
    75: "Collector's*", 80: "Promo", 88: "Benevolent", 90: "Ultra Rare",
    92: "Upgrade Pack", 93: "Limited Quantity", 100: "Legendary*",
}
# Raridades de itens que costumam não voltar mais à loja.
RARE_RARITIES = {30, 35, 36, 55, 65, 70, 75, 80, 88, 90, 92, 93}

BOOST_LABELS = {
    "dmgall": "Dano em tudo",
    "gold": "Gold",
    "rep": "Reputação",
    "exp": "XP",
    "cp": "Class Points",
}

RACE_KEYS = {
    "undead": "Undead", "human": "Human", "chaos": "Chaos", "dragonkin": "Dragonkin",
    "elemental": "Elemental", "orc": "Orc", "beast": "Beast",
}
_QUEST_WORD = re.compile(r"\bquests?\b", re.I)

EQUIP_TYPES = {
    "Sword", "Axe", "Gauntlet", "Dagger", "HandGun", "Rifle", "Gun", "Whip", "Bow",
    "Mace", "Polearm", "Staff", "Wand", "Armor", "Helm", "Cape", "Pet", "Necklace", "Misc",
}
HOUSE_TYPES = {"Floor Item", "Wall Item", "House"}
SECTION_LABELS = {"inventory": "Inventário", "bank": "Banco", "house": "Casa"}

_BOOST_RE = re.compile(r"^\s*([A-Za-z]+)\s*:\s*([0-9]*\.?[0-9]+)\s*$")
_VOUCHER_RE = re.compile(r"Gold Voucher\s+(\d+)\s*([km]?)", re.I)


def _class_ranks() -> list[int]:
    ranks = [0]
    for i in range(1, 10):
        pts = (i + 1) ** 3 * 100
        ranks.append(pts + (ranks[i - 1] if i > 1 else 100))
    return ranks


CLASS_RANKS = _class_ranks()


def class_rank(points: int) -> int:
    rank = 1
    for threshold in CLASS_RANKS[1:]:
        if points < threshold:
            return rank
        rank += 1
    return rank


def parse_boosts(meta: str | None) -> list[dict]:
    if not meta:
        return []
    out = []
    for part in meta.split(","):
        m = _BOOST_RE.match(part)
        if not m:
            continue
        key, mult = m.group(1), float(m.group(2))
        if mult <= 1:
            continue
        k = key.lower()
        if k in BOOST_LABELS:
            label = BOOST_LABELS[k]
        elif k in RACE_KEYS:
            label = f"Dano vs {RACE_KEYS[k]}"
        else:
            continue  # anim/chance e outros efeitos visuais não são boost
        out.append({"key": k, "label": label, "pct": round((mult - 1) * 100)})
    return sorted(out, key=lambda b: -b["pct"])


def wiki_url(name: str) -> str:
    return "http://aqwwiki.wikidot.com/" + quote(re.sub(r"['\s:;]", "-", name))


def rarity_name(r: int | None) -> str:
    return RARITY_NAMES.get(r if r is not None else 0, f"Raridade {r}").rstrip("*")


def normalize(item: dict, section: str) -> dict:
    boosts = parse_boosts(item.get("sMeta"))
    qty = int(item.get("iQty") or 0)
    stack = int(item.get("iStk") or 1)
    stype = item.get("sType") or "?"
    desc = (item.get("sDesc") or "").strip()
    has_quest = (
        int(item.get("iQSIndex") if item.get("iQSIndex") is not None else -1) >= 0
        or bool(_QUEST_WORD.search(desc))
        or "quest" in (item.get("sLink") or "").lower()
    )
    out = {
        "id": item.get("CharItemID") or item.get("ItemID"),
        "itemId": item.get("ItemID"),
        "name": item.get("sName") or "?",
        "desc": desc,
        "type": stype,
        "section": section,
        "level": item.get("iLvl"),
        "rarity": item.get("iRty"),
        "rarityName": rarity_name(item.get("iRty")),
        "isRare": item.get("iRty") in RARE_RARITIES,
        "member": bool(item.get("bUpg")),
        "ac": bool(item.get("bCoins")),
        "equipped": bool(item.get("bEquip")),
        "qty": qty,
        "stack": stack,
        "enhLevel": item.get("EnhLvl"),
        "cost": int(item.get("iCost") or 0),
        "temp": bool(item.get("bTemp")),
        "boosts": boosts,
        "topBoost": boosts[0]["pct"] if boosts else 0,
        "hasQuest": has_quest and (stype in HOUSE_TYPES or bool(item.get("bHouse"))),
        "wiki": wiki_url(item.get("sName") or ""),
    }
    if stype == "Class":
        out["classRank"] = class_rank(qty)
    return out


WEAPON_TYPES = {"Sword", "Axe", "Gauntlet", "Dagger", "HandGun", "Rifle", "Gun", "Whip", "Bow",
                "Mace", "Polearm", "Staff", "Wand"}
SLOT_LABELS = {"Weapon": "Arma", "Class": "Classe", "Armor": "Armadura", "Helm": "Elmo",
               "Cape": "Capa", "Pet": "Pet", "Necklace": "Colar", "Misc": "Ground/Misc"}


def slot_of(item: dict) -> str | None:
    t = item["type"]
    if t in WEAPON_TYPES:
        return "Weapon"
    return t if t in SLOT_LABELS else None


def faction_list(factions: list[dict] | None) -> list[dict]:
    """Reputação usa a mesma tabela de ranks das classes (rank 10 = 302.500)."""
    out = []
    for f in factions or []:
        rep = int(f.get("rep") or 0)
        rank = class_rank(rep)
        lo = CLASS_RANKS[rank - 1] if rank > 1 else 0
        hi = CLASS_RANKS[rank] if rank < 10 else rep
        out.append({
            "name": f.get("name") or "?", "rep": rep, "rank": rank,
            "next": None if rank >= 10 else hi - rep,
            "pct": 100 if rank >= 10 else round((rep - lo) / max(1, hi - lo) * 100),
        })
    return sorted(out, key=lambda f: (-f["rank"], -f["rep"], f["name"]))


def best_gear(items: list[dict]) -> list[dict]:
    """Para cada tipo de boost, o melhor item de cada espaço do equipamento."""
    labels: dict[str, str] = {}
    for i in items:
        for b in i["boosts"]:
            labels.setdefault(b["key"], b["label"])
    order = ["dmgall", "gold", "exp", "cp", "rep"] + sorted(k for k in labels if k in RACE_KEYS)
    out = []
    for key in order:
        if key not in labels:
            continue
        best: dict[str, dict] = {}
        for i in items:
            pct = next((b["pct"] for b in i["boosts"] if b["key"] == key), 0)
            slot = slot_of(i)
            if pct and slot and (slot not in best or pct > best[slot]["pct"]):
                best[slot] = {"pct": pct, "item": {k: i[k] for k in ("id", "name", "type", "section", "equipped")}}
        picks = [{"slot": s, "slotLabel": SLOT_LABELS[s], **v} for s, v in best.items()]
        picks.sort(key=lambda p: -p["pct"])
        out.append({"key": key, "label": labels[key], "total": sum(p["pct"] for p in picks), "picks": picks})
    return out


# O cliente novo do jogo (out/2026) separa a mochila em bolsas: classes têm a sua, consumíveis,
# itens de quest e recursos vão para a bolsa "Misc", e itens de casa para a casa. Só o resto
# ("bag") gasta os espaços da mochila. Item AC também não gasta espaço (banco e mochila).
MISC_TYPES = {"Item", "Quest Item", "Resource", "Misc"}
HOUSE_TYPES = {"House", "Wall Item", "Floor Item"}


def pool(item: dict) -> str:
    t = item.get("type")
    if t == "Class":
        return "class"
    if t in MISC_TYPES:
        return "misc"
    if t in HOUSE_TYPES:
        return "house"
    return "bag"


def uses_slot(item: dict) -> bool:
    """Gasta um espaço da mochila (inventário) ou do banco."""
    return pool(item) == "bag" and not item.get("ac") if item.get("section") == "inventory" \
        else pool(item) != "class" and not item.get("ac")


def cleanup(items: list[dict], player: dict | None) -> dict:
    by_item: dict[Any, list[dict]] = {}
    for i in items:
        if i["type"] != "Class":
            by_item.setdefault(i["itemId"], []).append(i)
    duplicates = [
        {"name": lst[0]["name"], "type": lst[0]["type"], "id": lst[0]["id"],
         "where": [SECTION_LABELS.get(x["section"], x["section"]) for x in lst]}
        for lst in by_item.values() if len(lst) > 1
    ]
    bank_resources = [i for i in items if i["section"] == "bank"
                      and i["type"] in ("Item", "Quest Item") and i["stack"] > 1]
    p = player or {}

    def count(sec: str) -> int:
        return sum(1 for i in items if i["section"] == sec)

    inv = [i for i in items if i["section"] == "inventory"]
    bank = [i for i in items if i["section"] == "bank"]
    # Item AC não ocupa espaço no banco (conferido: 1.557 itens no banco, 140 não-AC, limite 140).
    bank_ac = sum(1 for i in bank if i["ac"])
    slots = [
        {"label": "Inventário", "used": sum(1 for i in inv if uses_slot(i)), "max": p.get("bagSlots"),
         "total": len(inv), "classes": sum(1 for i in inv if pool(i) == "class"),
         "misc": sum(1 for i in inv if pool(i) == "misc"),
         "free": sum(1 for i in inv if pool(i) == "bag" and i["ac"])},
        {"label": "Banco", "used": len(bank) - bank_ac, "max": p.get("bankSlots"), "free": bank_ac},
        {"label": "Casa", "used": count("house"), "max": p.get("houseSlots")},
    ]
    # Itens AC do inventário (menos o que está equipado) podem ir para o banco sem gastar espaço lá.
    # Classe não vai mais para o banco no cliente novo.
    ac_to_bank = [i for i in inv if i["ac"] and not i["equipped"] and i["type"] != "Class"]
    return {"duplicates": duplicates, "bankResources": bank_resources, "slots": slots,
            "acToBank": {"count": len(ac_to_bank), "classes": sum(1 for i in ac_to_bank if i["type"] == "Class")}}


def diff(old: dict[str, list[dict]], new: dict[str, list[dict]],
         old_meta: dict | None = None, new_meta: dict | None = None) -> dict:
    """O que mudou entre duas capturas (itens, quantidades, classes, gold, reputação)."""
    def index(sections: dict[str, list[dict]]) -> dict[Any, dict]:
        out: dict[Any, dict] = {}
        for sec, lst in sections.items():
            for it in lst:
                n = normalize(it, sec)
                cur = out.get(n["itemId"])
                if cur:
                    cur["qty"] += n["qty"]
                else:
                    out[n["itemId"]] = dict(n)
        return out

    def pick(i: dict) -> dict:
        return {k: i.get(k) for k in ("id", "name", "type", "section", "qty", "stack", "rarityName", "isRare")}

    a, b = index(old), index(new)
    added = [pick(i) for k, i in b.items() if k not in a]
    removed = [pick(i) for k, i in a.items() if k not in b]
    changed, ranks = [], []
    for k, i in b.items():
        before = a.get(k)
        if not before:
            continue
        if i["type"] == "Class":
            if i["qty"] > before["qty"]:
                ranks.append({"name": i["name"], "from": before["classRank"], "to": i["classRank"],
                              "cp": i["qty"] - before["qty"]})
        elif i["qty"] != before["qty"] and i["stack"] > 1:
            changed.append({**pick(i), "from": before["qty"], "to": i["qty"], "delta": i["qty"] - before["qty"]})
    changed.sort(key=lambda c: -abs(c["delta"]))
    om, nm = old_meta or {}, new_meta or {}
    reps = []
    ofac = {f["name"]: f for f in faction_list(om.get("factions"))}
    for f in faction_list(nm.get("factions")):
        o = ofac.get(f["name"])
        if o and f["rep"] > o["rep"]:
            reps.append({"name": f["name"], "from": o["rank"], "to": f["rank"], "rep": f["rep"] - o["rep"]})
    og, ng = (om.get("player") or {}).get("gold"), (nm.get("player") or {}).get("gold")
    return {
        "added": sorted(added, key=lambda i: i["name"]),
        "removed": sorted(removed, key=lambda i: i["name"]),
        "changed": changed,
        "classes": ranks,
        "factions": sorted(reps, key=lambda r: -r["rep"]),
        "gold": None if og is None or ng is None else ng - og,
    }


def owned(it: dict, section: str) -> bool:
    """Capturas antigas guardavam no inventário fichas de itens de loja/recompensa (sem CharItemID)."""
    return not (section == "inventory" and it.get("CharItemID") is None and it.get("iQty") is None)


def analyze(sections: dict[str, list[dict]], player: dict | None = None,
            factions: list[dict] | None = None) -> dict[str, Any]:
    items = [normalize(it, sec) for sec, lst in sections.items() for it in lst if owned(it, sec)]

    def _dmgall(i: dict) -> int:
        return next((b["pct"] for b in i["boosts"] if b["key"] == "dmgall"), 0)

    boosted = sorted(
        [i for i in items if i["boosts"]], key=lambda i: (-_dmgall(i), -i["topBoost"])
    )
    house_quests = [i for i in items if i["hasQuest"]]
    rares = sorted([i for i in items if i["isRare"]], key=lambda i: -(i["rarity"] or 0))
    classes = [i for i in items if i["type"] == "Class"]
    classes_todo = sorted([c for c in classes if c["classRank"] < 10], key=lambda c: -c["qty"])

    stackable = [
        i for i in items
        if i["stack"] > 1 and i["type"] not in HOUSE_TYPES and i["type"] != "Class"
    ]
    at_cap = [i for i in stackable if i["qty"] >= i["stack"]]
    near_cap = sorted(
        [i for i in stackable if i not in at_cap and i["qty"] / i["stack"] >= 0.85],
        key=lambda i: -i["qty"] / i["stack"],
    )

    gold = 0
    vouchers = []
    for i in items:
        m = _VOUCHER_RE.search(i["name"])
        if m:
            mult = {"k": 1_000, "m": 1_000_000}.get(m.group(2).lower(), 1)
            value = int(m.group(1)) * mult * i["qty"]
            gold += value
            vouchers.append({**i, "goldValue": value})

    by_section: dict[str, int] = {}
    by_type: dict[str, int] = {}
    for i in items:
        by_section[i["section"]] = by_section.get(i["section"], 0) + 1
        by_type[i["type"]] = by_type.get(i["type"], 0) + 1

    return {
        "items": items,
        "summary": {
            "total": len(items),
            "bySection": by_section,
            "byType": dict(sorted(by_type.items(), key=lambda kv: -kv[1])),
            "classes": len(classes),
            "classesMaxed": len(classes) - len(classes_todo),
            "ac": sum(1 for i in items if i["ac"]),
            "member": sum(1 for i in items if i["member"]),
            "voucherGold": gold,
        },
        "player": player or {},
        "factions": faction_list(factions),
        "gear": best_gear(items),
        "cleanup": cleanup(items, player),
        "highlights": {
            "boosted": boosted,
            "houseQuests": house_quests,
            "rares": rares,
            "classesTodo": classes_todo,
            "atCap": at_cap,
            "nearCap": near_cap,
            "vouchers": vouchers,
        },
    }
