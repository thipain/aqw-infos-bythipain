"""Guia de classes: o que usar para cada tarefa com as classes que você tem.

- Rank de cada classe: vem da captura (a quantidade do item de classe são os Class Points).
- Enhancement recomendado: vem da descrição da própria classe no jogo ("Recommended enhancement: X").
- Enhancement atual: EnhPatternID do item. Os básicos têm número fixo; os Forge especiais (capa, elmo
  e arma) usam outros números e aparecem só como "Forge/especial".
- Papel da classe (farm, solo, suporte, ultra) e o caminho sugerido: class_guide.json (sugestão da
  comunidade, editável). Uma cópia em Documentos\\AQW Infos\\class_guide.json tem prioridade.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .analysis import CLASS_RANKS, class_rank, owned

GUIDE_FILE = Path(__file__).parent / "web" / "class_guide.json"

# EnhPatternID dos enhancements básicos (os mesmos números que o jogo manda em cada item).
ENH_PATTERNS = {
    1: "Adventurer", 2: "Fighter", 3: "Thief", 4: "Armsman", 5: "Hybrid",
    6: "Wizard", 7: "Healer", 8: "Spellbreaker", 9: "Lucky", 10: "Forge",
}
ENH_WORDS = {
    "fighter": "Fighter", "figher": "Fighter", "thief": "Thief", "armsman": "Armsman", "hybrid": "Hybrid",
    "wizard": "Wizard", "healer": "Healer", "spellbreaker": "Spellbreaker", "lucky": "Lucky", "luck": "Lucky",
    "forge": "Forge",
}
_REC_RE = re.compile(r"recommended\s+enhancements?\s*:?\s*([^.\n]+)", re.I)
ENH_OUTDATED = 5  # níveis abaixo do seu level para avisar que dá para melhorar o enhancement


def enh_name(pattern_id) -> str | None:
    try:
        pid = int(pattern_id)
    except (TypeError, ValueError):
        return None
    if pid <= 0:
        return None
    return ENH_PATTERNS.get(pid, "Forge/especial")


def recommended_enh(desc: str) -> list[str]:
    """'Recommended enhancement: Wizard, Lucky' -> ['Wizard', 'Lucky'] (aceita os erros de digitação do jogo)."""
    m = _REC_RE.search(desc or "")
    if not m:
        return []
    out: list[str] = []
    for word in re.findall(r"[A-Za-z]+", m.group(1)):
        name = ENH_WORDS.get(word.lower())
        if name and name not in out:
            out.append(name)
    return out


def load_guide(user_dir: Path | None = None) -> dict:
    for f in ([user_dir / "class_guide.json"] if user_dir else []) + [GUIDE_FILE]:
        try:
            if f.exists():
                data = json.loads(f.read_text(encoding="utf-8"))
                if isinstance(data, dict) and isinstance(data.get("classes"), dict):
                    return data
        except (OSError, ValueError):
            continue
    return {"roles": {}, "classes": {}, "path": []}


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def build(sections: dict, player: dict, guide: dict) -> dict:
    level = int(player.get("level") or 0)
    gclasses = {_key(k): {"name": k, **v} for k, v in guide.get("classes", {}).items()}

    # Classes que você tem (a mesma classe pode estar em mais de uma seção: fica a de mais CP)
    mine: dict[str, dict] = {}
    for sec in ("inventory", "bank"):
        for it in sections.get(sec, []):
            if it.get("sType") != "Class" or not owned(it, sec):
                continue
            name = it.get("sName") or "?"
            cp = int(it.get("iQty") or 0)
            k = _key(name)
            if k in mine and mine[k]["cp"] >= cp:
                continue
            g = gclasses.get(k, {})
            rec = recommended_enh(it.get("sDesc") or "")
            cur = enh_name(it.get("EnhPatternID"))
            enh_lvl = it.get("EnhLvl")
            rank = class_rank(cp)
            mine[k] = {
                "name": name, "cp": cp, "rank": rank, "maxed": rank >= 10,
                "nextLeft": None if rank >= 10 else max(0, CLASS_RANKS[rank] - cp),
                "section": sec, "equipped": bool(it.get("bEquip")),
                "ac": bool(it.get("bCoins")), "member": bool(it.get("bUpg")),
                "recommended": rec, "enh": cur, "enhLevel": enh_lvl,
                # "ok" = o que o jogo sugere (ou Forge); "lucky" = genérico que serve para quase tudo;
                # "other" = outro tipo; None = sem sugestão do jogo ou sem enhancement
                "enhMatch": None if not rec or cur in (None, "Adventurer") else
                            "ok" if cur in rec or cur.startswith("Forge") else "lucky" if cur == "Lucky" else "other",
                "enhOutdated": bool(enh_lvl) and level - int(enh_lvl) >= ENH_OUTDATED,
                "noEnh": cur in (None, "Adventurer"),
                "roles": g.get("roles", []), "tier": g.get("tier", 0), "note": g.get("note", ""),
                "inGuide": bool(g),
            }

    classes = sorted(mine.values(), key=lambda c: (-c["equipped"], -c["tier"], -c["rank"], c["name"].lower()))

    # Melhor classe sua para cada papel + o que falta da lista
    best = {}
    for role, info in guide.get("roles", {}).items():
        have = sorted((c for c in classes if role in c["roles"]), key=lambda c: (-c["tier"], -c["rank"]))
        top_tier = max((c["tier"] for c in have), default=0)
        missing = sorted((g for k, g in gclasses.items() if role in g.get("roles", []) and k not in mine
                          and g.get("tier", 0) >= top_tier), key=lambda g: -g.get("tier", 0))
        best[role] = {
            "label": info.get("label", role), "desc": info.get("desc", ""),
            "use": [{"name": c["name"], "rank": c["rank"], "maxed": c["maxed"], "enh": c["enh"],
                     "recommended": c["recommended"], "tier": c["tier"]} for c in have[:3]],
            "next": [{"name": g["name"], "tier": g.get("tier", 0), "note": g.get("note", "")} for g in missing[:3]],
        }

    path = []
    for step in guide.get("path", []):
        items = [{"name": n, "owned": _key(n) in mine,
                  "rank": mine[_key(n)]["rank"] if _key(n) in mine else None} for n in step.get("classes", [])]
        path.append({"title": step.get("title", ""), "desc": step.get("desc", ""), "classes": items,
                     "done": sum(1 for i in items if i["owned"])})

    # Equipamento com enhancement abaixo do seu level (esquecer de reenhanciar é comum ao subir de nível)
    gear = []
    for it in sections.get("inventory", []):
        if not it.get("bEquip") or it.get("EnhLvl") in (None, 0):
            continue
        lvl = int(it.get("EnhLvl") or 0)
        if level - lvl >= ENH_OUTDATED:
            gear.append({"name": it.get("sName"), "type": it.get("sType"), "enhLevel": lvl,
                         "enh": enh_name(it.get("EnhPatternID"))})

    return {
        "level": level,
        "classes": classes,
        "summary": {
            "total": len(classes),
            "maxed": sum(1 for c in classes if c["maxed"]),
            "noEnh": sum(1 for c in classes if c["noEnh"]),
            "outdated": sum(1 for c in classes if c["enhOutdated"]),
        },
        "best": best,
        "path": path,
        "gearOutdated": gear,
        "roles": guide.get("roles", {}),
    }
