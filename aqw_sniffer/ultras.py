"""Guia dos Ultras: lista de ultra bosses, comps recomendadas e passo a passo.

- /join, HP, requisitos e mecânicas: páginas da AQW Wiki.
- Comps e passo a passo: guias da comunidade (AQWG). Ficam em web/ultra_guide.json (editável);
  uma cópia em Documentos\\AQW Infos\\ultra_guide.json tem prioridade.
- Cada vaga de uma comp é cruzada com as classes da captura: "você tem (rank X)" ou "falta".
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .analysis import class_rank, owned

GUIDE_FILE = Path(__file__).parent / "web" / "ultra_guide.json"
ENRAGE = "scroll of enrage"


def load_guide(user_dir: Path | None = None) -> dict:
    for f in ([user_dir / "ultra_guide.json"] if user_dir else []) + [GUIDE_FILE]:
        try:
            if f.exists():
                data = json.loads(f.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("bosses"), list):
                    return data
        except (OSError, ValueError):
            continue
    return {"bosses": [], "status": {}}


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _my_classes(sections: dict) -> dict[str, dict]:
    mine: dict[str, dict] = {}
    for sec in ("inventory", "bank"):
        for it in sections.get(sec, []):
            if it.get("sType") != "Class" or not owned(it, sec):
                continue
            name = it.get("sName") or "?"
            cp = int(it.get("iQty") or 0)
            k = _key(name)
            if k not in mine or mine[k]["cp"] < cp:
                mine[k] = {"name": name, "cp": cp, "rank": class_rank(cp)}
    return mine


def _find(mine: dict[str, dict], cls: str) -> dict | None:
    k = _key(cls)
    if k in mine:
        return mine[k]
    # Variações do mesmo nome (ex.: "Void Highlord (IoDA)")
    hits = [v for mk, v in mine.items() if mk.startswith(k)]
    return max(hits, key=lambda v: v["cp"]) if hits else None


def _count(sections: dict, name: str) -> int:
    n = 0
    for sec in ("inventory", "bank"):
        for it in sections.get(sec, []):
            if (it.get("sName") or "").lower() == name:
                n += int(it.get("iQty") or 1)
    return n


def build(sections: dict, guide: dict) -> dict:
    mine = _my_classes(sections or {})
    has_capture = bool(mine)
    enrage = _count(sections or {}, ENRAGE)
    bosses = []
    for b in guide.get("bosses", []):
        b = dict(b)
        comps = []
        best = None
        for comp in b.get("comps", []):
            slots, used = [], set()
            for slot in comp.get("slots", []):
                have, dupe = None, False
                for cls in slot.get("classes", []):
                    hit = _find(mine, cls)
                    if not hit:
                        continue
                    # A mesma classe sua não preenche duas vagas da mesma comp (a outra vaga é de outro jogador)
                    if _key(hit["name"]) in used:
                        dupe = True
                        continue
                    have = {"class": cls, "name": hit["name"], "rank": hit["rank"]}
                    used.add(_key(hit["name"]))
                    break
                slots.append({**slot, "have": have, "dupe": dupe and not have})
            filled = sum(1 for s in slots if s["have"])
            c = {**comp, "slots": slots, "filled": filled}
            comps.append(c)
            if best is None or filled > best["filled"]:
                best = c
        b["comps"] = comps
        # Vagas que você consegue cobrir nesta luta (de qualquer comp, sem repetir papel/classe)
        roles: dict[str, dict] = {}
        for c in comps:
            for s in c["slots"]:
                if s["have"] and s["have"]["name"] not in roles:
                    roles[s["have"]["name"]] = {"name": s["have"]["name"], "rank": s["have"]["rank"], "role": s["role"]}
        b["youCan"] = list(roles.values())
        b["usesScroll"] = any(s.get("scroll") for c in comps for s in c["slots"])
        bosses.append(b)
    return {
        "updated": guide.get("updated"), "about": guide.get("about"), "sources": guide.get("sources", {}),
        "status": guide.get("status", {}), "bosses": bosses,
        "hasCapture": has_capture, "enrage": enrage,
    }
