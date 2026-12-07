"""Painel de farm ao vivo, montado só com as mensagens que o servidor já manda.

Nada é pedido ao jogo: lemos gold/XP/reputação por kill (addGoldExp), itens ganhos
(addItems), drops (dropItem), entregas (turnIn), quests (acceptQuest/ccqr/getQuests),
pontos de classe (updateClass), subida de nível (levelUp) e o mapa atual (moveToArea).
"""
from __future__ import annotations

import time
from typing import Any, Callable

IDLE_GAP = 120  # segundos sem nada acontecendo não contam como tempo de farm no mapa


def _int(v: Any, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _map_stats() -> dict:
    return {"kills": 0, "gold": 0, "exp": 0, "cp": 0, "rep": 0, "quests": 0, "drops": 0, "sec": 0.0}


class FarmTracker:
    def __init__(self, lookup: Callable[[int], dict | None] | None = None,
                 faction_name: Callable[[int], str | None] | None = None) -> None:
        self.lookup = lookup or (lambda _id: None)
        self.faction_name = faction_name or (lambda _id: None)
        # Avisos para fora (dailies marcadas sozinhas, perfil ao vivo). Não fazem parte do reset.
        self.on_quest_done: Callable[[int, str], None] | None = None
        self.on_rep: Callable[[int, int], None] | None = None
        self.on_exp: Callable[[int], None] | None = None
        self.on_level: Callable[[dict], None] | None = None
        self.map: str | None = None
        self.reset()

    def reset(self) -> None:
        self.started: float | None = None
        self.last: float | None = None
        self.kills = 0
        self.gold = 0
        self.exp = 0
        self.quest_gold = 0
        self.quest_exp = 0
        self.items: dict[int, dict] = {}       # ItemID -> {name, gained, now, stack, used}
        self.known: dict[int, dict] = {}       # definições vistas em drops/quests
        self.drops_seen = 0
        self.quests_done: list[dict] = []
        self.quest_defs: dict[int, dict] = {}  # QuestID -> {name, reqs:[{itemId, qty}]}
        self.accepted: set[int] = set()
        self.class_cp: dict[str, dict] = {}    # nome -> {first, now}
        self.current_class: str | None = None
        self.rep: dict[int, int] = {}          # FactionID -> reputação ganha na sessão
        self.levels = 0
        self.maps: dict[str, dict] = {}        # mapa -> números da sessão naquele mapa
        self.feed: list[dict] = []             # últimos acontecimentos

    # ---------------------------------------------------------------- entrada
    def handle(self, cmd: str | None, o: dict) -> None:
        if cmd == "moveToArea":
            # Trocar de mapa não começa uma sessão de farm: só diz onde as próximas contas entram.
            name = o.get("strMapName") or str(o.get("areaName") or "").split("-")[0]
            if name:
                self.map = str(name).lower()
            return
        h = getattr(self, f"_on_{cmd}", None)
        if h is None:
            return
        now = time.time()
        if self.started is None:
            self.started = now
        if self.last is not None and self.map:
            self._at_map()["sec"] += min(now - self.last, IDLE_GAP)
        self.last = now
        h(o)

    def _at_map(self) -> dict:
        return self.maps.setdefault(self.map or "?", _map_stats())

    def _note(self, text: str) -> None:
        self.feed.append({"t": time.strftime("%H:%M:%S"), "text": text})
        del self.feed[:-60]

    def _item_def(self, item_id: int) -> dict:
        return self.known.get(item_id) or self.lookup(item_id) or {}

    def _remember(self, defs: Any) -> None:
        if isinstance(defs, dict):
            defs = list(defs.values())
        for d in defs if isinstance(defs, list) else []:
            if isinstance(d, dict) and d.get("ItemID") is not None:
                self.known[_int(d["ItemID"])] = d

    def _gain_rep(self, o: dict) -> int:
        fid, amount = _int(o.get("FactionID"), -1), _int(o.get("iRep"))
        if fid < 0 or amount <= 0:
            return 0
        self.rep[fid] = self.rep.get(fid, 0) + amount
        if self.on_rep:
            self.on_rep(fid, amount)
        return amount

    def _on_addGoldExp(self, o: dict) -> None:
        gold, exp = _int(o.get("intGold")), _int(o.get("intExp"))
        rep = self._gain_rep(o)
        if self.on_exp and exp:
            self.on_exp(exp)
        if o.get("typ") == "m":
            self.kills += 1
            self.gold += gold
            self.exp += exp
            m = self._at_map()
            m["kills"] += 1
            m["gold"] += gold
            m["exp"] += exp
            m["rep"] += rep
        cp = _int(o.get("iCP"))
        if cp and self.current_class in self.class_cp:
            self.class_cp[self.current_class]["now"] += cp
            self._at_map()["cp"] += cp

    def _on_levelUp(self, o: dict) -> None:
        self.levels += 1
        self._note(f"Subiu para o nível {_int(o.get('intLevel'))}" if o.get("intLevel") else "Subiu de nível")
        if self.on_level:
            self.on_level(o)

    def _on_dropItem(self, o: dict) -> None:
        self._remember(o.get("items"))
        for d in (o.get("items") or {}).values() if isinstance(o.get("items"), dict) else []:
            self.drops_seen += 1
            self._at_map()["drops"] += 1
            self._note(f"Drop: {d.get('sName', '?')} x{_int(d.get('iQty'), 1)}")

    def _on_addItems(self, o: dict) -> None:
        items = o.get("items") or {}
        if not isinstance(items, dict):
            return
        for key, v in items.items():
            if not isinstance(v, dict):
                continue
            item_id = _int(v.get("ItemID") or key)
            d = self._item_def(item_id)
            name = v.get("sName") or d.get("sName") or f"Item {item_id}"
            rec = self.items.setdefault(item_id, {
                "itemId": item_id, "name": name, "gained": 0, "used": 0, "times": 0,
                "now": None, "stack": _int(d.get("iStk") or v.get("iStk"), 0) or None,
            })
            qty = _int(v.get("iQty"), 1)
            rec["gained"] += qty
            rec["times"] += 1
            if v.get("iQtyNow") is not None:
                rec["now"] = _int(v.get("iQtyNow"))
            self._note(f"+{qty} {name}" + (f" (agora {rec['now']})" if rec["now"] is not None else ""))

    def _on_turnIn(self, o: dict) -> None:
        for part in str(o.get("sItems") or "").split(","):
            if ":" not in part:
                continue
            a, b = part.split(":", 1)
            item_id, qty = _int(a), _int(b)
            rec = self.items.get(item_id)
            if rec:
                rec["used"] += qty
                if rec["now"] is not None:
                    rec["now"] = max(0, rec["now"] - qty)

    def _on_getQuests(self, o: dict) -> None:
        quests = o.get("quests") or {}
        if isinstance(quests, list):
            quests = {q.get("QuestID"): q for q in quests if isinstance(q, dict)}
        for qid, q in quests.items() if isinstance(quests, dict) else []:
            if not isinstance(q, dict):
                continue
            self._remember(q.get("oItems"))
            reqs = []
            for t in q.get("turnin") or []:
                if isinstance(t, dict) and t.get("ItemID") is not None:
                    reqs.append({"itemId": _int(t["ItemID"]), "qty": _int(t.get("iQty"), 1)})
            self.quest_defs[_int(q.get("QuestID") or qid)] = {"name": q.get("sName") or f"Quest {qid}", "reqs": reqs}

    def _on_acceptQuest(self, o: dict) -> None:
        if _int(o.get("bSuccess")):
            self.accepted.add(_int(o.get("QuestID")))

    def _on_ccqr(self, o: dict) -> None:
        if not _int(o.get("bSuccess")):
            return
        r = o.get("rewardObj") or {}
        g, x = _int(r.get("intGold")), _int(r.get("intExp"))
        self.quest_gold += g
        self.quest_exp += x
        rep = self._gain_rep(r)
        if self.on_exp and x:
            self.on_exp(x)
        m = self._at_map()
        m["quests"] += 1
        m["gold"] += g
        m["exp"] += x
        m["rep"] += rep
        qid = _int(o.get("QuestID"))
        name = o.get("sName") or self.quest_defs.get(qid, {}).get("name") or "Quest"
        self.quests_done.append({"id": qid, "name": name, "gold": g, "exp": x, "rep": rep,
                                 "t": time.strftime("%H:%M:%S")})
        self._note(f"Quest concluída: {name}")
        if self.on_quest_done:
            try:
                self.on_quest_done(qid, name)
            except Exception:
                pass

    def _on_updateClass(self, o: dict) -> None:
        name = o.get("sClassName")
        if not name:
            return
        cp = _int(o.get("iCP"))
        rec = self.class_cp.setdefault(name, {"first": cp, "now": cp})
        if cp > rec["now"]:
            self._at_map()["cp"] += cp - rec["now"]
        rec["now"] = cp
        self.current_class = name

    # ---------------------------------------------------------------- saída
    def _hours(self) -> float:
        elapsed = (self.last - self.started) if self.started and self.last else 0
        elapsed = max(elapsed, time.time() - self.started if self.started else 0)
        return max(elapsed / 3600, 1 / 60)  # mínimo de 1 minuto para a taxa não explodir

    def map_summary(self) -> list[dict]:
        """Números por mapa desta sessão (tempo só conta enquanto algo acontece)."""
        out = []
        for name, m in self.maps.items():
            if name == "?" or not (m["kills"] or m["quests"]):
                continue
            out.append({"map": name, **{k: v for k, v in m.items() if k != "sec"}, "sec": round(m["sec"])})
        return sorted(out, key=lambda m: -m["sec"])

    def summary(self, inventory_qty: Callable[[int], int | None] | None = None) -> dict:
        elapsed = (self.last - self.started) if self.started and self.last else 0
        elapsed = max(elapsed, time.time() - self.started if self.started else 0)
        hours = self._hours()

        def rate(v: float) -> float:
            return round(v / hours, 1) if self.started else 0

        items = []
        for rec in self.items.values():
            now = rec["now"]
            stack = rec["stack"]
            items.append({**rec, "perHour": rate(rec["gained"]),
                          # quantos kills, em média, para cada vez que o item veio (chance observada)
                          "killsPer": round(self.kills / rec["times"], 1) if self.kills and rec["times"] else None,
                          "atCap": bool(stack and now is not None and now >= stack)})
        items.sort(key=lambda r: -r["gained"])

        def have(item_id: int) -> int:
            rec = self.items.get(item_id)
            if rec and rec["now"] is not None:
                return rec["now"]
            return (inventory_qty(item_id) if inventory_qty else None) or 0

        quests = []
        for qid in sorted(self.accepted):
            qd = self.quest_defs.get(qid)
            if not qd:
                continue
            reqs = []
            for r in qd["reqs"]:
                d = self._item_def(r["itemId"])
                h = have(r["itemId"])
                per_h = self.items.get(r["itemId"], {}).get("gained", 0) / hours if self.started else 0
                left = max(0, r["qty"] - h)
                reqs.append({"name": d.get("sName") or f"Item {r['itemId']}", "need": r["qty"], "have": h,
                             "etaMin": round(left / per_h * 60) if left and per_h > 0 else (0 if not left else None)})
            quests.append({"id": qid, "name": qd["name"], "reqs": reqs,
                           "ready": all(x["have"] >= x["need"] for x in reqs) if reqs else False})

        cp_gain = sum(max(0, c["now"] - c["first"]) for c in self.class_cp.values())
        reps = [{"id": fid, "name": self.faction_name(fid) or f"Facção {fid}", "gained": v, "perHour": rate(v)}
                for fid, v in self.rep.items()]
        reps.sort(key=lambda r: -r["gained"])
        return {
            "active": self.started is not None,
            "elapsedSec": round(elapsed),
            "map": self.map,
            "kills": self.kills, "killsPerHour": rate(self.kills),
            "gold": self.gold + self.quest_gold, "goldPerHour": rate(self.gold + self.quest_gold),
            "exp": self.exp + self.quest_exp, "expPerHour": rate(self.exp + self.quest_exp),
            "cp": cp_gain, "cpPerHour": rate(cp_gain),
            "classes": [{"name": k, **v, "gained": v["now"] - v["first"]} for k, v in self.class_cp.items()],
            "currentClass": self.current_class,
            "rep": reps,
            "levels": self.levels,
            "drops": self.drops_seen,
            "questsDone": len(self.quests_done), "questsPerHour": rate(len(self.quests_done)),
            "recentQuests": self.quests_done[-15:][::-1],
            "items": items,
            "capped": [i for i in items if i["atCap"]],
            "quests": quests,
            "maps": self.map_summary(),
            "feed": self.feed[::-1][:40],
        }
