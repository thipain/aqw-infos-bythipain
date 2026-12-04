"""Consulta à AQW Wiki (aqwwiki.wikidot.com) só por páginas públicas.

- Busca por nome exato: o nome vira o endereço da página (como o "Jump" da wiki).
- Busca por parte do nome: índice local montado a partir das listas públicas
  da wiki (páginas de quests por NPC e de locais).
- Busca por nome de quest: na wiki cada quest é uma aba dentro da página
  "Fulano's Quests". O índice de quests é opcional e montado lendo essas
  páginas uma vez, devagar, com cache em disco.

Tudo fica em cache para não repetir pedidos à wiki.
"""
from __future__ import annotations

import html
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from html.parser import HTMLParser
from pathlib import Path

from .wikidb import WikiStore

BASE = "http://aqwwiki.wikidot.com/"
_UA = {"User-Agent": "aqw-infos-local/0.2"}
PAGE_TTL = 3 * 24 * 3600
PACK_NAME = "wiki-pack.db.xz"
INDEX_TTL = 7 * 24 * 3600
INDEX_PAGES = {"quests": "Quests", "locations": "Local"}
_SKIP = {"sort-by-all-quests", "quests", "locations"}


def slugify(name: str) -> str:
    """Mesmo formato de endereço que a Wikidot usa."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def _norm(text: str) -> str:
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"'s\b", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


# ---------------------------------------------------------------- árvore HTML
class Node:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag: str, attrs: dict | None = None, parent: "Node | None" = None) -> None:
        self.tag, self.attrs, self.children, self.parent = tag, attrs or {}, [], parent

    def cls(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    def find_all(self, pred) -> list["Node"]:
        out = []
        for c in self.children:
            if isinstance(c, Node):
                if pred(c):
                    out.append(c)
                out.extend(c.find_all(pred))
        return out

    def text(self) -> str:
        return "".join(c if isinstance(c, str) else c.text() for c in self.children)


_VOID = {"br", "img", "hr", "input", "meta", "link", "col", "wbr", "source"}


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k: (v or "") for k, v in attrs}, self.cur)
        self.cur.children.append(node)
        if tag not in _VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, {k: (v or "") for k, v in attrs}, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def parse_html(text: str) -> Node:
    b = _TreeBuilder()
    b.feed(text)
    b.close()
    return b.root


def page_content(raw: str) -> tuple[str, Node | None]:
    """Título e a div #page-content de uma página da wiki."""
    root = parse_html(raw)
    title_nodes = root.find_all(lambda n: n.attrs.get("id") == "page-title")
    title = re.sub(r"\s+", " ", title_nodes[0].text()).strip() if title_nodes else ""
    content = root.find_all(lambda n: n.attrs.get("id") == "page-content")
    return title, (content[0] if content else None)


# ---------------------------------------------------------------- limpeza
_KEEP = {"p", "br", "ul", "ol", "li", "strong", "b", "em", "i", "u", "sub", "sup", "hr",
         "table", "thead", "tbody", "tr", "td", "th", "blockquote", "code"}
_DROP = {"script", "style", "iframe", "noscript", "form", "input", "button", "select", "textarea"}
_HEAD = {"h1": "h3", "h2": "h3", "h3": "h4", "h4": "h5", "h5": "h5", "h6": "h5"}


def _wiki_target(href: str) -> tuple[str, str] | None:
    """(slug, âncora) se o link aponta para outra página da wiki."""
    m = re.match(r"^(?:https?://aqwwiki\.wikidot\.com)?/([^#?\s]*)(?:#(.*))?$", href)
    if not m or href.startswith("//"):
        return None
    slug = m.group(1)
    if not slug or "." in slug or "/" in slug:  # arquivos, ações de edição
        return None
    if ":" in slug and slug.split(":", 1)[0] in ("system", "search", "admin", "forum", "nav", "javascript", "dev"):
        return None
    return slug, m.group(2) or ""


class Renderer:
    def __init__(self) -> None:
        self.sections: list[dict] = []  # quests (abas) encontradas

    def render(self, node: Node) -> str:
        return "".join(self._r(c) for c in node.children)

    def _r(self, n) -> str:
        if isinstance(n, str):
            return html.escape(n, quote=False)
        tag, cls = n.tag, n.cls()
        if tag in _DROP or n.attrs.get("id", "").startswith("wad-") or "wd-adunit" in cls:
            return ""
        if tag == "div" and "yui-navset" in cls:
            return self._tabs(n)
        if tag == "div" and ({"collapsible-block-folded", "collapsible-block-unfolded-link"} & cls):
            return ""
        if tag == "a":
            return self._link(n)
        if tag == "img":
            src = n.attrs.get("src", "")
            if not re.match(r"^https?://([\w-]+\.)*(wdfiles\.com|wikidot\.com)/", src):
                return ""
            kind = "wimg"
            if "image-tags" in src:
                kind = "wtag" if "small" in src else "wbadge"
            alt = html.escape(n.attrs.get("alt", ""))
            return f'<img src="{html.escape(src)}" alt="{alt}" loading="lazy" class="{kind}">'
        inner = self.render(n)
        if tag in _HEAD:
            h = _HEAD[tag]
            return f"<{h}>{inner}</{h}>" if inner.strip() else ""
        if tag in ("td", "th"):
            span = "".join(f' {a}="{int(n.attrs[a])}"' for a in ("colspan", "rowspan") if n.attrs.get(a, "").isdigit())
            return f"<{tag}{span}>{inner}</{tag}>"
        if tag in _KEEP:
            return f"<{tag}>" if tag in ("br", "hr") else f"<{tag}>{inner}</{tag}>"
        if tag == "div":
            return f"<div>{inner}</div>" if inner.strip() else ""
        return inner  # span, font, etc.: só o conteúdo

    def _link(self, n: Node) -> str:
        inner = self.render(n)
        name = n.attrs.get("name")
        href = n.attrs.get("href", "")
        if name and not href:
            return f'<span class="wanchor" id="w-{html.escape(name)}"></span>{inner}'
        target = _wiki_target(href)
        if target:
            slug, frag = target
            return (f'<a href="{html.escape(BASE + slug)}" data-wiki="{html.escape(slug)}" '
                    f'data-frag="{html.escape(frag)}">{inner}</a>')
        if href.startswith("#"):
            return f'<a href="#" data-anchor="{html.escape(href[1:])}">{inner}</a>'
        if re.match(r"^https?://", href):
            return f'<a href="{html.escape(href)}" target="_blank" rel="noopener">{inner}</a>'
        return inner

    def _tabs(self, n: Node) -> str:
        navs = n.find_all(lambda x: x.tag == "ul" and "yui-nav" in x.cls())
        titles = [re.sub(r"\s+", " ", li.text()).strip()
                  for li in (navs[0].children if navs else []) if isinstance(li, Node) and li.tag == "li"]
        contents = n.find_all(lambda x: x.tag == "div" and "yui-content" in x.cls())
        bodies = [c for c in (contents[0].children if contents else []) if isinstance(c, Node) and c.tag == "div"]
        out = []
        for i, body in enumerate(bodies):
            title = titles[i] if i < len(titles) else f"Aba {i + 1}"
            idx = len(self.sections)
            self.sections.append({"title": title, "index": idx})
            out.append(f'<section class="wquest" data-q="{idx}"><h3 class="wquest-title">{html.escape(title)}</h3>'
                       f"{self.render(body)}</section>")
        return "".join(out)


def quest_titles(raw: str) -> list[str]:
    """Nomes das quests (abas) de uma página 'Fulano's Quests'."""
    _, content = page_content(raw)
    if content is None:
        return []
    r = Renderer()
    r.render(content)
    return [s["title"] for s in r.sections]


# ---------------------------------------------------------------- cliente
def bundled_packs(cache_dir: Path) -> list[Path]:
    """Pacotes da wiki: o que vem dentro do app e um baixado depois (na pasta do cache)."""
    import sys
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return [base / "wikipack" / PACK_NAME, base / "wiki-pack" / PACK_NAME, cache_dir / PACK_NAME]


class WikiClient:
    def __init__(self, cache_dir: Path) -> None:
        self.dir = cache_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.store = WikiStore(self.dir / "wiki.db")
        self.store.migrate_html_dir(self.dir / "pages")  # cache antigo: um .html por página
        self.refresh_pool = ThreadPoolExecutor(max_workers=1)  # atualiza página velha sem travar quem pediu
        self.refreshing: set[str] = set()
        self.pack_job: dict = {"running": False, "imported": 0, "error": None}
        self.lock = threading.Lock()
        self.titles_lock = threading.Lock()
        self.net = threading.Semaphore(3)  # no máximo 3 pedidos simultâneos à wiki
        self.missing: dict[str, float] = {}  # slugs que deram 404 (memória)
        self.titles: list[dict] = []
        self.quests: dict[str, list[str]] = {}  # slug da página -> nomes das quests
        self.quest_job = {"running": False, "done": 0, "total": 0, "error": None}
        self.events_job: dict = {"running": False, "done": 0, "total": 0, "error": None, "events": []}
        self._load_indexes()
        try:
            self.events_job["events"] = json.loads(self._index_file("eventos").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

    # ---- rede + cache
    def fetch(self, slug: str, ttl: float = PAGE_TTL) -> str | None:
        """HTML da página (só título e conteúdo), ou None se ela não existe.

        Se a cópia guardada passou do prazo, ela é devolvida na hora e atualizada em segundo plano.
        """
        cached = self.store.get(slug)
        if cached is not None:
            raw, fetched = cached
            if time.time() - fetched >= ttl:
                self._refresh_later(slug)
            return raw
        if time.time() - self.missing.get(slug, 0) < 600:
            return None
        return self._download(slug)

    def _download(self, slug: str) -> str | None:
        req = urllib.request.Request(BASE + slug, headers=_UA)
        try:
            with self.net, urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                self.missing[slug] = time.time()
                self.store.put(slug, None)
                return None
            raise
        return self.store.put(slug, raw)

    def _refresh_later(self, slug: str) -> None:
        with self.lock:
            if slug in self.refreshing:
                return
            self.refreshing.add(slug)

        def work():
            try:
                self._download(slug)
            except Exception:
                pass  # sem internet: fica a cópia antiga
            finally:
                with self.lock:
                    self.refreshing.discard(slug)
        self.refresh_pool.submit(work)

    def parsed(self, kind: str, slug: str, ver: int, parse):
        """parse(html) guardado no banco junto da página (refeito se a página ou o parser mudar)."""
        data = self.store.parsed(kind, slug, ver)
        if data is not None:
            return data
        raw = self.fetch(slug)
        if raw is None:
            return None
        data = parse(raw)
        if data is not None:
            self.store.put_parsed(kind, slug, ver, data)
        return data

    def load_packs(self, packs: list[Path]) -> None:
        """Junta ao banco, em segundo plano, o pacote da wiki que vem com o app (só na 1ª vez de cada versão)."""
        packs = [p for p in packs if p.is_file()]
        if not packs:
            return

        def work():
            self.pack_job["running"] = True
            try:
                for p in packs:
                    self.pack_job["imported"] += self.store.import_pack(p)
            except Exception as e:  # pacote corrompido: o app segue baixando da wiki como antes
                self.pack_job["error"] = str(e)
            finally:
                self.pack_job["running"] = False
        threading.Thread(target=work, daemon=True, name="wiki-pack").start()

    # ---- página pronta para a interface
    def page(self, slug: str) -> dict | None:
        slug = slug.strip().strip("/")
        raw = self.fetch(slug)
        if raw is None:
            return None
        title, content = page_content(raw)
        if content is None:
            return None
        r = Renderer()
        body = r.render(content)
        if r.sections and slug not in self.quests:
            with self.lock:
                self.quests[slug] = [s["title"] for s in r.sections]
                self._save_quests()
        return {"slug": slug, "title": title or slug, "url": BASE + slug, "html": body, "quests": r.sections}

    # ---- índices
    def _index_file(self, name: str) -> Path:
        return self.dir / f"{name}.json"

    def _load_indexes(self) -> None:
        try:
            self.titles = json.loads(self._index_file("titulos").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.titles = []
        try:
            self.quests = json.loads(self._index_file("quests").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.quests = {}

    def _save_quests(self) -> None:
        self._index_file("quests").write_text(json.dumps(self.quests, ensure_ascii=False), encoding="utf-8")

    def ensure_titles(self) -> None:
        """Lista de páginas de quests e locais (2 páginas da wiki, renovadas a cada 7 dias)."""
        with self.titles_lock:
            self._ensure_titles()

    def _ensure_titles(self) -> None:
        f = self._index_file("titulos")
        if self.titles and f.exists() and time.time() - f.stat().st_mtime < INDEX_TTL:
            return
        titles: list[dict] = []
        seen: set[str] = set()
        for slug, kind in INDEX_PAGES.items():
            raw = self.fetch(slug, ttl=INDEX_TTL)
            if not raw:
                continue
            _, content = page_content(raw)
            for a in (content.find_all(lambda n: n.tag == "a") if content else []):
                t = _wiki_target(a.attrs.get("href", ""))
                name = re.sub(r"\s+", " ", a.text()).strip()
                if not t or t[1] or not name or len(name) < 2 or t[0] in seen or t[0] in _SKIP:
                    continue
                if kind == "Quests" and "quest" not in t[0]:
                    continue
                seen.add(t[0])
                titles.append({"slug": t[0], "title": name, "kind": kind})
        if titles:
            self.titles = titles
            f.write_text(json.dumps(titles, ensure_ascii=False), encoding="utf-8")

    def quest_givers(self) -> list[str]:
        return [t["slug"] for t in self.titles if t["kind"] == "Quests"]

    def index_status(self) -> dict:
        givers = self.quest_givers()
        return {
            "titles": len(self.titles),
            "questPages": len(givers),
            "questPagesIndexed": sum(1 for g in givers if g in self.quests),
            "quests": sum(len(v) for v in self.quests.values()),
            "job": dict(self.quest_job),
            "pages": self.store.count(),
            "pack": dict(self.pack_job),
        }

    def build_quest_index(self) -> None:
        """Lê cada página 'Fulano's Quests' (uma vez) para saber o nome de todas as quests."""
        with self.lock:
            if self.quest_job["running"]:
                return
            self.quest_job.update(running=True, done=0, total=0, error=None)

        def work():
            try:
                self.ensure_titles()
                todo = [g for g in self.quest_givers() if g not in self.quests]
                self.quest_job["total"] = len(todo)

                def one(slug):
                    try:
                        raw = self.fetch(slug, ttl=INDEX_TTL)
                        names = quest_titles(raw) if raw else []
                        with self.lock:
                            self.quests[slug] = names
                    except Exception:
                        pass
                    finally:
                        self.quest_job["done"] += 1
                        if self.quest_job["done"] % 25 == 0:
                            with self.lock:
                                self._save_quests()
                        time.sleep(0.2)

                with ThreadPoolExecutor(max_workers=3) as pool:
                    list(pool.map(one, todo))
                with self.lock:
                    self._save_quests()
            except Exception as e:
                self.quest_job["error"] = str(e)
            finally:
                self.quest_job["running"] = False

        threading.Thread(target=work, daemon=True).start()

    # ---- busca
    def search(self, q: str, exact: bool = False, limit: int = 30) -> list[dict]:
        q = q.strip()
        nq = _norm(q)
        if not nq:
            return []
        try:
            self.ensure_titles()
        except Exception:
            pass
        title_by_slug = {t["slug"]: t["title"] for t in self.titles}
        cands: list[dict] = [dict(t) for t in self.titles]
        with self.lock:
            quests = dict(self.quests)
        for slug, names in quests.items():
            for i, name in enumerate(names):
                cands.append({"slug": slug, "title": name, "kind": "Quest", "quest": i,
                              "from": title_by_slug.get(slug) or slug.replace("-", " ").title()})

        tokens = nq.split()
        scored = []
        for c in cands:
            nt = _norm(c["title"])
            if nt == nq:
                s = 100.0
            elif nt.startswith(nq):
                s = 85 - min(len(nt) - len(nq), 30) * 0.3
            elif f" {nq}" in f" {nt}":
                s = 70 - min(len(nt) - len(nq), 40) * 0.2
            elif all(t in nt for t in tokens):
                s = 55.0
            else:
                r = SequenceMatcher(None, nq, nt).ratio()
                if r < 0.72:
                    continue
                s = r * 50
            if c["kind"] == "Quest":
                s += 3  # quem procura pelo nome geralmente quer a quest
            scored.append((s, c))
        scored.sort(key=lambda x: (-x[0], x[1]["title"]))
        results = [c for _, c in scored[:limit]]

        if exact:
            slug = slugify(q)
            if slug and not any(r["slug"] == slug and "quest" not in r for r in results):
                try:
                    p = self.fetch(slug)
                except Exception:
                    p = None
                if p:
                    title, _ = page_content(p)
                    results.insert(0, {"slug": slug, "title": title or q, "kind": "Página"})
        return results

    # ---- badges (todas as conquistas que existem, por categoria)
    def badge_catalog(self) -> list[dict]:
        out: list[dict] = []
        for slug, cat in BADGE_PAGES.items():
            raw = self.fetch(slug, ttl=INDEX_TTL)
            if not raw:
                continue
            _, content = page_content(raw)
            for col in (content.find_all(lambda n: "column" in n.cls()) if content else []):
                strong = col.find_all(lambda n: n.tag == "strong")
                links = col.find_all(lambda n: n.tag == "a")
                imgs = col.find_all(lambda n: n.tag == "img")
                if not strong:
                    continue
                title = re.sub(r"\s+", " ", strong[0].text()).strip()
                desc = re.sub(r"\s+", " ", col.text()).strip()
                desc = desc[len(title):].strip() if desc.startswith(title) else desc
                target = _wiki_target(links[0].attrs.get("href", "")) if links else None
                out.append({"title": title, "desc": desc, "category": cat,
                            "slug": target[0] if target else None,
                            "image": imgs[0].attrs.get("src") if imgs else None})
        return out

    def badge_howto(self, slug: str) -> dict | None:
        """Requisitos e notas da página da conquista (charpage:N) na wiki."""
        raw = self.fetch(slug, ttl=INDEX_TTL)
        if not raw:
            return None
        _, content = page_content(raw)
        text = content.text() if content else ""
        text = re.split(r"\n\s*(?:Add a new badge|Update Tags)", text)[0]

        def section(label: str, until: str) -> str:
            m = re.search(rf"(?:{label})\s*:\s*(.*?)(?=\n\s*(?:{until})\s*:|\Z)", text, re.S | re.I)
            lines = [re.sub(r"\s+", " ", ln).strip() for ln in (m.group(1).splitlines() if m else [])]
            return "\n".join(ln for ln in lines if ln)

        notes = section("Note\\(s\\)|Notes?", "Requirements?|Description")
        notes = re.split(r"Also see (?:the )?Book of Lore", notes, flags=re.I)[0].strip()  # lista de outras badges
        if re.fullmatch(r"(?:n\s*/\s*a|none)\.?", notes, re.I):
            notes = ""
        return {"slug": slug,
                "requirements": section("Requirements?", "Note\\(s\\)|Notes?|Description"),
                "notes": notes}

    # ---- eventos sazonais (mês de cada um)
    def events_status(self) -> dict:
        return dict(self.events_job)

    def build_events(self) -> None:
        with self.lock:
            if self.events_job.get("running"):
                return
            self.events_job = {"running": True, "done": 0, "total": 0, "error": None,
                               "events": self.events_job.get("events", [])}

        def work():
            try:
                raw = self.fetch("events", ttl=INDEX_TTL)
                _, content = page_content(raw or "")
                slugs: list[tuple[str, str]] = []
                for a in (content.find_all(lambda n: n.tag == "a") if content else []):
                    t = _wiki_target(a.attrs.get("href", ""))
                    name = re.sub(r"\s+", " ", a.text()).strip()
                    if t and not t[1] and name and name != "Back to Top" and len(name) > 1 and t[0] not in [s for s, _ in slugs]:
                        slugs.append((t[0], name))
                self.events_job["total"] = len(slugs)

                def one(item):
                    slug, name = item
                    try:
                        fields = page_fields(self.fetch(slug, ttl=30 * 24 * 3600) or "")
                        date = fields.get("Date", {}).get("text", "")
                        occasion = fields.get("Occasion", {}).get("text", "")
                        return {"slug": slug, "name": name, "date": date, "occasion": occasion,
                                "months": months_in(date)}
                    except Exception:
                        return None
                    finally:
                        self.events_job["done"] += 1

                with ThreadPoolExecutor(max_workers=3) as pool:
                    events = [e for e in pool.map(one, slugs) if e]
                self.events_job["events"] = events
                self._index_file("eventos").write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
            except Exception as e:
                self.events_job["error"] = str(e)
            finally:
                self.events_job["running"] = False

        threading.Thread(target=work, daemon=True).start()


BADGE_PAGES = {
    "legendary-badges": "Legendary", "epic-hero-badges": "Epic Hero", "battle-badges": "Battle",
    "support-badges": "Support", "exclusive-badges": "Exclusive",
    "artix-entertainment-badges": "Artix Entertainment", "heromart-badges-cp": "HeroMart",
}
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]


def months_in(text: str) -> list[int]:
    low = text.lower()
    return [i + 1 for i, m in enumerate(MONTHS) if re.search(rf"\b{m}\b", low)]


# ---------------------------------------------------------------- campos de uma página
def _label_of(n: Node) -> str | None:
    if n.tag in ("strong", "b"):
        t = re.sub(r"\s+", " ", n.text()).strip()
        if t.endswith(":") and 1 < len(t) < 60:
            return t[:-1].strip()
    return None


def page_fields(raw: str) -> dict[str, dict]:
    """Campos 'Rótulo:' de uma página (Locations, Price, Rarity, Notes...).

    Cada campo vira {"text": texto na mesma linha, "lists": [<ul> que vem logo depois]}.
    """
    _, content = page_content(raw) if raw else ("", None)
    return node_fields(content)


def node_fields(content: Node | None) -> dict[str, dict]:
    fields: dict[str, dict] = {}
    current: list[str | None] = [None]

    def walk(node: Node) -> None:
        for c in node.children:
            if isinstance(c, str):
                if current[0]:
                    fields[current[0]]["text"] += c
                    fields[current[0]]["inline"].append(c)
                continue
            label = _label_of(c)
            if label:
                current[0] = label
                fields.setdefault(label, {"text": "", "lists": [], "inline": []})
            elif c.tag == "br":
                if current[0]:
                    fields[current[0]]["text"] += "\n"
                    fields[current[0]]["inline"].append("\n")
            elif c.tag in ("a", "span", "em", "i", "img") and current[0]:
                fields[current[0]]["text"] += c.text()
                fields[current[0]]["inline"].append(c)
            elif c.tag in ("ul", "ol"):
                if current[0]:
                    fields[current[0]]["lists"].append(c)
            elif c.tag in ("div", "section") and "yui-navset" in c.cls():
                current[0] = None  # abas de quests: não são campos do item
            elif c.tag in ("h1", "h2", "h3"):
                current[0] = None
            else:
                walk(c)

    if content is not None:
        walk(content)
    for f in fields.values():
        f["text"] = re.sub(r"[ \t]+", " ", f["text"].split("\n")[0]).strip()
        first: list = []
        for part in f["inline"]:
            if part == "\n":
                if any(isinstance(p, Node) or p.strip() for p in first):
                    break
                continue
            first.append(part)
        holder = Node("span")
        holder.children = first
        f["html"] = Renderer().render(holder).strip()
    return fields


def quest_tabs(raw: str) -> list[tuple[str, Node]]:
    """Todas as abas (nome, corpo) de uma página 'Fulano's Quests', na ordem da página."""
    _, content = page_content(raw)
    if content is None:
        return []
    out: list[tuple[str, Node]] = []
    for nav in content.find_all(lambda n: n.tag == "div" and "yui-navset" in n.cls()):
        uls = nav.find_all(lambda x: x.tag == "ul" and "yui-nav" in x.cls())
        titles = [re.sub(r"\s+", " ", li.text()).strip()
                  for li in (uls[0].children if uls else []) if isinstance(li, Node) and li.tag == "li"]
        boxes = nav.find_all(lambda x: x.tag == "div" and "yui-content" in x.cls())
        bodies = [c for c in (boxes[0].children if boxes else []) if isinstance(c, Node) and c.tag == "div"]
        out += list(zip(titles, bodies))
    return out


def quest_tab(raw: str, quest_name: str) -> Node | None:
    """Corpo da aba de uma quest (pelo nome) numa página 'Fulano's Quests'."""
    want = _norm(quest_name)
    return next((body for t, body in quest_tabs(raw) if _norm(t) == want), None)
