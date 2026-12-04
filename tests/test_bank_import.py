"""Teste do import do banco exportado pelo script do Skua (sem Skua)."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aqw_sniffer.analysis import analyze  # noqa: E402
from aqw_sniffer.bank_import import BankImporter  # noqa: E402
from aqw_sniffer.collector import Collector  # noqa: E402

# Formato que o script grava: itens crus do jogo (Ruffle pode escrever inteiros como 1500000000.0)
EXPORT = (
    '{"source":"skua","exportedAt":"2026-12-01T17:30:00","character":"HeroiTeste","bankCount":2,'
    '"items":[{"ItemID":1,"CharItemID":1500000000.0,"sName":"Espada do Banco","sType":"Sword",'
    '"iRty":30,"sMeta":"dmgAll:1.30","iQty":1,"iStk":1,"bBank":1},'
    '{"ItemID":2,"CharItemID":1500000001.0,"sName":"Cristal","sType":"Floor Item","iRty":13,'
    '"sDesc":"Click to access a quest","iQSIndex":12,"iQty":1,"iStk":1,"bBank":1}]}'
)


def run():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        exports, out = root / "exports", root / "capturas"
        exports.mkdir()
        events = []

        # 1) sem captura ao vivo: junta na captura salva mais recente do personagem
        (out / "HeroiTeste").mkdir(parents=True)
        (out / "HeroiTeste" / "captura_20261201_100000.json").write_text(json.dumps({
            "character": "HeroiTeste", "captured_at": "2026-12-01T10:00:00",
            "sections": {"inventory": [{"ItemID": 9, "CharItemID": 9, "sName": "Elmo", "sType": "Helm", "iQty": 1, "iStk": 1}]},
        }), encoding="utf-8")
        (exports / "banco_20261201_173000.json").write_text(EXPORT, encoding="utf-8")
        imp = BankImporter(exports, out, events.append)
        assert imp.scan(None) == 1, events
        saved = json.loads((out / "HeroiTeste" / "captura_20261201_100000.json").read_text(encoding="utf-8"))
        assert saved["counts"] == {"inventory": 1, "bank": 2}, saved["counts"]
        a = analyze(saved["sections"])
        assert a["highlights"]["boosted"][0]["name"] == "Espada do Banco"
        assert a["highlights"]["boosted"][0]["section"] == "bank"
        assert any(i["name"] == "Cristal" for i in a["highlights"]["houseQuests"])
        assert (exports / "importados" / "banco_20261201_173000.json").exists()
        assert imp.scan(None) == 0  # já importado

        # 2) com captura ao vivo: entra direto na sessão
        live = Collector(out, on_event=events.append)
        live.character = "HeroiTeste"
        (exports / "banco_20261201_173500.json").write_text(EXPORT, encoding="utf-8")
        assert imp.scan(live) == 1
        assert live.status()["bank"] == 2

        # 3) arquivo corrompido vai para "com_erro" sem derrubar nada
        (exports / "banco_ruim.json").write_text("{nao é json", encoding="utf-8")
        assert imp.scan(None) == 0
        assert (exports / "com_erro" / "banco_ruim.json").exists()
        live.close()
    print("\n".join(events))
    print("OK: import do banco do Skua funcionando")


if __name__ == "__main__":
    run()
