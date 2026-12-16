"""Enhancements da Forge: o que cada um faz, qual quest libera, o que ela pede e o que você já tem.

Tudo vem da AQW Wiki (cache do app):
  - forge-weapon-enhancements, forge-helmet-enhancements, forge-cape-enhancements: cada enhancement,
    o efeito e a quest que libera ("Must have completed the 'X' quest").
  - cysero-s-forge-s-quests: requisitos de cada quest (nível, rank de Blacksmithing, quest anterior, itens).
Quais você já liberou: o app marca sozinho quando você entrega a quest com a captura ligada,
e você pode marcar à mão (forge.json, por personagem).
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

from .wiki import Node, WikiClient, node_fields, page_content, quest_tabs

PAGES = {"weapon": "forge-weapon-enhancements", "helm": "forge-helmet-enhancements",
         "cape": "forge-cape-enhancements"}
SLOT_LABELS = {"weapon": "Arma", "helm": "Elmo", "cape": "Capa"}
QUESTS_PAGE = "cysero-s-forge-s-quests"
PARSER_VER = 1
NOT_ENH = {"world", "items", "other info"}


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\xa0", " ")).strip()


def _fold(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _clean(text).lower().replace("’", "'"))


def _own_text(li: Node) -> str:
    """Texto de um <li> sem as sublistas dele."""
    parts = []
    for c in li.children:
        if isinstance(c, str):
            parts.append(c)
        elif c.tag not in ("ul", "ol"):
            parts.append(c.text())
    return _clean("".join(parts))


def _lis(lst: Node) -> list[Node]:
    return [c for c in lst.children if isinstance(c, Node) and c.tag == "li"]


def parse_enhancements(raw: str) -> list[dict]:
    """Blocos "+ Nome" da página de enhancements: nome, quest que libera e efeito."""
    _, content = page_content(raw)
    if content is None:
        return []
    out = []
    for block in content.find_all(lambda n: n.tag == "div" and "collapsible-block" in n.cls()):
        folded = block.find_all(lambda n: n.tag == "a" and "collapsible-block-link" in n.cls())
        unfolded = block.find_all(lambda n: n.tag == "div" and "collapsible-block-content" in n.cls())
        if not folded or not unfolded:
            continue
        name = _clean(folded[0].text()).lstrip("+-").strip()
        if not name or name.lower() in NOT_ENH:
            continue
        body = unfolded[0]
        text = _clean(body.text())
        m = re.search(r"Must have completed the\s*'([^']+(?:'s [^']+)?)'\s*quest", text)
        quest = None
        if m:
            quest = _clean(m.group(1))
        else:
            links = body.find_all(lambda n: n.tag == "a" and "quests" in (n.attrs.get("href") or ""))
            quest = _clean(links[0].text()) if links else None
        # efeito: de "Special skill/passive..." até a tabela de níveis
        effect = re.split(r"\bLevel\s+STR\b", text)[0]
        sp = re.search(r"Special (?:skill|passive|trait)", effect)
        effect = effect[sp.start():] if sp else ""
        lines = [ln for ln in re.split(r"(?<=[.:])\s+(?=[A-Z+\-0-9])", effect) if ln.strip()]
        costs = re.findall(r"\b(\d{2,3})\s+(?:[-\d]+\s+){6}([\d,]+)\s+Gold", text)
        out.append({"name": name, "quest": quest, "effect": [_clean(x) for x in lines][:8],
                    "costs": [{"level": int(lv), "gold": int(g.replace(",", ""))} for lv, g in costs]})
    return out


def parse_quests(raw: str) -> dict[str, dict]:
    """Requisitos de cada quest da Forge: nível, rank de Blacksmithing, quest anterior, itens."""
    out = {}
    previous = None
    for title, body in quest_tabs(raw):
        f = node_fields(body)
        reqs, hold = [], []
        for lst in (f.get("Requirements") or {}).get("lists", []):
            for li in _lis(lst):
                t = _own_text(li)
                reqs.append(t)
                if "following items" in t:  # "Must have the following items in your inventory:" + sublista
                    for sub in li.find_all(lambda n: n.tag == "li"):
                        hold.append(_own_text(sub))
        items = []
        for lst in (f.get("Items Required") or {}).get("lists", []):
            for li in _lis(lst):
                t = _own_text(li)
                if not t or t.upper() == "N/A":
                    continue
                m = re.match(r"(.+?)\s+x\s*([\d,]+)\b", t)
                items.append({"name": _clean(m.group(1)) if m else t,
                              "qty": int(m.group(2).replace(",", "")) if m else 1})
        level = rank = None
        prev, needs, classes = [], list(hold), []
        for r in reqs:
            if m := re.search(r"Level\s+(\d+)", r):
                level = int(m.group(1))
            elif m := re.search(r"Rank\s+(\d+)\s+Blacksmithing", r, re.I):
                rank = int(m.group(1))
            elif m := re.search(r"completed the\s*'(.+?)'\s*quest", r):
                prev.append(_clean(m.group(1)))
            elif "previous quest" in r and previous:
                prev.append(previous)
            elif "following items" in r:
                continue
            elif m := re.search(r"Must have (.+?) Rank (\d+) in your inventory", r):
                classes.append({"name": _clean(m.group(1)), "rank": int(m.group(2))})
            elif m := re.search(r"Must have (.+?) in your inventory", r):
                needs.append(_clean(m.group(1)))
        note = _clean((f.get("Note") or {}).get("text") or "")
        out[_fold(title)] = {"title": title, "level": level, "blacksmithing": rank, "after": prev,
                             "hold": [h for h in needs if h], "classes": classes, "items": items, "note": note,
                             "requirements": reqs}
        previous = title
    return out


class Forge:
    def __init__(self, wiki: WikiClient, out_dir: Path) -> None:
        self.wiki = wiki
        self.out_dir = out_dir
        self.lock = threading.Lock()
        self.job = {"running": False, "error": None}
        self.data: dict | None = None

    # ------------------------------------------------------------------ dados da wiki
    def _load(self) -> dict:
        enh = {}
        for slot, slug in PAGES.items():
            enh[slot] = self.wiki.parsed("forge-enh", slug, PARSER_VER, parse_enhancements) or []
        quests = self.wiki.parsed("forge-quests", QUESTS_PAGE, PARSER_VER, parse_quests) or {}
        if not any(enh.values()):
            raise RuntimeError("Não consegui ler as páginas da Forge na wiki (sem internet?)")
        return {"enh": enh, "quests": quests}

    def ensure(self) -> bool:
        """Lê as páginas em segundo plano na primeira vez. True quando os dados estão prontos."""
        if self.data:
            return True
        with self.lock:
            if self.job["running"]:
                return False
            self.job = {"running": True, "error": None}

        def work():
            try:
                self.data = self._load()
            except Exception as e:
                self.job["error"] = str(e)
            finally:
                self.job["running"] = False
        threading.Thread(target=work, daemon=True, name="forge").start()
        return False

    # ------------------------------------------------------------------ o que você já liberou
    def _state_file(self, character: str) -> Path:
        return self.out_dir / re.sub(r"[^\w\-]", "_", character) / "forge.json"

    def unlocked(self, character: str | None) -> dict[str, str]:
        if not character:
            return {}
        try:
            data = json.loads(self._state_file(character).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def set_unlocked(self, character: str, quest: str, done: bool, how: str = "manual") -> dict[str, str]:
        state = self.unlocked(character)
        key = _fold(quest)
        if done:
            state[key] = how
        else:
            state.pop(key, None)
        path = self._state_file(character)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        return state

    def quest_done(self, character: str | None, quest_name: str) -> bool:
        """Chamado ao entregar uma quest com a captura ligada: marca se for quest da Forge."""
        if not character or not self.data:
            return False
        if _fold(quest_name) not in self.data["quests"]:
            return False
        self.set_unlocked(character, quest_name, True, how="captura")
        return True

    # ------------------------------------------------------------------ resultado para a interface
    def status(self, character: str | None, owned: dict[str, int], level: int | None,
               blacksmithing: int | None, completed: set[str] | None = None,
               class_ranks: dict[str, int] | None = None) -> dict:
        if not self.ensure():
            return {"running": True, "error": self.job.get("error")}
        quests = self.data["quests"]
        done = self.unlocked(character)

        def is_done(name: str | None) -> bool:
            return bool(name) and (_fold(name) in done or (completed is not None and _fold(name) in completed))

        slots = []
        total = ready = unlocked_n = 0
        for slot, lst in self.data["enh"].items():
            rows = []
            for e in lst:
                q = quests.get(_fold(e.get("quest") or "")) or {}
                checks = []
                if q.get("level"):
                    checks.append({"label": f"Nível {q['level']}", "ok": level is not None and level >= q["level"],
                                   "unknown": level is None})
                if q.get("blacksmithing"):
                    checks.append({"label": f"Rank {q['blacksmithing']} de Blacksmithing",
                                   "ok": blacksmithing is not None and blacksmithing >= q["blacksmithing"],
                                   "unknown": blacksmithing is None})
                for prev in q.get("after") or []:
                    forge_prev = _fold(prev) in quests
                    checks.append({"label": f"Quest '{prev}'", "ok": is_done(prev),
                                   "unknown": not forge_prev and not is_done(prev), "quest": prev})
                for h in q.get("hold") or []:
                    base = re.sub(r"\s*\((?:class|item|ac|0 ac)\)$", "", h.strip(), flags=re.I).lower()
                    have = owned.get(h.lower().strip(), 0) or owned.get(base, 0)
                    checks.append({"label": f"Ter {h}", "ok": have > 0, "item": h})
                for c in q.get("classes") or []:
                    got = (class_ranks or {}).get(c["name"].lower().strip())
                    checks.append({"label": f"Classe {c['name']} rank {c['rank']}",
                                   "ok": got is not None and got >= c["rank"], "item": c["name"]})
                items = []
                for it in q.get("items") or []:
                    have = owned.get(it["name"].lower().strip(), 0)
                    items.append({**it, "have": have, "ok": have >= it["qty"]})
                is_unlocked = is_done(e.get("quest"))
                all_ok = all(c["ok"] for c in checks) and all(i["ok"] for i in items)
                total += 1
                unlocked_n += is_unlocked
                ready += (not is_unlocked and all_ok)
                rows.append({**e, "slot": slot, "unlocked": is_unlocked, "ready": not is_unlocked and all_ok,
                             "checks": checks, "items": items, "note": q.get("note") or "",
                             "questFound": bool(q)})
            slots.append({"slot": slot, "label": SLOT_LABELS[slot], "enhancements": rows})
        return {"running": False, "character": character, "level": level, "blacksmithing": blacksmithing,
                "slots": slots, "total": total, "unlocked": unlocked_n, "ready": ready,
                "source": "https://aqwwiki.wikidot.com/" + QUESTS_PAGE}
