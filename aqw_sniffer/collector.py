"""Junta os itens que chegam nas mensagens do servidor e salva em disco."""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .analysis import slot_of
from .combat import CombatTracker
from .farm import FarmTracker
from .protocol import Message, is_sensitive

# Dados pessoais que chegam no login e nunca vão para o log de debug.
_PRIVATE_RE = re.compile(r'("(?:strEmail|strIP|sEmail|strPassword|strToken)"\s*:\s*)"[^"]*"')
# Campos do personagem que valem guardar (nada de conta/e-mail/IP).
PLAYER_FIELDS = {
    "intLevel": "level", "intExp": "exp", "intExpToLevel": "expToLevel", "intGold": "gold",
    "intCoins": "coins", "iBagSlots": "bagSlots", "iBankSlots": "bankSlots",
    "iHouseSlots": "houseSlots", "iUpgDays": "upgDays", "intDaysPlayed": "daysPlayed",
}


def redact(raw: str) -> str:
    return _PRIVATE_RE.sub(lambda m: m.group(1) + '"<omitido>"', raw)

SECTIONS = ("inventory", "bank", "house")
SECTION_LABELS = {"inventory": "Inventário", "bank": "Banco", "house": "Casa"}


# Mensagens com itens que não são inventário (drops no chão, ganho de quantidade).
IGNORED_CMDS = {"dropItem", "addItems", "getDrop", "equipItem", "unequipItem"}
# Itens que saem do inventário ou trocam de lugar enquanto você joga.
REMOVE_CMDS = {"sellItem", "removeItem"}
MOVE_CMDS = {"bankFromInv": ("inventory", "bank"), "bankToInv": ("bank", "inventory")}


def _as_item_list(value: Any) -> list[dict] | None:
    """Itens chegam como lista [{...}] ou como dict {"ItemID": {...}}."""
    if isinstance(value, dict):
        value = list(value.values())
    if (
        isinstance(value, list)
        and value
        and isinstance(value[0], dict)
        and "ItemID" in value[0]
        and "sName" in value[0]
    ):
        return value
    return None


def _section_for(cmd: str | None, key: str) -> str:
    c = (cmd or "").lower()
    k = key.lower()
    if k.startswith("h") and "item" in k or "house" in c or "house" in k:
        return "house"
    if "bank" in c or "bank" in k:
        return "bank"
    if "inventory" in c or k == "items":
        return "inventory"
    return f"other:{cmd}:{key}"


class Collector:
    def __init__(self, out_dir: Path, on_event: Callable[[str], None] = print) -> None:
        self.out_dir = out_dir
        self.on_event = on_event
        self.character: str | None = None
        self.sections: dict[str, dict[int, dict]] = {}
        self.defs: dict[int, dict] = {}  # fichas de itens que não estão com você (loja, recompensa)
        self.cmds_seen: Counter[str] = Counter()
        self.factions: list[dict] = []
        self.player: dict[str, Any] = {}
        self.uid: int | None = None
        self.equipped: dict[str, dict] = {}  # espaço (Weapon, Armor, Cape...) -> item equipado agora
        self.farm = FarmTracker(self.item_def, self.faction_name)
        self.farm.on_rep = self._add_rep
        self.farm.on_exp = self._add_exp
        self.farm.on_level = self._level_up
        self.combat = CombatTracker(lambda: (self.uid, self.character), lambda: self.farm.current_class)
        self.started_at = datetime.now()
        self._debug_file = None

    # ---------- debug ----------
    def enable_debug_log(self) -> Path:
        path = self.out_dir / f"debug_{self.started_at:%Y%m%d_%H%M%S}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        self._debug_file = path.open("a", encoding="utf-8")
        return path

    def _debug(self, msg: Message) -> None:
        if not self._debug_file:
            return
        # Login (token/senha) nunca é gravado; o resto vai inteiro, com horário.
        entry = {
            "ts": datetime.now().strftime("%H:%M:%S.%f")[:-3],
            "dir": msg.direction, "kind": msg.kind, "cmd": msg.cmd, "z": msg.compressed,
        }
        if not is_sensitive(msg):
            entry["raw"] = redact(msg.raw)
        self._debug_file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._debug_file.flush()

    # ---------- processamento ----------
    def handle(self, msg: Message) -> None:
        self.cmds_seen[f"{msg.direction}:{msg.cmd}"] += 1
        self._debug(msg)
        if msg.direction != "in":
            if msg.cmd == "gar" and msg.kind == "xt" and isinstance(msg.data, list):
                try:
                    self.combat.attack(msg.data)  # seu pedido de ataque: começa/estende a luta
                except Exception:
                    pass
            return
        self._detect_character(msg)
        if msg.kind != "json" or not isinstance(msg.data, dict):
            return
        o = (msg.data.get("b") or {}).get("o")
        if not isinstance(o, dict):
            return
        try:
            self.farm.handle(msg.cmd, o)
        except Exception:
            pass  # o painel de farm nunca derruba a captura
        try:
            self.combat.handle(msg.cmd, o)
        except Exception:
            pass  # nem o medidor de dano
        if msg.cmd in ("equipItem", "unequipItem"):
            self._equip(msg.cmd, o)
        if msg.cmd in REMOVE_CMDS or msg.cmd in MOVE_CMDS or msg.cmd == "bankSwapInv":
            self._inventory_change(msg.cmd, o)
            return
        self._read_profile(msg.cmd, o)
        if msg.cmd in IGNORED_CMDS:
            return
        for key, value in o.items():
            items = _as_item_list(value)
            if items:
                self._add_items(_section_for(msg.cmd, key), items, msg.cmd)

    def _read_profile(self, cmd: str | None, o: dict) -> None:
        if isinstance(o.get("factions"), list):
            self.factions = [
                {"id": f.get("FactionID"), "name": f.get("sName"), "rep": int(f.get("iRep") or 0)}
                for f in o["factions"] if isinstance(f, dict)
            ]
            self.on_event(f"Reputação: {len(self.factions)} facções")
        if cmd == "initUserData" and isinstance(o.get("data"), dict):
            d = o["data"]
            if "iBagSlots" not in d:
                return  # dados públicos de outro jogador no mapa
            self.player = {v: d[k] for k, v in PLAYER_FIELDS.items() if k in d}

    # ---------- perfil ao vivo (o que muda enquanto você joga) ----------
    def faction_name(self, fid: int) -> str | None:
        return next((f["name"] for f in self.factions if f.get("id") is not None and int(f["id"]) == fid), None)

    def _add_rep(self, fid: int, amount: int) -> None:
        for f in self.factions:
            if f.get("id") is not None and int(f["id"]) == fid:
                f["rep"] = int(f.get("rep") or 0) + amount
                return

    def _add_exp(self, amount: int) -> None:
        if "exp" in self.player:
            self.player["exp"] = int(self.player.get("exp") or 0) + amount

    def _level_up(self, o: dict) -> None:
        if o.get("intLevel") is not None:
            self.player["level"] = int(o["intLevel"])
        if o.get("intExpToLevel") is not None:
            self.player["expToLevel"] = int(o["intExpToLevel"])
        self.player["exp"] = int(o.get("intExp") or 0)

    def _equip(self, cmd: str, o: dict) -> None:
        """equipItem/unequipItem chegam de todo mundo no mapa: só o nosso uid conta."""
        if self.uid is None or str(o.get("uid")) != str(self.uid):
            return
        item_id = o.get("ItemID")
        if cmd == "unequipItem":
            for k, v in list(self.equipped.items()):
                if v.get("ItemID") == item_id:
                    self.equipped[k] = {}
            return
        base = self.item_def(item_id) or {}
        stype = o.get("sType") or base.get("sType") or ""
        slot = slot_of({"type": stype})
        if slot:
            self.equipped[slot] = {"ItemID": item_id, "sName": base.get("sName") or f"Item {item_id}",
                                   "sType": stype,
                                   "sMeta": o.get("sMeta") if o.get("sMeta") is not None else base.get("sMeta")}

    def equipped_now(self) -> dict[str, dict]:
        """O que está equipado: o que o jogo mandou ao trocar ou, antes disso, o bEquip do login."""
        out: dict[str, dict] = {}
        for it in self.sections.get("inventory", {}).values():
            if it.get("bEquip"):
                slot = slot_of({"type": it.get("sType") or ""})
                if slot:
                    out[slot] = it
        out.update(self.equipped)
        return {k: v for k, v in out.items() if v}

    def item_def(self, item_id: int) -> dict | None:
        for bucket in self.sections.values():
            for it in bucket.values():
                if it.get("ItemID") == item_id:
                    return it
        return self.defs.get(item_id)

    # ---------- vender, descartar, banco ----------
    def _find(self, section: str, o: dict) -> tuple[object, dict] | None:
        bucket = self.sections.get(section, {})
        cid = o.get("CharItemID")
        if cid is not None:
            for k, it in bucket.items():
                if str(it.get("CharItemID")) == str(cid):
                    return k, it
        iid = o.get("ItemID")
        if iid is not None:
            for k, it in bucket.items():
                if str(it.get("ItemID")) == str(iid):
                    return k, it
        return None

    def _inventory_change(self, cmd: str, o: dict) -> None:
        """Tira da lista o que foi vendido/descartado e move o que foi para o banco (ou voltou dele)."""
        if o.get("bitSuccess") in (0, "0", False) or o.get("bSuccess") in (0, "0", False):
            return
        if cmd in REMOVE_CMDS:
            hit = self._find("inventory", o)
            if not hit:
                return
            key, it = hit
            qty, stack = int(it.get("iQty") or 0), int(it.get("iStk") or 1)
            take = o.get("iQty")
            if stack > 1 and take is not None and 0 < int(take) < qty:
                it["iQty"] = qty - int(take)
            else:
                del self.sections["inventory"][key]
            self.on_event(f"Inventário: saiu {it.get('sName')} ({'vendido' if cmd == 'sellItem' else 'descartado'})")
        elif cmd in MOVE_CMDS:
            src, dst = MOVE_CMDS[cmd]
            self._move(src, dst, o)
        else:  # bankSwapInv: um vai para o banco e outro volta
            self._move("inventory", "bank", o.get("invItem") if isinstance(o.get("invItem"), dict) else
                       {"CharItemID": o.get("invItemID"), "ItemID": o.get("invItemID")})
            self._move("bank", "inventory", o.get("bankItem") if isinstance(o.get("bankItem"), dict) else
                       {"CharItemID": o.get("bankItemID"), "ItemID": o.get("bankItemID")})
        self.save()

    def _move(self, src: str, dst: str, o: dict) -> None:
        hit = self._find(src, o)
        if not hit:
            return
        key, it = hit
        del self.sections[src][key]
        self.sections.setdefault(dst, {})[key] = it
        self.on_event(f"{it.get('sName')}: {SECTION_LABELS[src]} -> {SECTION_LABELS[dst]}")

    def inventory_qty(self, item_id: int) -> int | None:
        for it in self.sections.get("inventory", {}).values():
            if it.get("ItemID") == item_id:
                return int(it.get("iQty") or 0)
        return None

    def _detect_character(self, msg: Message) -> None:
        if self.character:
            return
        # %xt%loginResponse%-1%true%<id>%<nome>%...
        if msg.kind == "xt" and msg.cmd == "loginResponse" and isinstance(msg.data, list):
            parts = msg.data
            if len(parts) > 5 and parts[3].lower() == "true":
                if str(parts[4]).isdigit():
                    self.uid = int(parts[4])
                self._set_character(parts[5])
        elif msg.kind == "xml" and msg.cmd == "logOK":
            m = re.search(r"\bn=['\"]([^'\"]+)['\"]", msg.raw)
            if m:
                self._set_character(m.group(1))

    def _set_character(self, name: str) -> None:
        self.character = name
        self.on_event(f"Personagem detectado: {name}")

    def _add_items(self, section: str, items: list[dict], cmd: str | None) -> None:
        if section == "inventory":
            # Sem CharItemID é só a ficha do item (loja, recompensa), não algo que você tem.
            for it in items:
                if it.get("CharItemID") is None and it.get("ItemID") is not None:
                    self.defs[it["ItemID"]] = it
            items = [it for it in items if it.get("CharItemID") is not None]
            if not items:
                return
        bucket = self.sections.setdefault(section, {})
        before = len(bucket)
        for it in items:
            key = it.get("CharItemID") or it.get("ItemID")
            if key is not None:
                bucket[key] = it
        added = len(bucket) - before
        label = SECTION_LABELS.get(section, section)
        self.on_event(f"{label}: +{added} itens (total {len(bucket)}) via '{cmd}'")
        self.save()

    # ---------- saída ----------
    def status(self) -> dict[str, int]:
        return {s: len(self.sections.get(s, {})) for s in SECTIONS}

    def save(self) -> Path:
        name = re.sub(r"[^\w\-]", "_", self.character or "desconhecido")
        path = self.out_dir / name / f"captura_{self.started_at:%Y%m%d_%H%M%S}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "character": self.character,
            "captured_at": self.started_at.isoformat(timespec="seconds"),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "counts": {s: len(v) for s, v in self.sections.items()},
            "player": self.player,
            "factions": self.factions,
            "sections": {s: list(v.values()) for s, v in self.sections.items()},
            "cmds_seen": dict(self.cmds_seen),
        }
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
        return path

    def close(self) -> None:
        if self._debug_file:
            self._debug_file.close()
            self._debug_file = None
