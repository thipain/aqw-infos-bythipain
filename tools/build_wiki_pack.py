"""Monta o pacote da wiki (wiki-pack.db.xz) que vai junto com o app.

Assim quem instala o app já tem as páginas da AQW Wiki guardadas e o planejador/busca não
precisam baixar nada na primeira vez.

Etapas (o trabalho é salvo no banco de trabalho a cada página, então dá para parar com Ctrl+C
e rodar de novo que ele continua de onde parou):
  1. lista as páginas pelas tags da wiki (padrão: quests, itens de quest/merge, recompensas e classes;
     --tags all = a wiki inteira, ~103 mil páginas, pela system:list-all-pages);
  2. baixa cada página devagar (padrão: 1 pedido por segundo) e guarda só título + conteúdo;
  3. --pack: gera o arquivo final comprimido (o banco inteiro em .xz, ~17x menor).

Exemplos (PowerShell, na pasta sniffer):
  .\\.venv\\Scripts\\python tools\\build_wiki_pack.py --tags class --max-pages 20 --pack   # teste pequeno
  .\\.venv\\Scripts\\python tools\\build_wiki_pack.py --seed "$env:USERPROFILE\\Documents\\AQW Infos\\wiki-cache\\wiki.db"
  .\\.venv\\Scripts\\python tools\\build_wiki_pack.py --pack
"""
from __future__ import annotations

import argparse
import lzma
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aqw_sniffer.wiki import BASE, _wiki_target  # noqa: E402
from aqw_sniffer.wikidb import split_page  # noqa: E402

UA = {"User-Agent": "aqw-infos-pack/0.1"}
LIST = "system:list-all-pages/p/{n}"
TAG = "system:page-tags/tag/{tag}"
# Páginas que o planejador e a busca abrem: quests, itens de quest/merge, recompensas e classes.
# (Monstros, mapas, lojas e drops avulsos ficam de fora: são baixados na hora, se alguém abrir.)
DEFAULT_TAGS = ("quest,questgiver,questitem,questreward,mergeitem,mergereward,itemreq,class,daily,mergeshop,"
                "disambiguation")  # disambiguation: "Verus DoomKnight" -> página que aponta para a classe
SKIP = re.compile(r"^(?:system|admin|nav|search|forum|dev|template|css|component|include|private|"
                  r"user|profile|_)[:_]", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (slug TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', body TEXT, fetched REAL NOT NULL);
CREATE TABLE IF NOT EXISTS queue (slug TEXT PRIMARY KEY, tries INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS lists (n INTEGER PRIMARY KEY, total INTEGER);
CREATE TABLE IF NOT EXISTS tags (tag TEXT PRIMARY KEY, pages INTEGER);
"""


class Crawler:
    def __init__(self, work: Path, delay: float, workers: int) -> None:
        self.db = sqlite3.connect(str(work), check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()
        self.delay = delay
        self.workers = workers
        self.next_at = 0.0

    def get(self, slug: str) -> str | None:
        """Baixa respeitando o intervalo entre pedidos (somado entre todas as threads)."""
        with self.lock:
            wait = self.next_at - time.time()
            self.next_at = max(self.next_at, time.time()) + self.delay
        if wait > 0:
            time.sleep(wait)
        for attempt in range(4):
            try:
                req = urllib.request.Request(BASE + slug, headers=UA)
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                if e.code not in (429, 500, 502, 503, 504):
                    raise
            except OSError:
                pass
            time.sleep(10 * (attempt + 1))  # servidor ocupado: espera mais a cada tentativa
        raise OSError(f"falhou: {slug}")

    # ---- 1. lista
    def list_pages(self, limit: int | None) -> None:
        done = {n for (n,) in self.db.execute("SELECT n FROM lists")}
        total = self.db.execute("SELECT MAX(total) FROM lists").fetchone()[0]
        n = 1
        while True:
            if limit and n > limit:
                break
            if total and n > total:
                break
            if n not in done:
                raw = self.get(LIST.format(n=n)) or ""
                m = re.search(r"page\s+\d+\s+of\s+(\d+)", raw)
                total = int(m.group(1)) if m else (total or n)
                parts = split_page(raw)
                slugs = []
                for href in re.findall(r'href="([^"]+)"', parts[1] if parts else ""):
                    t = _wiki_target(href)
                    if t and not t[1] and not SKIP.match(t[0]):
                        slugs.append(t[0])
                with self.lock:
                    self.db.execute("BEGIN")
                    self.db.executemany("INSERT OR IGNORE INTO queue(slug) VALUES (?)", [(s,) for s in slugs])
                    self.db.execute("INSERT OR REPLACE INTO lists(n, total) VALUES (?,?)", (n, total))
                    self.db.execute("COMMIT")
                print(f"lista {n}/{total}: +{len(slugs)} páginas", flush=True)
            n += 1

    def list_tags(self, tags: list[str]) -> None:
        """Alternativa à lista completa: só as páginas com estas tags da wiki."""
        done = {t for (t,) in self.db.execute("SELECT tag FROM tags")}
        for tag in tags:
            if tag in done:
                continue
            raw = self.get(TAG.format(tag=tag)) or ""
            parts = split_page(raw)
            body = parts[1] if parts else ""
            box = body[body.find('id="tagged-pages-list"'):] if "tagged-pages-list" in body else body
            slugs = sorted({t[0] for h in re.findall(r'href="([^"]+)"', box)
                            if (t := _wiki_target(h)) and not t[1] and not SKIP.match(t[0])})
            with self.lock:
                self.db.execute("BEGIN")
                self.db.executemany("INSERT OR IGNORE INTO queue(slug) VALUES (?)", [(x,) for x in slugs])
                self.db.execute("INSERT OR REPLACE INTO tags(tag, pages) VALUES (?,?)", (tag, len(slugs)))
                self.db.execute("COMMIT")
            print(f"tag {tag}: {len(slugs)} páginas", flush=True)
        total = self.db.execute("SELECT COUNT(*) FROM queue").fetchone()[0]
        print(f"fila: {total} páginas diferentes", flush=True)

    # ---- 2. páginas
    def seed(self, wiki_db: Path) -> None:
        """Aproveita páginas que já estão no cache do app (wiki.db), sem baixar de novo."""
        src = sqlite3.connect(str(wiki_db))
        rows = [(s, t, zlib.decompress(b).decode("utf-8"), f)
                for s, t, b, f in src.execute("SELECT slug, title, body, fetched FROM pages WHERE body IS NOT NULL")]
        src.close()
        with self.lock:
            self.db.execute("BEGIN")
            self.db.executemany("INSERT OR IGNORE INTO pages(slug, title, body, fetched) VALUES (?,?,?,?)", rows)
            self.db.execute("COMMIT")
        print(f"aproveitadas {len(rows)} páginas de {wiki_db}")

    def crawl(self, max_pages: int | None, max_age_days: float) -> None:
        cutoff = time.time() - max_age_days * 86400
        todo = [s for (s,) in self.db.execute(
            "SELECT q.slug FROM queue q LEFT JOIN pages p ON p.slug=q.slug "
            "WHERE (p.slug IS NULL OR p.fetched < ?) AND q.tries < 3 ORDER BY q.slug", (cutoff,))]
        if max_pages:
            todo = todo[:max_pages]
        total, done = len(todo), 0
        print(f"{total} páginas para baixar (~{total * self.delay / 3600:.1f} h)", flush=True)

        def one(slug: str) -> None:
            nonlocal done
            try:
                raw = self.get(slug)
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.db.execute("UPDATE queue SET tries=tries+1 WHERE slug=?", (slug,))
                print(f"  erro {slug}: {e}", flush=True)
                return
            parts = split_page(raw) if raw else None
            title, body = parts if parts else ("", None)
            with self.lock:
                self.db.execute("INSERT OR REPLACE INTO pages(slug, title, body, fetched) VALUES (?,?,?,?)",
                                (slug, title, body, time.time()))
                done += 1
                if done % 50 == 0 or done == total:
                    print(f"  {done}/{total}", flush=True)

        with ThreadPoolExecutor(self.workers) as pool:
            list(pool.map(one, todo))

    # ---- 3. pacote
    def pack(self, out: Path) -> None:
        tmp = out.with_suffix(".tmp.db")
        tmp.unlink(missing_ok=True)
        with self.lock:
            self.db.execute("VACUUM INTO ?", (str(tmp),))
        small = sqlite3.connect(str(tmp), isolation_level=None)
        small.execute("DROP TABLE queue")
        small.execute("DROP TABLE lists")
        small.execute("VACUUM")
        pages = small.execute("SELECT COUNT(*) FROM pages WHERE body IS NOT NULL").fetchone()[0]
        small.close()
        with open(tmp, "rb") as src, lzma.open(out, "wb", preset=9) as dst:
            while chunk := src.read(1 << 20):
                dst.write(chunk)
        print(f"pacote: {out} ({pages} páginas, {tmp.stat().st_size / 1e6:.1f} MB -> {out.stat().st_size / 1e6:.1f} MB)")
        tmp.unlink()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    here = Path(__file__).resolve().parent.parent
    ap.add_argument("--work", type=Path, default=here / "wiki-pack" / "work.db", help="banco de trabalho (retomável)")
    ap.add_argument("--out", type=Path, default=here / "wiki-pack" / "wiki-pack.db.xz")
    ap.add_argument("--tags", default=DEFAULT_TAGS,
                    help="só páginas com estas tags (separadas por vírgula); 'all' = wiki inteira")
    ap.add_argument("--index-pages", type=int, help="com --tags all: ler só as N primeiras páginas da lista (teste)")
    ap.add_argument("--max-pages", type=int, help="baixar no máximo N páginas nesta execução")
    ap.add_argument("--max-age", type=float, default=30, help="baixar de novo páginas com mais de N dias")
    ap.add_argument("--delay", type=float, default=1.0, help="segundos entre pedidos (padrão 1)")
    ap.add_argument("--workers", type=int, default=1, choices=(1, 2, 3))
    ap.add_argument("--seed", type=Path, help="wiki.db do app para aproveitar páginas já baixadas")
    ap.add_argument("--no-crawl", action="store_true", help="não baixar nada (só --seed/--pack)")
    ap.add_argument("--pack", action="store_true", help="gerar o arquivo final .xz no fim")
    a = ap.parse_args()
    a.work.parent.mkdir(parents=True, exist_ok=True)
    c = Crawler(a.work, a.delay, a.workers)
    if a.seed:
        c.seed(a.seed)
    if not a.no_crawl:
        if a.tags.strip().lower() == "all":
            c.list_pages(a.index_pages)
        else:
            c.list_tags([t.strip() for t in a.tags.split(",") if t.strip()])
        c.crawl(a.max_pages, a.max_age)
    if a.pack:
        c.pack(a.out)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nparado; rode de novo para continuar")
