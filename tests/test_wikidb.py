"""Cache da wiki em SQLite: recorte da página, migração do cache antigo e pacote pronto."""
import lzma
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aqw_sniffer.wiki import WikiClient, page_content  # noqa: E402
from aqw_sniffer.wikidb import WikiStore, split_page  # noqa: E402

RAW = ('<html><body><div id="menu"><div>menu</div></div><div id="page-title"> Old Armor </div>'
       '<div id="page-content"><div class="a"><p>Price: 10 Gold</p><div>x</div></div><ul><li>y</li></ul></div>'
       '<div class="page-tags">tags</div></body></html>')


def main() -> None:
    title, body = split_page(RAW)
    assert title == "Old Armor" and body.startswith('<div id="page-content">') and "tags" not in body
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        # cache antigo: um .html por página
        (d / "wiki-cache" / "pages").mkdir(parents=True)
        (d / "wiki-cache" / "pages" / "old-armor.html").write_text(RAW, encoding="utf-8")
        (d / "wiki-cache" / "pages" / "quests_p_2.html").write_text(RAW, encoding="utf-8")
        w = WikiClient(d / "wiki-cache")
        assert not (d / "wiki-cache" / "pages").exists()
        w._download = lambda slug: None
        raw = w.fetch("old-armor")
        assert page_content(raw)[1].text() == page_content(RAW)[1].text()
        assert w.fetch("quests/p/2") is not None
        # dado interpretado: guardado e reaproveitado
        calls = []
        assert w.parsed("item", "old-armor", 1, lambda r: calls.append(1) or {"ok": True}) == {"ok": True}
        assert w.parsed("item", "old-armor", 1, lambda r: calls.append(1) or {"ok": False}) == {"ok": True}
        assert len(calls) == 1
        assert w.parsed("item", "old-armor", 2, lambda r: {"v": 2}) == {"v": 2}  # parser novo: refaz
        # pacote: banco com body sem compressão, inteiro em .xz
        packdb = d / "p.db"
        con = sqlite3.connect(packdb)
        con.execute("CREATE TABLE pages (slug TEXT PRIMARY KEY, title TEXT, body TEXT, fetched REAL)")
        con.execute("INSERT INTO pages VALUES ('shard','Shard','<div id=\"page-content\"><p>Shard</p></div>', 9e9)")
        con.execute("INSERT INTO pages VALUES ('old-armor','X','<div id=\"page-content\">velha</div>', 1)")
        con.commit()
        con.close()
        pack = d / "wiki-pack.db.xz"
        pack.write_bytes(lzma.compress(packdb.read_bytes()))
        store = WikiStore(d / "novo.db")
        store.migrate_html_dir(d / "nada")
        assert store.import_pack(pack) == 2 and store.import_pack(pack) == 0  # 2ª vez: já importado
        assert w.store.import_pack(pack) == 1  # old-armor do cache é mais nova que a do pacote
        assert "velha" not in w.fetch("old-armor") and "Shard" in w.fetch("shard")
        store.db.close()
        w.store.db.close()
    print("OK: cache da wiki em SQLite, migração e pacote funcionando")


if __name__ == "__main__":
    main()
