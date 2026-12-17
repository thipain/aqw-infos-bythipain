"""Badges (conquistas) públicas do personagem, pelo CharPage oficial."""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

CHARPAGE = "https://account.aq.com/CharPage?id={name}"
BADGES = "https://account.aq.com/CharPage/Badges?ccid={ccid}"
BADGE_IMG = "https://game.aq.com/game/gamefiles/badges/{file}"
CATEGORY_ORDER = ["Legendary", "Epic Hero", "Battle", "Support", "Exclusive",
                  "Artix Entertainment", "HeroMart", "Hidden"]
_UA = {"User-Agent": "aqw-infos-local/0.1"}


def _get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=_UA), timeout=20) as r:
        return r.read()


def _cache_path(out_dir: Path, character: str) -> Path:
    return out_dir / re.sub(r"[^\w\-]", "_", character) / "badges.json"


CHARPAGE_TTL = 10 * 60
# Peças do visual que o CharPage desenha (nome do campo nas flashvars -> rótulo).
SET_FIELDS = [("strClassName", "Classe"), ("strCustArmorName", "Armadura"), ("strCustHelmName", "Elmo"),
              ("strCustWeaponName", "Arma"), ("strCustCapeName", "Capa"), ("strPetName", "Pet"),
              ("strMiscName", "Ground")]


def charpage_cache(character: str, out_dir: Path) -> dict | None:
    """O que já foi buscado do CharPage (sem rede), ou None."""
    try:
        return json.loads(_cache_path(out_dir, character).with_name("charpage.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def charpage_image(character: str, out_dir: Path) -> Path:
    return _cache_path(out_dir, character).with_name("charpage.jpg")


def fetch_charpage(character: str, out_dir: Path, force: bool = False) -> dict:
    """Visual do personagem (o mesmo SWF que o CharPage roda no Ruffle) e o set equipado."""
    cache = _cache_path(out_dir, character).with_name("charpage.json")
    old = charpage_cache(character, out_dir)
    if old and "key" in old and not force and time.time() - old.get("ts", 0) < CHARPAGE_TTL:
        return old

    page = _get(CHARPAGE.format(name=urllib.parse.quote(character))).decode("utf-8", "replace")
    movie = re.search(r'<param\s+name="movie"\s+value="([^"]+)"', page, re.I)
    fv = re.search(r'<param\s+name="FlashVars"\s+value="([^"]*)"', page, re.I)
    if not movie or not fv:
        raise LookupError(f"Personagem '{character}' não encontrado no CharPage")
    flashvars = html.unescape(fv.group(1))
    if not movie.group(1).startswith("https://game.aq.com/"):
        raise LookupError("CharPage com formato inesperado")
    fields = dict(urllib.parse.parse_qsl(flashvars.lstrip("&"), keep_blank_values=True))
    data = {
        "character": character, "ts": time.time(),
        "swf": html.unescape(movie.group(1)), "flashvars": flashvars,
        "level": fields.get("level"), "guild": fields.get("guild") or None,
        "faction": fields.get("strFaction") or None,
        "set": [{"slot": label, "name": fields[k]} for k, label in SET_FIELDS if fields.get(k)],
        # Muda quando o visual muda: a imagem salva só vale para o mesmo visual.
        "key": hashlib.sha1(flashvars.encode("utf-8")).hexdigest()[:16],
        "imageKey": (old or {}).get("imageKey"),
    }
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


BADGES_TTL = 60 * 60  # badge nova no jogo aparece no máximo 1h depois, sem precisar clicar em Atualizar


def _image_file(url: str | None) -> str:
    return (url or "").rsplit("/", 1)[-1].lower()


def missing_badges(mine: list[dict], catalog: list[dict]) -> list[dict]:
    """Conquistas da wiki que o personagem não tem.

    O nome nem sempre é igual nos dois lados (CharPage "Ctrl Alt Delete" x wiki "Ctrl+Alt+Del",
    "Very Important Player" x "V I P"), mas a imagem é a mesma: confere pelo nome OU pela imagem.
    """
    from .planner import norm_name
    names = {norm_name(b.get("title") or "") for b in mine}
    images = {_image_file(b.get("image")) for b in mine} - {""}
    return [b for b in catalog
            if norm_name(b.get("title") or "") not in names and _image_file(b.get("image")) not in images]


def fetch_badges(character: str, out_dir: Path, force: bool = False) -> dict:
    cache = _cache_path(out_dir, character)
    if cache.exists() and not force and time.time() - cache.stat().st_mtime < BADGES_TTL:
        return json.loads(cache.read_text(encoding="utf-8"))

    try:
        page = _get(CHARPAGE.format(name=urllib.parse.quote(character))).decode("utf-8", "replace")
        m = re.search(r"ccid\s*=\s*(\d+)", page)
        if not m:
            raise LookupError(f"Personagem '{character}' não encontrado no CharPage")
        raw = json.loads(_get(BADGES.format(ccid=m.group(1))))
    except OSError:
        if cache.exists() and not force:  # sem internet: fica com a lista que já tinha
            return json.loads(cache.read_text(encoding="utf-8"))
        raise

    badges = [
        {
            "id": b.get("badgeID"),
            "title": b.get("sTitle"),
            "desc": b.get("sDesc"),
            "category": b.get("sCategory") or "Outros",
            "image": BADGE_IMG.format(file=b.get("sFileName", "")),
        }
        for b in raw
    ]
    order = {c: i for i, c in enumerate(CATEGORY_ORDER)}
    badges.sort(key=lambda b: (order.get(b["category"], 99), b["title"] or ""))
    by_cat: dict[str, int] = {}
    for b in badges:
        by_cat[b["category"]] = by_cat.get(b["category"], 0) + 1

    data = {
        "character": character,
        "ccid": int(m.group(1)),
        "fetchedAt": datetime.now().isoformat(timespec="seconds"),
        "total": len(badges),
        "byCategory": by_cat,
        "badges": badges,
    }
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data
