"""Cache da wiki em SQLite (um arquivo só: wiki.db).

Guarda de cada página só o título e a div #page-content (o resto do HTML do wikidot é menu,
anúncio e script, ~80% do tamanho), comprimidos com zlib. Os parsers recebem de volta um HTML
mínimo com as mesmas duas divs, então funcionam igual.

Também guarda dados já interpretados (ex.: o que o planejador extrai de um item), presos ao
conteúdo da página: se a página muda, o dado interpretado é refeito.

O mesmo formato serve para o pacote pronto (wiki-pack) que vem com o app: ver import_pack().
"""
from __future__ import annotations

import json
import lzma
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import zlib
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
    slug    TEXT PRIMARY KEY,
    title   TEXT NOT NULL DEFAULT '',
    body    BLOB,               -- zlib do <div id="page-content">...</div>; NULL = página não existe
    crc     INTEGER NOT NULL DEFAULT 0,
    fetched REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS parsed (
    kind TEXT NOT NULL,
    slug TEXT NOT NULL,
    ver  INTEGER NOT NULL,
    crc  INTEGER NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (kind, slug)
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""

_CONTENT = re.compile(r'<div[^>]*\bid="page-content"[^>]*>', re.I)
_TITLE = re.compile(r'<div[^>]*\bid="page-title"[^>]*>(.*?)</div>', re.I | re.S)
_DIV = re.compile(r"<(/?)div\b", re.I)


def split_page(raw: str) -> tuple[str, str] | None:
    """(título em HTML, <div id="page-content">...</div>) de uma página inteira do wikidot."""
    m = _CONTENT.search(raw)
    if not m:
        return None
    depth = 1
    for t in _DIV.finditer(raw, m.end()):
        depth += -1 if t.group(1) else 1
        if depth == 0:
            body = raw[m.start(): raw.find(">", t.end()) + 1]
            break
    else:
        body = raw[m.start():] + "</div>"
    title = _TITLE.search(raw)
    return (title.group(1).strip() if title else ""), body


def join_page(title: str, body: str) -> str:
    return f'<div id="page-title">{title}</div>{body}'


class WikiStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)

    # ---- páginas
    def get(self, slug: str) -> tuple[str | None, float] | None:
        """(HTML mínimo ou None se a página não existe, quando foi baixada) ou None se não está no cache."""
        with self.lock:
            row = self.db.execute("SELECT title, body, fetched FROM pages WHERE slug=?", (slug,)).fetchone()
        if not row:
            return None
        title, body, fetched = row
        if body is None:
            return None, fetched
        return join_page(title, zlib.decompress(body).decode("utf-8")), fetched

    def put(self, slug: str, raw: str | None, fetched: float | None = None) -> str | None:
        """Guarda a página (raw = HTML inteiro do wikidot; None = não existe). Devolve o HTML mínimo."""
        fetched = fetched or time.time()
        if raw is None:
            title, body, crc, out = "", None, 0, None
        else:
            parts = split_page(raw)
            if parts is None:  # sem #page-content: guarda como veio (não acontece no wikidot)
                parts = ("", f'<div id="page-content">{raw}</div>')
            title, content = parts
            data = content.encode("utf-8")
            body, crc, out = zlib.compress(data, 6), zlib.crc32(data), join_page(title, content)
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO pages(slug, title, body, crc, fetched) VALUES (?,?,?,?,?)",
                            (slug, title, body, crc, fetched))
        return out

    def count(self) -> int:
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM pages WHERE body IS NOT NULL").fetchone()[0]

    # ---- dados interpretados
    def parsed(self, kind: str, slug: str, ver: int) -> object | None:
        with self.lock:
            row = self.db.execute(
                "SELECT x.data FROM parsed x JOIN pages p ON p.slug=x.slug "
                "WHERE x.kind=? AND x.slug=? AND x.ver=? AND x.crc=p.crc", (kind, slug, ver)).fetchone()
        return json.loads(row[0]) if row else None

    def put_parsed(self, kind: str, slug: str, ver: int, data: object) -> None:
        with self.lock:
            row = self.db.execute("SELECT crc FROM pages WHERE slug=?", (slug,)).fetchone()
            if row:
                self.db.execute("INSERT OR REPLACE INTO parsed(kind, slug, ver, crc, data) VALUES (?,?,?,?,?)",
                                (kind, slug, ver, row[0], json.dumps(data, ensure_ascii=False)))

    # ---- meta
    def meta(self, key: str) -> str | None:
        with self.lock:
            row = self.db.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO meta(k, v) VALUES (?,?)", (key, value))

    # ---- cache antigo (um .html por página)
    def migrate_html_dir(self, folder: Path) -> int:
        """Passa os .html do cache antigo para o banco e apaga a pasta. Devolve quantas páginas vieram."""
        if not folder.is_dir():
            return 0
        n = 0
        rows = []
        for f in folder.glob("*.html"):
            try:
                raw = f.read_text(encoding="utf-8")
                parts = split_page(raw)
            except (OSError, UnicodeDecodeError):
                continue
            if not parts:
                continue
            data = parts[1].encode("utf-8")
            # O nome do arquivo era o slug com ":" e "/" trocados por "_" (slugs da wiki não têm "_"):
            # "quests/p/2" -> "quests_p_2", "charpage:1" -> "charpage_1".
            slug = re.sub(r"_p_(\d+)$", r"/p/\1", f.stem).replace("_", ":")
            rows.append((slug, parts[0], zlib.compress(data, 6), zlib.crc32(data), f.stat().st_mtime))
            n += 1
        with self.lock:
            self.db.execute("BEGIN")
            # Página que já está no banco não é trocada pela do arquivo (a do banco é mais nova ou igual).
            self.db.executemany("INSERT OR IGNORE INTO pages(slug, title, body, crc, fetched) VALUES (?,?,?,?,?)", rows)
            self.db.execute("COMMIT")
        shutil.rmtree(folder, ignore_errors=True)
        return n

    # ---- pacote pronto
    def import_pack(self, pack: Path) -> int:
        """Junta um pacote (SQLite com a tabela pages, body sem compressão, inteiro em .xz) ao banco.

        Só entra página que não está no banco ou que está mais velha que a do pacote.
        """
        version = pack.name + ":" + str(pack.stat().st_size)
        if self.meta("pack") == version:
            return 0
        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "pack.db"
            if pack.suffix == ".xz":
                with lzma.open(pack) as src, open(db_file, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
            else:
                shutil.copyfile(pack, db_file)
            src = sqlite3.connect(str(db_file))
            try:
                mine = {s: f for s, f in self._fetched_all()}
                batch, n = [], 0
                for slug, title, body, fetched in src.execute("SELECT slug, title, body, fetched FROM pages"):
                    if mine.get(slug, 0) >= fetched:
                        continue
                    if body is None:
                        batch.append((slug, title or "", None, 0, fetched))
                    else:
                        data = body if isinstance(body, bytes) else body.encode("utf-8")
                        batch.append((slug, title or "", zlib.compress(data, 6), zlib.crc32(data), fetched))
                    if len(batch) >= 2000:
                        n += self._insert(batch)
                        batch = []
                n += self._insert(batch)
            finally:
                src.close()
        self.set_meta("pack", version)
        return n

    def _fetched_all(self) -> list[tuple[str, float]]:
        with self.lock:
            return self.db.execute("SELECT slug, fetched FROM pages").fetchall()

    def _insert(self, rows: list) -> int:
        if not rows:
            return 0
        with self.lock:
            self.db.execute("BEGIN")
            self.db.executemany("INSERT OR REPLACE INTO pages(slug, title, body, crc, fetched) VALUES (?,?,?,?,?)", rows)
            self.db.execute("COMMIT")
        return len(rows)
