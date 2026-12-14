"""O que dá para descartar do inventário sem perder nada de vez.

Cada item é conferido na página dele na AQW Wiki, que marca com etiquetas (imagens em
"image-tags/") tanto o item inteiro (topo da página: Rare, Seasonal, Pseudo-Rare, Special
Offer, AC, Legend...) quanto cada lugar onde ele é obtido (um "raresmall" do lado de uma loja
quer dizer que aquela loja não existe mais, "seasonalsmall" que só abre no evento etc.).

Regra: o item só vai para "Pode descartar" se a wiki confirmar pelo menos um jeito de pegar
de novo que não seja raro, sazonal, temporário, AC ou só para membros (este último só se você
não for membro). Qualquer dúvida (página não achada, várias versões que não batem, sem
internet) vira "Conferir": nunca "pode descartar".
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from .analysis import uses_slot
from .wiki import Node, WikiClient, _wiki_target, page_content, page_fields, slugify

PARSE_VER = 1

# Etiquetas que valem para o item todo (topo da página).
ITEM_RARE = {"rare", "beta", "founder", "ptr"}          # não volta (ou só se a Artix relançar)
ITEM_LEAVING = {"pseudo", "special"}                     # ainda dá para pegar, mas vai sair
# Etiquetas de evento: só dizem quando o item saiu, não que ele é raro.
EVENTS = {
    "frostval": ("Frostval", "dezembro"),
    "frostvalinjuly": ("Frostval in July", "julho"),
    "mogloween": ("Mogloween", "outubro"),
    "heroesheartday": ("Heroes' Heart Day", "fevereiro"),
    "harvestday": ("Harvest Day", "novembro"),
    "blackfriday": ("Black Friday", "novembro"),
    "cybermonday": ("Cyber Monday", "novembro/dezembro"),
    "newyears": ("Ano Novo", "dezembro/janeiro"),
    "akibanewyear": ("Ano Novo Lunar", "janeiro/fevereiro"),
    "aprilfools": ("1º de abril", "abril"),
    "goodluckday": ("Good Luck Day", "março"),
    "maythe4th": ("May the 4th", "maio"),
    "tlapd": ("Talk Like a Pirate Day", "setembro"),
    "grenwog": ("Grenwog", "março/abril"),
    "fridaythe13th": ("Sexta-feira 13", "sextas-feiras 13"),
    "carnaval": ("Carnaval", "fevereiro/março"),
    "fathersday": ("Dia dos Pais", "junho"),
    "earthday": ("Dia da Terra", "abril"),
    "superbowl": ("Super Bowl", "fevereiro"),
    "aqwbirthday": ("Aniversário do AQW", None),
    "staffbirthday": ("Aniversário da equipe", None),
    "wedding": ("Casamento", None),
}
_TAG_RE = re.compile(r"image-tags/([a-z0-9_\-]+?)(large|small)?\.png", re.I)
_NO_LONGER = re.compile(
    r"no longer (?:available|obtainable|purchasable|be (?:obtained|purchased|bought))|"
    r"can(?:not|'t) be (?:obtained|purchased|bought) anymore|(?:is|became|are) now (?:a )?rare",
    re.I)
_USED_IN = re.compile(r"used (?:to merge|in the|for)", re.I)
_SELLBACK_RE = re.compile(r"([\d,.]+)\s*(gold|ac)", re.I)
_NOT_ITEM = re.compile(r"\((?:NPC|Shop|Location|Monster|Quest|Map|Merge Shop|Event|Book of Lore|Faction|"
                       r"Badge|Story|Achievement|House)[^)]*\)", re.I)
_WEAPONS = {"sword", "axe", "gauntlet", "dagger", "handgun", "rifle", "gun", "whip", "bow", "mace",
            "polearm", "staff", "wand"}
TYPE_WORDS = {"Misc": ("misc", "ground"), "Quest Item": ("quest item", "item"),
              "Resource": ("resource", "item"), "Item": ("item",)}


def _tags_in(node: Node | str) -> set[str]:
    """Etiquetas (rare, seasonal, ac, legend...) dentro de um pedaço da página."""
    if isinstance(node, str):
        return set()
    imgs = ([node] if node.tag == "img" else []) + node.find_all(lambda n: n.tag == "img")
    out = set()
    for img in imgs:
        m = _TAG_RE.search(img.attrs.get("src", ""))
        if m:
            out.add(m.group(1).lower())
    return out


def _own(li: Node) -> tuple[str, set[str]]:
    """Texto e etiquetas de um <li> sem as sublistas (cada sublista é outro caminho)."""
    text, tags = [], set()
    for c in li.children:
        if isinstance(c, str):
            text.append(c)
        elif c.tag not in ("ul", "ol"):
            text.append(c.text())
            tags |= _tags_in(c)
    return re.sub(r"\s+", " ", "".join(text)).strip(), tags


def _routes(field: dict) -> list[dict]:
    """Cada linha de Locations/Price vira um caminho {text, tags}."""
    out = []
    inline_tags = set()
    for n in field.get("inline", []):
        inline_tags |= _tags_in(n)
    if field.get("text"):
        out.append({"text": field["text"], "tags": sorted(inline_tags)})
    for ul in field.get("lists", []):
        for li in (c for c in ul.children if isinstance(c, Node) and c.tag == "li"):
            text, tags = _own(li)
            subs = [x for s in li.children if isinstance(s, Node) and s.tag in ("ul", "ol")
                    for x in s.children if isinstance(x, Node) and x.tag == "li"]
            if subs and not tags and re.search(r"dropped by|reward from|merge|following", text, re.I):
                # "Dropped by:" + lista de monstros: cada um é um caminho
                for x in subs:
                    t2, g2 = _own(x)
                    out.append({"text": f"{text} {t2}", "tags": sorted(g2)})
            elif text:
                out.append({"text": text, "tags": sorted(tags)})
    return out


def parse_availability(raw: str) -> dict:
    """Etiquetas do item, caminhos para pegar (com as etiquetas de cada um) e notas."""
    title, content = page_content(raw)
    if content is None:
        return {"kind": "missing"}
    text = re.sub(r"\s+", " ", content.text())
    fields = page_fields(raw)
    if "usually refers to" in text[:400].lower() and "Sellback" not in text:
        links = []
        for a in content.find_all(lambda n: n.tag == "a"):
            t = _wiki_target(a.attrs.get("href", ""))
            label = re.sub(r"\s+", " ", a.text()).strip()
            if t and not t[1] and label and not _NOT_ITEM.search(label):
                links.append({"slug": t[0], "title": label})
        return {"kind": "disambiguation", "title": title, "options": links[:40]}
    if "Sellback" not in fields and "Rarity" not in fields and "Locations" not in fields \
            and "Location" not in fields:
        return {"kind": "other", "title": title}

    # Etiquetas "large" fora de listas = do item; as "small" dentro das listas = do caminho.
    item_tags, event_tags = set(), set()
    for img in content.find_all(lambda n: n.tag == "img"):
        m = _TAG_RE.search(img.attrs.get("src", ""))
        if not m:
            continue
        name, size = m.group(1).lower(), (m.group(2) or "").lower()
        if name in EVENTS:
            event_tags.add(name)
        elif size == "large":
            item_tags.add(name)
    locs = _routes(fields.get("Locations", {})) + _routes(fields.get("Location", {}))
    price = _routes(fields.get("Price", {}))
    notes = " ".join(fields.get(k, {}).get("text", "") for k in ("Note", "Notes"))
    for k in ("Note", "Notes"):
        for ul in fields.get(k, {}).get("lists", []):
            notes += " " + re.sub(r"\s+", " ", ul.text())
    sb = _SELLBACK_RE.search(fields.get("Sellback", {}).get("text", ""))
    return {
        "kind": "item", "title": title,
        "itemTags": sorted(item_tags), "events": sorted(event_tags),
        "locations": locs, "price": price,
        "rarity": fields.get("Rarity", {}).get("text", ""),
        "sellback": int(re.sub(r"[,.]", "", sb.group(1))) if sb and sb.group(2).lower() == "gold" else None,
        "noLonger": bool(_NO_LONGER.search(notes)),
        "usedIn": bool(_USED_IN.search(notes)),
        "notes": notes.strip()[:300],
    }


# --------------------------------------------------------------------------- veredito
# Raridades do próprio jogo que indicam item de evento/limitado (Seasonal, Event, Limited, Promo...).
GAME_LIMITED = {50, 55, 60, 65, 70, 75, 80, 93}


def _route_kind(tags: list[str], member: bool) -> str:
    t = set(tags)
    if t & {"rare", "beta", "founder", "ptr"}:
        return "rare"
    if "seasonal" in t:
        return "seasonal"
    if t & {"pseudo", "special"}:
        return "leaving"
    if "ac" in t:
        return "ac"
    if ("legend" in t or "member" in t) and not member:
        return "member"
    return "free"


def verdict(item: dict, info: dict, member: bool) -> dict:
    """status: safe | seasonal | caution | keep | check, com o motivo em português."""
    tags = set(info.get("itemTags", []))
    events = [EVENTS[e] for e in info.get("events", [])]
    ev_txt = ", ".join(f"{n} ({m})" if m else n for n, m in events)
    if tags & ITEM_RARE or info.get("noLonger"):
        why = "A wiki marca como Rare (não está mais disponível)" if "rare" in tags else \
            "A wiki diz que não dá mais para conseguir"
        return {"status": "keep", "reason": why}
    if "seasonal" in tags:
        return {"status": "seasonal", "reason": "Sazonal: só volta no evento" + (f" — {ev_txt}" if ev_txt else ""),
                "when": [m for _, m in events if m]}
    if tags & ITEM_LEAVING:
        return {"status": "caution", "reason": "Pseudo-Rare/Special Offer: ainda está no jogo, mas vai sair"}
    if "ac" in tags and not item.get("ac"):
        return {"status": "check", "reason": "A wiki mostra uma versão AC deste nome; confira se é o mesmo item"}

    locs = [(r, _route_kind(r["tags"], member)) for r in info.get("locations", [])]
    prices = [(r, _route_kind(r["tags"], member)) for r in info.get("price", [])]
    free_locs = [r for r, k in locs if k == "free"]
    free_price = not prices or any(k == "free" for _, k in prices)
    kinds = {k for _, k in locs + prices}
    if not locs:
        return {"status": "check", "reason": "A página não diz onde pegar o item"}
    recover = " · ".join(dict.fromkeys(r["text"] for r in free_locs[:3]))
    if free_locs and free_price:
        if item.get("ac"):
            return {"status": "caution", "reason": "Item AC: para ter de novo você paga AC outra vez",
                    "recover": recover}
        if item.get("member") and not member:
            return {"status": "caution", "reason": "Item de membro: para pegar de novo precisa ser membro",
                    "recover": recover}
        if item.get("rarity") in GAME_LIMITED:
            return {"status": "check", "reason": f"O jogo marca o item como {item.get('rarityName')}, mas a wiki "
                    "mostra um jeito de pegar de novo: confira antes", "recover": recover}
        return {"status": "safe", "reason": "Dá para pegar de novo", "recover": recover,
                "usedIn": info.get("usedIn", False)}
    if kinds <= {"rare"} or (not free_locs and "rare" in kinds and not kinds & {"seasonal", "leaving", "ac", "member"}):
        return {"status": "keep", "reason": "Todos os lugares que davam o item foram removidos (Rare)"}
    if "seasonal" in kinds and not free_locs:
        return {"status": "seasonal", "reason": "Só volta no evento" + (f" — {ev_txt}" if ev_txt else ""),
                "when": [m for _, m in events if m]}
    if "member" in kinds:
        return {"status": "caution", "reason": "Só dá para pegar de novo sendo membro"}
    if "ac" in kinds:
        return {"status": "caution", "reason": "Só dá para pegar de novo pagando AC"}
    if "leaving" in kinds:
        return {"status": "caution", "reason": "Só está num lugar temporário (vai sair do jogo)"}
    return {"status": "check", "reason": "Não consegui confirmar um jeito de pegar de novo"}


ORDER = {"keep": 0, "check": 1, "caution": 2, "seasonal": 3, "safe": 4}  # do mais cauteloso ao mais livre


# --------------------------------------------------------------------------- achar a página
def _type_words(stype: str) -> tuple[str, ...]:
    if stype.lower() in _WEAPONS:
        return (stype.lower(), "weapon")
    return TYPE_WORDS.get(stype, (stype.lower(),))


def _norm(s: str) -> str:
    s = re.sub(r"\((?:[^)]*)\)\s*$", "", s.lower())
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _score(item: dict, info: dict) -> int:
    """Quanto a página bate com o item do jogo (preço de venda e raridade)."""
    s = 0
    cost = item.get("cost") or 0
    if info.get("sellback") is not None and not item.get("ac"):
        s += 2 if info["sellback"] == cost // 4 else -2
    rn = (item.get("rarityName") or "").lower()
    if rn and rn != "sem raridade" and info.get("rarity"):
        s += 1 if info["rarity"].lower().startswith(rn) else 0
    return s


class Checker:
    def __init__(self, wiki: WikiClient) -> None:
        self.wiki = wiki

    def _info(self, slug: str) -> dict | None:
        try:
            return self.wiki.parsed("avail", slug, PARSE_VER, parse_availability)
        except Exception:
            return {"kind": "error"}

    def candidates(self, item: dict) -> tuple[list[tuple[str, dict]], str | None]:
        """Páginas que podem ser este item. (lista, erro)"""
        # O jogo às vezes manda o apóstrofo como caractere inválido ("Student\ufffds").
        name = re.sub("[\ufffd\u2019\u2018`]", "'", item["name"]).strip()
        stype = item["type"]
        first = self._info(slugify(name))
        if first and first.get("kind") == "error":
            return [], "Sem acesso à wiki agora"
        if first and first.get("kind") == "item":
            return [(slugify(name), first)], None
        words = _type_words(stype)
        slugs: list[str] = []
        if first and first.get("kind") == "disambiguation":
            same = [o for o in first["options"] if _norm(o["title"]) == _norm(name)]
            typed = [o for o in same if any(f"({w}" in o["title"].lower() for w in words)]
            slugs = [o["slug"] for o in (typed or same)]
        if not slugs:
            slugs = [slugify(f"{name} ({w})") for w in words]
        out = []
        for s in dict.fromkeys(slugs):
            info = self._info(s)
            if info and info.get("kind") == "item":
                out.append((s, info))
            elif info and info.get("kind") == "disambiguation":
                # "Nome (Armor)" que ainda tem versões (1), (2)...
                for o in info["options"]:
                    if _norm(o["title"]) == _norm(name):
                        sub = self._info(o["slug"])
                        if sub and sub.get("kind") == "item":
                            out.append((o["slug"], sub))
        if not out:
            return [], "Não achei a página do item na wiki"
        return out, None

    def check(self, item: dict, member: bool) -> dict:
        base = {k: item.get(k) for k in ("id", "itemId", "name", "type", "section", "qty", "stack", "ac", "equipped",
                                          "member", "rarityName")}
        cands, err = self.candidates(item)
        if err:
            return {**base, "status": "check", "reason": err}
        if len(cands) > 1:
            # Versão AC x grátis e de membro x livre têm que bater com o item do jogo.
            def fits(info: dict) -> bool:
                t = set(info.get("itemTags", []))
                return ("ac" in t) == bool(item.get("ac")) and ("legend" in t) <= bool(item.get("member"))
            cands = [c for c in cands if fits(c[1])] or cands
        if len(cands) > 1:
            scored = sorted(cands, key=lambda c: -_score(item, c[1]))
            best = _score(item, scored[0][1])
            if best > _score(item, scored[1][1]):
                cands = scored[:1]  # o preço de venda/raridade aponta uma versão só
        results = [(slug, verdict(item, info, member)) for slug, info in cands]
        # Várias versões que podem ser o item: vale a mais cautelosa.
        slug, v = min(results, key=lambda r: ORDER[r[1]["status"]])
        if len(results) > 1 and len({r[1]["status"] for r in results}) > 1:
            v = {**v, "reason": v["reason"] + f" (há {len(results)} versões com esse nome na wiki; usei a mais segura)"}
        return {**base, **v, "slug": slug, "wikiTitle": cands[0][1].get("title")}


def check_inventory(wiki: WikiClient, items: list[dict], player: dict | None,
                    progress: Callable[[int, int], None] | None = None, scope: str = "discard") -> dict:
    """scope="discard": o inventário (menos classes e equipados), para a Limpeza.
    scope="bank": o que ocupa espaço no banco (item AC não ocupa, então fica de fora; classes também).
    scope="all": tudo da conta (inventário, banco e casa, com classes), para a tela Sazonais."""
    p = player or {}
    member = (p.get("upgDays") or -1) >= 0
    inv = [i for i in items if i["section"] == "inventory"]
    bank = [i for i in items if i["section"] == "bank"]
    if scope == "all":
        todo = [i for i in items if not i.get("temp")]
        skipped = {"classes": 0, "equipped": 0}
    elif scope == "bank":
        todo = [i for i in bank if i["type"] != "Class" and not i["ac"] and i["qty"] > 0]
        skipped = {"classes": sum(1 for i in bank if i["type"] == "Class" and not i["ac"]), "equipped": 0,
                   "ac": sum(1 for i in bank if i["ac"])}
    else:
        todo = [i for i in inv if i["type"] != "Class" and not i["equipped"] and not i.get("temp") and i["qty"] > 0]
        skipped = {"classes": sum(1 for i in inv if i["type"] == "Class"),
                   "equipped": sum(1 for i in inv if i["equipped"] and i["type"] != "Class")}
    checker = Checker(wiki)
    done = [0]
    report = progress or (lambda _d, _t: None)

    def one(it):
        try:
            return checker.check(it, member)
        finally:
            done[0] += 1
            report(done[0], len(todo))

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(one, todo))
    groups: dict[str, list[dict]] = {k: [] for k in ORDER}
    for r in results:
        r["material"] = r["type"] in ("Item", "Quest Item", "Resource") and (r.get("stack") or 1) > 1
        groups[r["status"]].append(r)
    for lst in groups.values():
        lst.sort(key=lambda r: (r["material"], r["type"], r["name"].lower()))
    return {"member": member, "scope": scope, "checked": len(todo), "skipped": skipped, "groups": groups,
            "slots": ({"used": sum(1 for i in bank if uses_slot(i)), "max": p.get("bankSlots")} if scope == "bank"
                      else {"used": sum(1 for i in inv if uses_slot(i)), "max": p.get("bagSlots")})}
