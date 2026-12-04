"""Planejador de farm: o que falta para conseguir um item, cruzando a wiki com o personagem.

Lê a página do item na AQW Wiki (Locations, Price/"Merge the following"), a quest
que dá o item e toda a cadeia por trás dela (quests anteriores, itens que precisam
estar no inventário, rank de reputação, nível), descendo até os materiais básicos,
e marca o que o personagem já tem.
"""
from __future__ import annotations

import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from .wiki import (Node, Renderer, WikiClient, _norm, _wiki_target, node_fields, page_content, page_fields,
                   quest_tabs, slugify)

_NOT_ITEM = re.compile(r"\((?:NPC|Shop|Location|Monster|Quest|Map|Merge Shop|Event|Book of Lore)\)", re.I)
MAX_DEPTH = 18     # níveis da árvore (item -> quest -> quest anterior -> item -> merge ...)
MAX_NODES = 1500   # passos montados por plano
PARSE_VER = 1     # muda quando parse_item muda: o que está guardado no banco é refeito
MAX_CHAIN = 80    # quests anteriores seguidas na mesma página
MAX_PAGES = 350    # páginas diferentes lidas da wiki por plano
_QTY_RE = re.compile(r"^(.*?)\s*[x×]\s*([\d,.]+)\s*$", re.I)
_RANK_RE = re.compile(r"Rank\s+(\d+)\s+([A-Z][\w'’\- ]+?)(?=\s*(?:required|reputation|rep\b|\)|,|$))", re.I)


def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\((?:[^)]*)\)\s*$", "", s)  # "(Axe)", "(Item)" e afins no fim
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _li_children(ul: Node) -> list[Node]:
    return [c for c in ul.children if isinstance(c, Node) and c.tag == "li"]


def _own_text(li: Node) -> str:
    """Texto do <li> sem as sublistas."""
    return _clean("".join(c if isinstance(c, str) else ("" if c.tag in ("ul", "ol") else c.text())
                          for c in li.children))


def _render(node: Node) -> str:
    r = Renderer()
    return "".join(r._r(c) for c in node.children if not (isinstance(c, Node) and c.tag in ("ul", "ol")))


def _first_link(li: Node) -> str | None:
    for a in li.find_all(lambda n: n.tag == "a"):
        t = _wiki_target(a.attrs.get("href", ""))
        if t:
            return t[0]
    return None


def _quest_refs(node: Node, text: str) -> list[dict]:
    """Links de quest em textos como "Reward from the 'X' quest"."""
    if not re.search(r"reward from|\bquests?\b", text, re.I):
        return []  # "GardenQuest Merge" é loja, não quest
    out = []
    anchors = ([node] if node.tag == "a" else []) + node.find_all(lambda n: n.tag == "a")
    for a in anchors:
        t = _wiki_target(a.attrs.get("href", ""))
        if t and re.search(r"(?:^|-)quests?(?:-|$)", t[0]):
            out.append({"name": _clean(a.text()), "slug": t[0], "frag": t[1]})
    return out


def _materials_from(ul: Node) -> list[dict]:
    mats = []
    for m in _li_children(ul):
        mt = re.sub(r"\(\s*stacks? up to [\d,.]+\s*\)", "", _own_text(m).replace("﻿", ""), flags=re.I).strip()
        if re.match(r"^['‘\"].*['’\"]$", mt) or not mt:
            continue  # "'Nome da Quest'": requisito de quest, não material
        q = _QTY_RE.match(mt)
        name, qty = (q.group(1), int(re.sub(r"[,.]", "", q.group(2)))) if q else (mt, 1)
        hints = []
        for sub in (c for c in m.children if isinstance(c, Node) and c.tag in ("ul", "ol")):
            hints += [{"html": _render(li), "text": _own_text(li)} for li in _li_children(sub)]
        mats.append({"name": _clean(name), "need": qty, "slug": _first_link(m), "hints": hints})
    return mats


def parse_item(raw: str) -> dict:
    """Fontes (Locations), preço, materiais de merge e quests de recompensa de uma página de item."""
    fields = page_fields(raw)
    sources, materials, price, quests = [], [], [], []
    for key in ("Locations", "Location"):
        f = fields.get(key, {})
        for ul in f.get("lists", []):
            for li in _li_children(ul):
                text = _own_text(li)
                sources.append({"html": _render(li), "text": text})
                quests += _quest_refs(li, text)
        if f.get("text"):
            sources.append({"html": f.get("html", ""), "text": f["text"]})
    pf = fields.get("Price", {})
    if pf.get("text"):
        price.append({"html": pf.get("html", ""), "text": pf["text"]})
        for node in pf.get("inline", []):
            if isinstance(node, Node):
                quests += _quest_refs(node, pf["text"])
    drops: list[dict] = []
    for ul in pf.get("lists", []):
        for li in _li_children(ul):
            text = _own_text(li)
            subs = [c for c in li.children if isinstance(c, Node) and c.tag in ("ul", "ol")]
            sub_lis = [x for sub in subs for x in _li_children(sub)]
            if subs and re.search(r"dropped by", text, re.I):
                # "Dropped by:" / "Dropped by all monsters in the following areas:" + lista
                where = "Monstros dos mapas" if re.search(r"areas?|maps?|locations?", text, re.I) else "Monstro"
                drops += [{"html": _render(x), "text": _own_text(x), "kind": where} for x in sub_lis]
            elif subs and re.search(r"reward from", text, re.I):
                for x in sub_lis:
                    quests += _quest_refs(x, "reward from " + _own_text(x))
                price.append({"html": _render(li), "text": text + " " + ", ".join(_own_text(x) for x in sub_lis)})
            elif subs and re.search(r"merge|following", text, re.I):
                for sub in subs:
                    materials += _materials_from(sub)
            else:
                if re.search(r"dropped by", text, re.I):
                    drops.append({"html": _render(li), "text": text, "kind": "Monstro"})
                price.append({"html": _render(li), "text": text})
                quests += _quest_refs(li, text)
    all_text = " ".join(s["text"] for s in sources) + " " + " ".join(p["text"] for p in price)
    ranks = [{"rank": int(r), "faction": _clean(f)} for r, f in _RANK_RE.findall(all_text)]
    _, content = page_content(raw)
    head = _clean(content.text())[:400] if content is not None else ""
    disamb = "usually refers to" in head.lower() and not sources and not price
    seen: set[tuple[str, str]] = set()
    quests = [q for q in quests if not ((q["slug"], q["name"]) in seen or seen.add((q["slug"], q["name"])))]
    return {
        "sources": sources, "price": price, "materials": materials, "ranks": ranks, "quests": quests,
        "drops": drops,
        "rarity": fields.get("Rarity", {}).get("text", ""),
        "description": fields.get("Description", {}).get("text", ""),
        "disambiguation": disamb,
    }


def _alternatives(raw: str) -> list[dict]:
    _, content = page_content(raw)
    out = []
    for a in (content.find_all(lambda n: n.tag == "a") if content else []):
        t = _wiki_target(a.attrs.get("href", ""))
        if t and not t[1]:
            out.append({"slug": t[0], "title": _clean(a.text())})
    return out[:30]


_LEVEL_RE = re.compile(r"\blevel\s+(\d+)", re.I)
_PREV_RE = re.compile(r"completed\s+(either\s+of\s+)?the\s+previous\s+quests?", re.I)
_DONE_QUEST_RE = re.compile(r"completed\s+(?:the\s+)?['‘\"“](.+?)['’\"”]\s*quest", re.I)
_INV_RE = re.compile(r"must\s+have\s+(?:an?\s+|the\s+)?(.+?)\s+in\s+your\s+inventory", re.I)
_EITHER_RE = re.compile(r"Either\s+this\s+quest\s+or", re.I)


def _inline_requirements(field: dict) -> list[Node]:
    """Requisitos escritos na mesma linha do rótulo viram um <li> falso por frase (com os links dela)."""
    text = _clean(field.get("text") or "")
    if not text:
        return []
    anchors = [n for n in field.get("inline", []) if isinstance(n, Node)]
    anchors = [a for n in anchors for a in ([n] if n.tag == "a" else n.find_all(lambda x: x.tag == "a"))]
    out = []
    for sentence in re.split(r"(?<=[.!])\s+(?=[A-Z])", text):
        sentence = sentence.strip()
        if not sentence:
            continue
        li = Node("li", {"data-inline": sentence})
        li.children = [sentence] + [a for a in anchors if _clean(a.text()) and _clean(a.text()) in sentence]
        out.append(li)
    return out


class Planner:
    """Monta a árvore completa: item -> merge/quest -> quests anteriores -> itens -> ... até o fim.

    Cada página da wiki é lida uma vez por plano (e fica no cache em disco), então
    um item que aparece em vários lugares não custa nada a mais.
    """

    def __init__(self, wiki: WikiClient) -> None:
        self.wiki = wiki

    # ------------------------------------------------------------ entrada
    def plan(self, query: str, owned: dict[str, int], factions: dict[str, int] | None = None,
             slug: str | None = None, level: int | None = None,
             progress: Callable[[int], None] | None = None) -> dict:
        self.owned = owned
        self.factions = {norm_name(k): v for k, v in (factions or {}).items()}
        self.level = level
        self.progress = progress or (lambda _n: None)
        self.pages: dict[str, str | None] = {}
        self.items: dict[str, dict | None] = {}
        self.tabs: dict[str, list] = {}
        self.touched: set[str] = set()  # páginas lidas já interpretadas do banco (sem HTML)
        self.nodes = 0
        self.truncated = False
        self.pool = ThreadPoolExecutor(max_workers=3)
        try:
            return self._plan(query, slug)
        finally:
            self.pool.shutdown(wait=False)

    def _plan(self, query: str, slug: str | None) -> dict:
        slug = slug or slugify(query)
        raw = self._fetch(slug)
        if raw is None:
            return {"error": "notfound", "query": query}
        title, _ = page_content(raw)
        info = parse_item(raw)
        options: list[dict] = []
        if info["disambiguation"]:
            options = _alternatives(raw)
            items = [o for o in options if not _NOT_ITEM.search(o["title"])]
            if len(items) != 1:
                return {"error": "ambiguous", "query": query, "title": title, "options": options}
            slug, title = items[0]["slug"], items[0]["title"]
            raw = self._fetch(slug) or ""
        root = self._item(title or query, slug, 1, depth=0, path=frozenset())
        return {"root": root, "query": query, "level": self.level, "pages": self._page_count(),
                "truncated": self.truncated, "options": [o for o in options if o["slug"] != slug]}

    # ------------------------------------------------------------ wiki com memória
    def _fetch(self, slug: str | None) -> str | None:
        if not slug:
            return None
        if slug not in self.pages:
            try:
                self.pages[slug] = self.wiki.fetch(slug)
            except Exception:
                self.pages[slug] = None
            self.progress(len(self.pages))
        return self.pages[slug]

    def _prefetch(self, slugs: list[str | None]) -> None:
        """Baixa em paralelo as páginas do próximo nível (a montagem continua em sequência)."""
        todo = list(dict.fromkeys(s for s in slugs if s and s not in self.pages))
        if len(self.pages) + len(todo) > MAX_PAGES:
            todo = todo[: max(0, MAX_PAGES - len(self.pages))]
        for slug, raw in zip(todo, self.pool.map(self._safe_fetch, todo)):
            self.pages[slug] = raw
        if todo:
            self.progress(len(self.pages))

    def _safe_fetch(self, slug: str) -> str | None:
        try:
            return self.wiki.fetch(slug)
        except Exception:
            return None

    def _info(self, slug: str | None) -> dict | None:
        if not slug:
            return None
        if slug not in self.items:
            if slug not in self.pages and self._page_count() >= MAX_PAGES:
                self.truncated = True
                return None
            parsed = getattr(self.wiki, "parsed", None)
            if parsed is not None:  # guardado no banco junto da página: não precisa ler o HTML de novo
                try:
                    self.items[slug] = parsed("item", slug, PARSE_VER, parse_item)
                except Exception:
                    self.items[slug] = None
                self.touched.add(slug)
                self.progress(self._page_count())
            else:
                raw = self._fetch(slug)
                self.items[slug] = parse_item(raw) if raw else None
        return self.items[slug]

    def _page_count(self) -> int:
        return len(self.touched | self.pages.keys())

    def _budget(self) -> bool:
        self.nodes += 1
        if self.nodes > MAX_NODES:
            self.truncated = True
            return False
        return True

    # ------------------------------------------------------------ itens
    def _item(self, name: str, slug: str | None, need: int, depth: int, path: frozenset,
              hints: list[dict] | None = None, role: str = "material") -> dict:
        name = _clean(name.replace("﻿", ""))
        have = self.owned.get(norm_name(name), 0)
        node = {"kind": "item", "role": role, "name": name, "slug": slug, "need": need, "have": have,
                "ok": have >= need, "hints": hints or [], "sources": [], "price": [], "ranks": [],
                "via": None, "quest": None, "children": [], "cycle": False}
        if node["ok"] and depth > 0:
            return node  # já tem: não precisa abrir
        if hints and depth > 0 and not re.search(r"merge|reward from|quest", " ".join(h["text"] for h in hints), re.I):
            return node  # a quest já disse de onde vem (ex.: "Dropped by X"): basta
        if slug and slug in path:
            node["cycle"] = True
            return node
        if depth >= MAX_DEPTH or not self._budget():
            self.truncated = self.truncated or depth >= MAX_DEPTH
            return node
        info = self._info(slug)
        if not info:
            return node
        node.update(sources=info["sources"][:12], price=info["price"][:6], rarity=info["rarity"],
                    ranks=self._ranks(info["ranks"]), drops=info.get("drops", [])[:12])
        sub = path | {slug}
        buyable = any(re.search(r"\d[\d,.]*\s*(?:gold|ac)\b", p["text"], re.I) for p in info["price"])
        if info.get("drops") or (buyable and not info["materials"]):
            # Drop de monstro ou compra direta: é a ponta da árvore. Quests que também dão o item
            # ficam como alternativa (sem abrir, para a árvore não explodir).
            node["via"] = "drop" if info.get("drops") else "shop"
            node["altQuests"] = [{"name": q["name"], "slug": q["slug"]} for q in info["quests"][:4]]
        elif info["materials"]:
            node["via"] = "merge"
            node["altQuests"] = [{"name": q["name"], "slug": q["slug"]} for q in info["quests"][:4]]
            mats = info["materials"]
            self._prefetch([m["slug"] or slugify(m["name"]) for m in mats])
            node["children"] = [self._item(m["name"], m["slug"] or slugify(m["name"]), m["need"], depth + 1, sub,
                                           hints=m.get("hints")) for m in mats]
        elif info["quests"]:
            node["via"] = "quest"
            ref = info["quests"][0]
            node["quest"] = self._quest(ref["slug"], ref["name"], depth + 1, sub)
            node["altQuests"] = [{"name": q["name"], "slug": q["slug"]} for q in info["quests"][1:4]]
        else:
            node["via"] = "source"
        return node

    def _ranks(self, ranks: list[dict]) -> list[dict]:
        return [{**r, "have": self._rank(self.factions, r["faction"])} for r in ranks]

    # ------------------------------------------------------------ quests
    def _quest(self, slug: str, name: str, depth: int, path: frozenset, seen: frozenset = frozenset(),
               chain: int = 0) -> dict:
        node = {"kind": "quest", "name": name, "slug": slug, "level": None, "levelOk": None, "ranks": [],
                "notes": [], "requirements": [], "children": [], "cycle": False, "missing": False}
        key = (slug, _norm(name))
        if key in seen:
            node["cycle"] = True
            return node
        if depth >= MAX_DEPTH or chain >= MAX_CHAIN or not self._budget():
            self.truncated = True
            return node
        raw = self._fetch(slug) or ""
        if slug not in self.tabs:  # a mesma página tem várias quests da corrente: lê o HTML uma vez só
            self.tabs[slug] = quest_tabs(raw)
        tabs = self.tabs[slug]
        idx = next((i for i, (t, _) in enumerate(tabs) if _norm(t) == _norm(name)), None)
        if idx is None:
            node["missing"] = True  # a quest não tem aba com esse nome: só o link
            return node
        body = tabs[idx][1]
        fields = node_fields(body)
        seen = seen | {key}
        prereqs: list[dict] = []
        inventory: list[dict] = []
        for k in ("Requirements", "Requirement"):
            # Em lista (<li> por requisito) ou na mesma linha ("Requirements: Must have completed ...").
            reqs = [li for ul in fields.get(k, {}).get("lists", []) for li in _li_children(ul)]
            reqs += _inline_requirements(fields.get(k, {}))
            for li in reqs:
                self._requirement(li, node, tabs, idx, slug, depth, path, seen, prereqs, inventory, chain)
        turnin: list[dict] = []
        for ul in fields.get("Items Required", {}).get("lists", []):
            turnin += _materials_from(ul)
        turnin = [m for m in turnin if not re.fullmatch(r"n/?a", m["name"], re.I)]
        self._prefetch([m["slug"] for m in inventory + turnin if not m.get("hints")])
        node["children"] = prereqs + [
            self._item(m["name"], m["slug"] or slugify(m["name"]), m["need"], depth + 1, path,
                       hints=m.get("hints"), role="inventory") for m in inventory
        ] + [
            self._item(m["name"], m["slug"] or slugify(m["name"]), m["need"], depth + 1, path,
                       hints=m.get("hints"), role="turnin") for m in turnin
        ]
        return node

    def _requirement(self, li: Node, node: dict, tabs: list, idx: int, slug: str, depth: int,
                     path: frozenset, seen: frozenset, prereqs: list, inventory: list, chain: int = 0) -> None:
        inline = li.attrs.get("data-inline")
        text = (inline or _own_text(li)).rstrip(". ")
        subs = [] if inline else [c for c in li.children if isinstance(c, Node) and c.tag in ("ul", "ol")]
        if (m := _LEVEL_RE.search(text)) and "rank" not in text.lower():
            node["level"] = int(m.group(1))
            node["levelOk"] = None if self.level is None else self.level >= node["level"]
            return
        ranks = [{"rank": int(r), "faction": _clean(f)} for r, f in _RANK_RE.findall(text)]
        if ranks:
            node["ranks"] += self._ranks(ranks)
            return
        if subs and re.search(r"inventory|following", text, re.I):
            for sub in subs:
                inventory += _materials_from(sub)
            return
        if (m := _PREV_RE.search(text)):
            prev = self._previous(tabs, idx, either=bool(m.group(1)))
            # Quest anterior da mesma corrente: não conta como nível novo da árvore (Legion tem dezenas).
            quests = [self._quest(slug, t, depth, path, seen, chain + 1) for t in prev]
            if len(quests) > 1:
                prereqs.append({"kind": "choice", "name": "Complete uma destas quests", "children": quests})
            else:
                prereqs += quests
            return
        if (m := _DONE_QUEST_RE.search(text)):
            qname = _clean(m.group(1))
            link = next((t for t in (_wiki_target(a.attrs.get("href", ""))
                                     for a in li.find_all(lambda n: n.tag == "a")) if t), None)
            same_page = any(_norm(t) == _norm(qname) for t, _ in tabs)
            qslug = slug if same_page or not link else link[0]
            prereqs.append(self._quest(qslug, qname, depth if qslug == slug else depth + 1, path, seen,
                                       chain + 1 if qslug == slug else 0))
            return
        if (m := _INV_RE.search(text)):
            link = _first_link(li)
            name = _clean(re.sub(r"^(?:an?|the)\s+", "", m.group(1), flags=re.I))
            q = _QTY_RE.match(name)  # "Must have Legion Token x50 in your inventory"
            inventory.append({"name": _clean(q.group(1)) if q else name,
                              "need": int(re.sub(r"[,.]", "", q.group(2))) if q else 1, "slug": link, "hints": []})
            return
        node["requirements"].append({"html": "" if inline else _render(li), "text": text})

    @staticmethod
    def _previous(tabs: list, idx: int, either: bool) -> list[str]:
        """Quests anteriores na mesma página. "either": as alternativas (marcadas com "Either this quest or")."""
        if idx == 0:
            return []
        if not either:
            return [tabs[idx - 1][0]]
        out = []
        for i in range(idx - 1, -1, -1):
            if _EITHER_RE.search(tabs[i][1].text()):
                out.insert(0, tabs[i][0])
            elif out:
                break
        return out or [tabs[idx - 1][0]]

    @staticmethod
    def _rank(factions: dict[str, int], faction: str) -> int | None:
        key = norm_name(faction)
        if key in factions:
            return factions[key]
        for k, v in factions.items():
            if k.replace(" ", "") == key.replace(" ", ""):
                return v
        return 0 if factions else None  # a lista de reputação chegou e a facção não está nela
