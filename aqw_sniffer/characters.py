"""Todos os seus personagens de uma vez: busca de item, materiais somados e a evolução de cada um.

Lê só as capturas salvas (capturas/<personagem>/captura_*.json). Cada personagem usa a captura mais
recente com itens; se ela não tiver inventário, banco ou casa (captura ligada com o jogo já aberto),
essa parte vem da captura anterior que tiver, como no resto do app.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path

from .analysis import class_rank, faction_list, normalize, owned

SECTIONS = ("inventory", "bank", "house")


def _fold(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


class Characters:
    """Índice das capturas por personagem, refeito só quando algum arquivo muda."""

    def __init__(self, out_dir: Path) -> None:
        self.out_dir = out_dir
        self.lock = threading.Lock()
        self._stamp: tuple | None = None
        self._chars: dict[str, dict] = {}

    def _files(self) -> list[Path]:
        return [f for f in self.out_dir.glob("*/captura_*.json") if f.is_file()]

    def refresh(self) -> dict[str, dict]:
        files = self._files()
        stamp = tuple(sorted((str(f), f.stat().st_mtime) for f in files))
        with self.lock:
            if stamp == self._stamp:
                return self._chars
            by_folder: dict[Path, list[Path]] = {}
            for f in files:
                by_folder.setdefault(f.parent, []).append(f)
            chars: dict[str, dict] = {}
            for folder, lst in by_folder.items():
                lst.sort(key=lambda p: -p.stat().st_mtime)
                merged = self._merge(lst)
                if merged:
                    chars[merged["character"]] = merged
            self._chars, self._stamp = chars, stamp
            return chars

    @staticmethod
    def _merge(files: list[Path]) -> dict | None:
        """Captura mais recente do personagem, com as partes que faltam vindas das anteriores."""
        out: dict | None = None
        missing = set(SECTIONS)
        for f in files[:30]:
            d = _read(f)
            if not d or not d.get("character"):
                continue
            secs = d.get("sections") or {}
            if out is None:
                if not any(secs.get(s) for s in SECTIONS):
                    continue
                out = {"character": d["character"], "path": f.relative_to(f.parents[1]).as_posix(),
                       "capturedAt": d.get("captured_at"), "player": d.get("player") or {},
                       "factions": d.get("factions") or [], "sections": {}, "from": {}}
            for s in list(missing):
                lst = [i for i in secs.get(s) or [] if owned(i, s)]
                if lst:
                    out["sections"][s] = lst
                    out["from"][s] = d.get("captured_at")
                    missing.discard(s)
            if not out["player"]:
                out["player"] = d.get("player") or {}
            if not out["factions"]:
                out["factions"] = d.get("factions") or []
            if not missing and out["player"] and out["factions"]:
                break
        return out

    # ------------------------------------------------------------------ listas
    def overview(self) -> list[dict]:
        out = []
        for c in self.refresh().values():
            p = c["player"]
            classes = [it for s in ("inventory", "bank") for it in c["sections"].get(s, []) if it.get("sType") == "Class"]
            facs = faction_list(c["factions"])
            out.append({
                "character": c["character"], "path": c["path"], "capturedAt": c["capturedAt"],
                "level": p.get("level"), "gold": p.get("gold"), "coins": p.get("coins"),
                "counts": {s: len(c["sections"].get(s, [])) for s in SECTIONS},
                "classes": len(classes), "classesR10": sum(1 for it in classes if class_rank(int(it.get("iQty") or 0)) >= 10),
                "factions": len(facs), "factionsR10": sum(1 for f in facs if f["rank"] >= 10),
            })
        out.sort(key=lambda c: (-(c["level"] or 0), c["character"].lower()))
        return out

    def search(self, q: str, limit: int = 200) -> dict:
        """Itens com o texto no nome, em cada personagem e em cada lugar (inventário/banco/casa)."""
        want = _fold(q)
        if len(want) < 2:
            return {"q": q, "items": []}
        exact: dict[str, dict] = {}
        for c in self.refresh().values():
            for s in SECTIONS:
                for it in c["sections"].get(s, []):
                    name = it.get("sName") or ""
                    if want not in _fold(name):
                        continue
                    n = normalize(it, s)
                    rec = exact.setdefault(_fold(name), {"name": name, "type": n["type"], "rare": n["isRare"],
                                                         "ac": n["ac"], "member": n["member"], "total": 0, "where": []})
                    qty = max(n["qty"], 1) if n["stack"] > 1 else 1
                    rec["total"] += qty
                    rec["where"].append({"character": c["character"], "section": s, "qty": qty,
                                         "classRank": n.get("classRank")})
        items = sorted(exact.values(), key=lambda r: (_fold(r["name"]) != want, r["name"].lower()))
        return {"q": q, "items": items[:limit], "more": max(0, len(items) - limit)}

    def counts(self, names: list[str]) -> dict[str, dict[str, dict]]:
        """{material: {personagem: {inventory, bank, house, total}}} para uma lista de nomes."""
        want = {_fold(n): n for n in names if n}
        out: dict[str, dict[str, dict]] = {n: {} for n in want.values()}
        for c in self.refresh().values():
            for s in SECTIONS:
                for it in c["sections"].get(s, []):
                    k = _fold(it.get("sName") or "")
                    if k not in want:
                        continue
                    n = normalize(it, s)
                    rec = out[want[k]].setdefault(c["character"], {"inventory": 0, "bank": 0, "house": 0, "total": 0})
                    qty = max(n["qty"], 1)
                    rec[s] += qty
                    rec["total"] += qty
        return out

    # ------------------------------------------------------------------ evolução
    def timeline(self, character: str) -> dict:
        """Um ponto por captura do personagem: nível, gold, itens, classes e reputação ao longo do tempo."""
        folder = self.out_dir / re.sub(r"[^\w\-]", "_", character)
        points = []
        for f in sorted(folder.glob("captura_*.json"), key=lambda p: p.name):
            d = _read(f)
            if not d:
                continue
            secs = d.get("sections") or {}
            if not any(secs.get(s) for s in SECTIONS):
                continue
            p = d.get("player") or {}
            facs = faction_list(d.get("factions") or [])
            classes = [it for s in ("inventory", "bank") for it in secs.get(s) or []
                       if it.get("sType") == "Class" and owned(it, s)]
            try:
                when = datetime.fromisoformat(str(d.get("captured_at"))).isoformat(timespec="minutes")
            except ValueError:
                continue
            points.append({
                "date": when, "path": f.relative_to(self.out_dir).as_posix(),
                "level": p.get("level"), "gold": p.get("gold"), "coins": p.get("coins"),
                "inventory": len([i for i in secs.get("inventory") or [] if owned(i, "inventory")]) or None,
                "bank": len(secs.get("bank") or []) or None, "house": len(secs.get("house") or []) or None,
                "classes": len(classes) or None,
                "classesR10": sum(1 for it in classes if class_rank(int(it.get("iQty") or 0)) >= 10) or None,
                "rep": sum(f["rep"] for f in facs) or None,
                "factionsR10": sum(1 for f in facs if f["rank"] >= 10) or None,
            })
        # Várias capturas no mesmo dia: fica a última (o gráfico é por dia).
        by_day: dict[str, dict] = {}
        for pt in points:
            day = pt["date"][:10]
            prev = by_day.get(day)
            by_day[day] = {**(prev or {}), **{k: v for k, v in pt.items() if v is not None}}
        series = list(by_day.values())
        first, last = (series[0], series[-1]) if series else ({}, {})
        delta = {k: (last.get(k) or 0) - (first.get(k) or 0) for k in
                 ("level", "gold", "inventory", "bank", "classes", "classesR10", "rep", "factionsR10")
                 if last.get(k) is not None and first.get(k) is not None}
        return {"character": character, "points": series, "delta": delta,
                "from": first.get("date"), "to": last.get("date")}
