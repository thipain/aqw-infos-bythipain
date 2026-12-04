"""Teste sem jogo: simula segmentos TCP (fragmentados, fora de ordem, retransmitidos)."""
import base64
import json
import sys
import zlib
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aqw_sniffer.collector import Collector  # noqa: E402
from aqw_sniffer.protocol import StreamReassembler, is_sensitive, parse_message  # noqa: E402

SRV = ("1.2.3.4", 5593, "10.0.0.2", 50000)
CLI = ("10.0.0.2", 50000, "1.2.3.4", 5593)


def pkt_json(cmd, **o):
    return (json.dumps({"t": "xt", "b": {"r": -1, "o": {"cmd": cmd, **o}}}) + "\x00").encode()


def run():
    sword = {"ItemID": 1, "CharItemID": 101, "sName": "Espada Esquecida", "sType": "Sword",
             "iRty": 30, "sMeta": "dmgAll:0.45", "iQty": 1}
    crystal = {"ItemID": 2, "CharItemID": 102, "sName": "Cristal", "sType": "Floor Item", "iQty": 1}
    armor = {"ItemID": 3, "CharItemID": 103, "sName": "Armadura", "sType": "Armor", "iQty": 1}

    # banco: itens como dict {ItemID: {...}} e mensagem compactada (base64 + zlib)
    bank = pkt_json("loadBank", items={"1": sword})[:-1]
    bank_z = base64.b64encode(zlib.compress(bank)) + b"\x00"
    drop = pkt_json("dropItem", items={"9": {"ItemID": 9, "sName": "Drop", "iQty": 1}})
    stream = (
        b"%xt%loginResponse%-1%true%999%HeroiTeste%extra%\x00"
        + pkt_json("loadInventoryBig", items=[armor], hitems=[crystal])
        + drop
        + bank_z
    )
    # corta em pedaços de 37 bytes e embaralha a ordem + uma retransmissão
    base = 1000
    chunks = [(base + i, stream[i:i + 37]) for i in range(0, len(stream), 37)]
    order = chunks[1:] + chunks[:1] + [chunks[2]]

    events = []
    with tempfile.TemporaryDirectory() as d:
        col = Collector(Path(d), on_event=events.append)
        r = StreamReassembler()
        r.feed(SRV, base - 1, b"", syn=True)
        for seq, data in order:
            for raw in r.feed(SRV, seq, data):
                col.handle(parse_message(raw, "in"))

        login_out = parse_message(b"<msg t='sys'><body action='login'><pword>TOKEN</pword></body></msg>", "out")
        assert is_sensitive(login_out)

        assert col.character == "HeroiTeste", col.character
        st = col.status()
        assert st == {"inventory": 1, "bank": 1, "house": 1}, st
        saved = json.loads(col.save().read_text(encoding="utf-8"))
        assert saved["sections"]["bank"][0]["sMeta"] == "dmgAll:0.45"
        col.close()
    # Formato real do AQW: "Z" + base64(zlib(json))
    z = b"Z" + base64.b64encode(zlib.compress(pkt_json("ct", p={})[:-1]))
    m = parse_message(z, "in")
    assert m.kind == "json" and m.cmd == "ct" and m.compressed, m

    # Pacote perdido: o fluxo não pode travar; a mensagem cortada é descartada
    r2 = StreamReassembler()
    r2.GAP_LIMIT = 3
    msgs = [pkt_json("a"), pkt_json("lost"), pkt_json("b"), pkt_json("c"), pkt_json("d"), pkt_json("e")]
    seq, got = 5000, []
    for i, data in enumerate(msgs):
        if i != 1:
            got += r2.feed(SRV, seq, data)
        seq += len(data)
    cmds = [parse_message(x, "in").cmd for x in got]
    assert r2.gaps == 1 and cmds[0] == "a" and "lost" not in cmds and "e" in cmds, (cmds, r2.gaps)

    # Retransmissão com recorte diferente (sobreposição parcial) não pode travar
    r3 = StreamReassembler()
    data = pkt_json("x") + pkt_json("y")
    r3.feed(SRV, 99, b"", syn=True)
    got = r3.feed(SRV, 100 + 10, data[10:30])           # chega adiantado
    got += r3.feed(SRV, 100 + 25, data[25:])            # sobrepõe o anterior
    got += r3.feed(SRV, 100, data[:12])                 # começo, sobrepondo também
    assert [parse_message(x, "in").cmd for x in got] == ["x", "y"], got

    print("\n".join(events))
    print("OK: reassembly + parser + coleta funcionando")


if __name__ == "__main__":
    run()
