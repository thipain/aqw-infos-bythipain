"""Protótipo de linha de comando: detecta o AQW aberto e coleta inventário/banco/casa.

Uso (PowerShell):
    python -m aqw_sniffer            # coleta e salva em ./capturas
    python -m aqw_sniffer --debug    # também grava as mensagens do servidor (para estudo)
"""
from __future__ import annotations

import argparse
import ctypes
import sys
import time
from datetime import datetime
from pathlib import Path

from .collector import SECTION_LABELS, SECTIONS, Collector

STEPS = {
    "inventory": "Entre no jogo com o personagem (o inventário chega sozinho no login)",
    "bank": "Abra o Banco (qualquer banqueiro ou o botão de banco)",
    "house": "Abra o inventário da Casa (entre na sua casa e abra os itens)",
}


def log(text: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {text}", flush=True)


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return True


def print_checklist(col: Collector) -> None:
    st = col.status()
    print("\nPassos:")
    for s in SECTIONS:
        mark = "OK" if st[s] else "  "
        extra = f" ({st[s]} itens)" if st[s] else ""
        print(f"  [{mark}] {SECTION_LABELS[s]}: {STEPS[s]}{extra}")
    print("  Ctrl+C para terminar e salvar.\n", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(prog="aqw_sniffer")
    ap.add_argument("--out", default="capturas", help="pasta de saída")
    ap.add_argument("--debug", action="store_true", help="grava mensagens do servidor em .jsonl")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    try:
        import scapy  # noqa: F401
    except ImportError:
        print("Falta o scapy: python -m pip install -r requirements.txt")
        return 1
    from .app import admin_needed
    if admin_needed():
        log("Aviso: o Npcap está restrito a administradores; rode o PowerShell como administrador ou reinstale o Npcap sem essa opção.")

    from .capture import Sniffer

    out = Path(args.out).resolve()
    last_status: dict[str, int] = {}

    def on_event(text: str) -> None:
        log(text)

    col = Collector(out, on_event=on_event)
    if args.debug:
        log(f"Debug ligado: {col.enable_debug_log()}")

    sniffer = Sniffer(on_message=col.handle, on_event=on_event)
    try:
        sniffer.start()
    except Exception as e:  # Npcap ausente, sem permissão etc.
        log(f"Não consegui iniciar a captura: {e}")
        log("Confira se o Npcap está instalado (https://npcap.com).")
        return 1

    log(f"Aguardando o AQW... (filtro: {sniffer.bpf()})")
    log("Se o jogo já estava aberto, relogue para o app pegar o inventário desde o início.")
    print_checklist(col)
    try:
        while True:
            time.sleep(1)
            st = col.status()
            if st != last_status:
                if any(st.values()):
                    print_checklist(col)
                last_status = st
    except KeyboardInterrupt:
        pass
    finally:
        sniffer.stop()
        col.close()

    if col.sections:
        path = col.save()
        log(f"Salvo em: {path}")
    else:
        log("Nenhum item capturado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
