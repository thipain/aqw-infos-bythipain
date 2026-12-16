"""Medidor de dano (DPS), log de combate e avisos de luta (Ultras), só com o que o servidor já manda.

Tudo sai da mensagem "ct" (combate), que o servidor manda para todo mundo no mapa:
  - "sarsa": ações dos jogadores  [{"cInf": "p:<uid>", "a": [{"tInf": "m:<id>", "hp": dano, "type": "hit|crit|miss|dodge"}]}]
  - "sara":  ataques dos monstros [{"actionResult": {"cInf": "m:<id>", "tInf": "p:<uid>", "hp": dano, "type": "hit"}}]
  - "p":     HP dos jogadores     {"<nome em minúsculas>": {"intHP": .., "intMP": .., "intState": ..}}
  - "m":     HP dos monstros      {"<MonMapID>": {"intHP": .., "intState": 0 = morto}}
  - "anims": golpes e falas       [{"cInf": "m:<id>", "msg": "Nulgath prepares a counter attack!", "animStr": "Reflect"}]
  - "a":     auras                [{"cmd": "aura+", "cInf": "m:1", "tInf": "m:1", "auras": [{"nam": "Counter Attack", "dur": 6}]}]
Nomes e HP máximo dos monstros chegam no "moveToArea" (monBranch + mondef).

O dano "seu" vem do sarsa com o seu uid. Se o jogo não mandar o sarsa, ainda medimos o dano total
no alvo pela queda de HP dos monstros (de todo o grupo).
"""
from __future__ import annotations

import re
import time
from typing import Any, Callable

FIGHT_GAP = 8.0          # segundos sem combate encerram a luta
MAX_FIGHTS = 40          # lutas guardadas na sessão
COUNTER_WORDS = "counter attack"
LOW_HP = 0.30            # aviso de HP baixo abaixo de 30%


def _int(v: Any, default: int = 0) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _ref(v: Any) -> tuple[str, str] | None:
    """'p:12345' -> ('p', '12345'); 'm:3' -> ('m', '3')."""
    s = str(v or "")
    if ":" not in s:
        return None
    kind, _, ident = s.partition(":")
    return kind, ident.split(",")[0]


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


class Fight:
    def __init__(self, start: float, cls: str | None) -> None:
        self.start = start
        self.last = start
        self.cls = cls
        self.damage = 0          # seu dano (sarsa)
        self.target_damage = 0   # queda de HP dos monstros (todo o grupo)
        self.hits = self.crits = self.misses = self.dodges = 0
        self.max_hit = 0
        self.taken = 0
        self.healed = 0
        self.deaths = 0
        self.kills = 0
        self.by_target: dict[str, int] = {}

    def summary(self, now: float | None = None, active: bool = False) -> dict:
        end = now if (active and now) else self.last
        sec = max(1.0, end - self.start)
        swings = self.hits + self.crits + self.misses + self.dodges
        target = max(self.by_target, key=self.by_target.get) if self.by_target else None
        return {
            "start": self.start, "sec": round(sec, 1), "class": self.cls, "target": target, "active": active,
            "damage": self.damage, "dps": round(self.damage / sec), "targetDamage": self.target_damage,
            "targetDps": round(self.target_damage / sec), "hits": self.hits, "crits": self.crits,
            "misses": self.misses, "dodges": self.dodges, "maxHit": self.max_hit,
            "critPct": round(self.crits / swings * 100) if swings else 0,
            "missPct": round((self.misses + self.dodges) / swings * 100) if swings else 0,
            "taken": self.taken, "healed": self.healed, "deaths": self.deaths, "kills": self.kills,
        }


class CombatTracker:
    """Lutas da sessão, DPS por classe, grupo e avisos. `me()` devolve (uid, nome) do seu personagem."""

    def __init__(self, me: Callable[[], tuple[int | None, str | None]],
                 current_class: Callable[[], str | None] = lambda: None,
                 clock: Callable[[], float] = time.time) -> None:
        self.me = me
        self.current_class = current_class
        self.clock = clock
        self.rules: list[dict] = []           # regras dos Ultras (guia)
        self.on_boss_kill: Callable[[str], None] | None = None
        self.mons: dict[str, dict] = {}       # MonMapID -> {name, hp, hpMax}
        self.map: str | None = None
        self.reset()

    def reset(self) -> None:
        self.fight: Fight | None = None
        self.fights: list[dict] = []
        self.party: dict[str, dict] = {}       # nome -> {hp, hpMax, t, dead}
        self.alerts: list[dict] = []
        self.alert_seq = getattr(self, "alert_seq", 0)  # não volta a 0: a tela usa o id para não repetir o som
        self.deaths = 0
        self._fired: set[str] = set()          # regras de HP/tempo já disparadas nesta luta
        self._armed: set[str] = set()          # marcas de HP que o boss ainda não tinha passado quando você chegou
        self._low_hp_at = 0.0
        self._boss_seen: dict[str, float] = {}  # nome do monstro -> primeiro golpe da luta
        self._targets: dict[str, float] = {}    # MonMapID que você atacou -> quando

    # ------------------------------------------------------------------ entrada
    def handle(self, cmd: str | None, o: dict) -> None:
        if cmd == "moveToArea":
            self._area(o)
        elif cmd == "ct":
            self._ct(o)
        elif cmd == "respawnMon":
            mid = str(o.get("MonMapID") or o.get("id") or "")
            if mid in self.mons:
                self.mons[mid]["hp"] = self.mons[mid]["hpMax"]
        elif cmd == "mtls":
            mid, data = str(o.get("id") or ""), o.get("o")
            if mid in self.mons and isinstance(data, dict) and data.get("intHP") is not None:
                self.mons[mid]["hp"] = _int(data["intHP"])

    def attack(self, parts: list[str]) -> None:
        """Pedido de ataque do seu cliente (%xt%zm%gar%sala%id%skill>m:3,m:4%...): você está lutando."""
        now = self.clock()
        f = self._fight(now)
        f.last = now
        for p in parts:
            for t in re.findall(r"m:(\d+)", p):
                self._targets[t] = now

    def _area(self, o: dict) -> None:
        self._end_fight()
        self.map = str(o.get("strMapName") or "").lower() or self.map
        defs = {}
        for d in o.get("mondef") or []:
            if isinstance(d, dict):
                defs[str(d.get("MonID"))] = d
        self.mons = {}
        for m in o.get("monBranch") or []:
            if not isinstance(m, dict):
                continue
            d = defs.get(str(m.get("MonID")), {})
            hp_max = _int(m.get("intHPMax") or d.get("intHPMax"))
            self.mons[str(m.get("MonMapID"))] = {
                "name": d.get("strMonName") or m.get("strMonName") or f"Monstro {m.get('MonMapID')}",
                "hp": _int(m.get("intHP"), hp_max), "hpMax": hp_max,
            }
        self.party = {}

    def _mon(self, mid: str) -> dict:
        return self.mons.setdefault(mid, {"name": f"Monstro {mid}", "hp": 0, "hpMax": 0})

    # ------------------------------------------------------------------ ct
    def _ct(self, o: dict) -> None:
        now = self.clock()
        uid, name = self.me()
        me_p = f"p:{uid}" if uid is not None else None
        acted = False

        for anim in o.get("anims") or []:
            if isinstance(anim, dict):
                self._anim(anim, now)

        for act in o.get("a") or []:
            if isinstance(act, dict):
                self._aura(act, now, me_p)

        for s in o.get("sarsa") or []:
            if not isinstance(s, dict):
                continue
            mine = me_p is not None and str(s.get("cInf")) == me_p
            for a in s.get("a") or []:
                if not isinstance(a, dict):
                    continue
                hp = _int(a.get("hp"))
                typ = str(a.get("type") or a.get("typ") or "hit").lower()
                tgt = _ref(a.get("tInf"))
                if mine:
                    acted = True
                    f = self._fight(now)
                    if hp < 0 or (tgt and tgt[0] == "p"):
                        f.healed += abs(hp) if hp < 0 else 0
                        continue
                    if typ == "miss":
                        f.misses += 1
                    elif typ == "dodge":
                        f.dodges += 1
                    elif typ == "crit":
                        f.crits += 1
                    else:
                        f.hits += 1
                    if hp > 0:
                        f.damage += hp
                        f.max_hit = max(f.max_hit, hp)
                        if tgt and tgt[0] == "m":
                            mname = self._mon(tgt[1])["name"]
                            f.by_target[mname] = f.by_target.get(mname, 0) + hp
                            self._boss_seen.setdefault(mname, now)
                            self._targets[tgt[1]] = now
                elif tgt and me_p and f"{tgt[0]}:{tgt[1]}" == me_p and hp < 0:
                    self._fight(now).healed += -hp  # cura que outro jogador deu em você

        for s in o.get("sara") or []:
            r = s.get("actionResult") if isinstance(s, dict) else None
            if not isinstance(r, dict):
                continue
            tgt = _ref(r.get("tInf"))
            if me_p and tgt and f"{tgt[0]}:{tgt[1]}" == me_p:
                hp = _int(r.get("hp"))
                if hp > 0:
                    acted = True
                    self._fight(now).taken += hp

        mons = o.get("m")
        if isinstance(mons, dict):
            for mid, st in mons.items():
                if isinstance(st, dict):
                    acted |= self._mon_state(str(mid), st, now)

        players = o.get("p")
        if isinstance(players, dict):
            for pname, st in players.items():
                if isinstance(st, dict):
                    self._player_state(str(pname), st, now, (name or "").lower())

        if acted and self.fight:
            self.fight.last = now
        self._check_rules(now)

    def _fight(self, now: float) -> Fight:
        if self.fight and now - self.fight.last > FIGHT_GAP:
            self._end_fight()
        if not self.fight:
            self.fight = Fight(now, self.current_class())
            self._fired = set()
            self._armed = set()
            self._boss_seen = {}
        return self.fight

    def _end_fight(self) -> None:
        f = self.fight
        self.fight = None
        if f and (f.damage or f.target_damage or f.taken):
            self.fights.append(f.summary())
            del self.fights[:-MAX_FIGHTS]

    def _mon_state(self, mid: str, st: dict, now: float) -> bool:
        mon = self._mon(mid)
        acted = False
        if st.get("intHP") is not None:
            hp = _int(st["intHP"])
            if hp > mon.get("hpMax", 0):
                mon["hpMax"] = hp
            drop = mon.get("hp", 0) - hp
            # Só conta o monstro que você está atacando (num mapa cheio, os outros lutam sozinhos).
            mine = now - self._targets.get(mid, -1e9) < FIGHT_GAP
            if 0 < drop and mon.get("hp", 0) > 0 and self.fight and mine:
                self.fight.target_damage += drop
                self._boss_seen.setdefault(mon["name"], now)
                acted = True
            mon["hp"] = hp
        if st.get("intState") is not None and _int(st["intState"]) == 0 and not mon.get("dead"):
            mon["dead"] = True
            if self.fight:
                self.fight.kills += 1
            if self.on_boss_kill and any(self._is_boss(r, mon["name"]) for r in self.rules):
                try:
                    self.on_boss_kill(mon["name"])
                except Exception:
                    pass
        elif st.get("intState") is not None and _int(st["intState"]) > 0:
            mon["dead"] = False
        return acted

    def _player_state(self, pname: str, st: dict, now: float, me: str) -> None:
        rec = self.party.setdefault(pname, {"name": pname, "hp": 0, "hpMax": 0, "t": now, "dead": False})
        if st.get("intHPMax") is not None:
            rec["hpMax"] = _int(st["intHPMax"])
        if st.get("intHP") is not None:
            hp = _int(st["intHP"])
            rec["hp"] = hp
            rec["hpMax"] = max(rec["hpMax"], hp)
            rec["dead"] = hp <= 0
        rec["t"] = now
        if pname != me or st.get("intHP") is None:
            return
        hp, hp_max = rec["hp"], rec["hpMax"]
        if hp <= 0:
            self.deaths += 1
            if self.fight:
                self.fight.deaths += 1
            self.alert("Você morreu.", "info", 4, key="death")
        elif hp_max and hp / hp_max < LOW_HP and now - self._low_hp_at > 10:
            self._low_hp_at = now
            self.alert(f"HP baixo: {round(hp / hp_max * 100)}%", "danger", 4, key="lowhp")

    # ------------------------------------------------------------------ avisos
    def alert(self, text: str, level: str = "warn", sec: float = 5, key: str | None = None) -> None:
        now = self.clock()
        self.alerts = [a for a in self.alerts if a["until"] > now and (key is None or a.get("key") != key)]
        self.alert_seq += 1
        self.alerts.append({"id": self.alert_seq, "t": now, "until": now + sec, "text": text, "level": level,
                            "key": key})
        del self.alerts[:-8]

    def _anim(self, anim: dict, now: float) -> None:
        caster = _ref(anim.get("cInf"))
        if not caster or caster[0] != "m":
            return
        msg = str(anim.get("msg") or "").strip()
        anims = str(anim.get("animStr") or "").split(",")
        mon = self._mon(caster[1])["name"]
        if msg and COUNTER_WORDS in msg.lower():
            self.alert(f"{mon} vai usar Counter Attack: PARE de atacar (Esc)", "danger", 8, key="counter")
        elif "Reflect" in anims:
            self.alert(f"{mon}: Counter Attack ativo, não ataque", "danger", 6, key="counter")
        elif msg:
            self.alert(f"{mon}: {msg}", "warn", 5, key=f"msg:{_key(msg)}")
        for rule in self.rules:
            if rule.get("on") == "msg" and msg and self._is_boss(rule, mon) and re.search(rule["match"], msg, re.I):
                self._fire(rule, now)

    def _aura(self, act: dict, now: float, me_p: str | None) -> None:
        cmd = str(act.get("cmd") or "")
        if not cmd.startswith("aura+"):
            return
        tgt = _ref(act.get("tInf"))
        for aura in act.get("auras") or []:
            if not isinstance(aura, dict):
                continue
            nam = str(aura.get("nam") or "")
            dur = _int(aura.get("dur"), 5) or 5
            if nam.lower() == COUNTER_WORDS and tgt and tgt[0] == "m":
                self.alert(f"{self._mon(tgt[1])['name']}: Counter Attack ativo por {dur}s, não ataque",
                           "danger", dur, key="counter")
            on_me = bool(me_p and tgt and f"{tgt[0]}:{tgt[1]}" == me_p)
            for rule in self.rules:
                if rule.get("on") != "aura" or not re.search(rule["match"], nam, re.I):
                    continue
                who = rule.get("target", "any")
                if who == "self" and not on_me:
                    continue
                if who == "boss" and not (tgt and tgt[0] == "m" and self._is_boss(rule, self._mon(tgt[1])["name"])):
                    continue
                self._fire(rule, now, key=f"aura:{nam}:{now:.0f}")

    @staticmethod
    def _is_boss(rule: dict, mon_name: str) -> bool:
        k = _key(mon_name)
        return any(k and (k == _key(b) or k.startswith(_key(b))) for b in rule.get("bosses") or [])

    def _boss_mon(self, rule: dict) -> dict | None:
        for mon in self.mons.values():
            if self._is_boss(rule, mon["name"]) and not mon.get("dead"):
                return mon
        return None

    def _check_rules(self, now: float) -> None:
        if not self.rules or not self.fight:
            return
        for i, rule in enumerate(self.rules):
            on = rule.get("on")
            if on == "hp":
                mon = self._boss_mon(rule)
                if not mon or not mon.get("hpMax"):
                    continue
                if rule.get("pct") is not None:
                    line = mon["hpMax"] * float(rule["pct"]) / 100
                else:
                    line = float(rule.get("abs") or 0) + float(rule.get("lead") or 0)
                key = f"hp:{i}"
                # Só avisa quando o boss CRUZA a marca: quem entra com a luta no meio não recebe
                # de uma vez os avisos das marcas que já passaram.
                if mon["hp"] > line:
                    self._armed.add(key)
                elif 0 < mon["hp"] and key in self._armed and key not in self._fired:
                    self._fired.add(key)
                    self._fire(rule, now)
            elif on == "timer":
                names = rule.get("monsters") or rule.get("bosses") or []
                started = min((t for n, t in self._boss_seen.items()
                               if any(_key(n).startswith(_key(x)) for x in names)), default=None)
                key = f"timer:{i}"
                if started is not None and now - started >= float(rule.get("after") or 0) and key not in self._fired:
                    self._fired.add(key)
                    self._fire(rule, now)

    def _fire(self, rule: dict, now: float, key: str | None = None) -> None:
        self.alert(rule.get("text") or "Atenção", rule.get("level") or "warn", float(rule.get("sec") or 6),
                   key=key or rule.get("text"))

    def load_rules(self, guide: dict) -> None:
        """Regras "alerts" de cada boss do ultra_guide.json (ver o próprio arquivo para os tipos)."""
        rules = []
        for b in guide.get("bosses") or []:
            for r in b.get("alerts") or []:
                if not isinstance(r, dict) or r.get("on") not in ("msg", "aura", "hp", "timer"):
                    continue
                if r["on"] in ("msg", "aura"):
                    try:
                        re.compile(r.get("match") or "")
                    except re.error:
                        continue
                rules.append({**r, "boss": b.get("name"),
                              "bosses": r.get("bosses") or [x for x in (b.get("boss"), b.get("name")) if x]})
        self.rules = rules

    # ------------------------------------------------------------------ saída
    def active_alerts(self) -> list[dict]:
        now = self.clock()
        return [{**a, "left": round(a["until"] - now, 1)} for a in self.alerts if a["until"] > now]

    def summary(self) -> dict:
        now = self.clock()
        if self.fight and now - self.fight.last > FIGHT_GAP:
            self._end_fight()
        cur = self.fight.summary(now, active=True) if self.fight else None
        fights = self.fights[::-1]
        by_class: dict[str, dict] = {}
        for f in self.fights + ([cur] if cur else []):
            c = by_class.setdefault(f["class"] or "?", {"class": f["class"] or "?", "fights": 0, "sec": 0.0,
                                                          "damage": 0, "maxHit": 0, "deaths": 0})
            c["fights"] += 1
            c["sec"] += f["sec"]
            c["damage"] += f["damage"]
            c["maxHit"] = max(c["maxHit"], f["maxHit"])
            c["deaths"] += f["deaths"]
        classes = [{**c, "sec": round(c["sec"]), "dps": round(c["damage"] / max(1, c["sec"]))}
                   for c in by_class.values() if c["damage"]]
        classes.sort(key=lambda c: -c["dps"])
        party = [{**p, "pct": round(p["hp"] / p["hpMax"] * 100) if p["hpMax"] else None}
                 for p in self.party.values() if now - p["t"] < 60]
        party.sort(key=lambda p: p["name"])
        boss = None
        for rule in self.rules:
            mon = self._boss_mon(rule)
            if mon and mon.get("hpMax"):
                boss = {"name": mon["name"], "ultra": rule["boss"], "hp": mon["hp"], "hpMax": mon["hpMax"],
                        "pct": round(mon["hp"] / mon["hpMax"] * 100, 1)}
                break
        return {"current": cur, "fights": fights[:20], "byClass": classes, "party": party,
                "alerts": self.active_alerts(), "deaths": self.deaths, "map": self.map, "boss": boss,
                "rules": len(self.rules)}

    def session_record(self) -> list[dict]:
        """Lutas fechadas da sessão (para o histórico em disco)."""
        self._end_fight()
        return list(self.fights)
