"""Diagnóstico da captura: por que o app não está vendo o jogo e o que fazer.

Cada verificação devolve {id, label, status: ok|warn|fail|info, detail, fix}. Nada aqui muda o PC:
só lê o registro, a lista de processos/conexões e o que a captura já viu.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

# Programas que costumam rodar o AQW (nome do processo, minúsculo, sem .exe).
CLIENTS = {
    "artixgamelauncher": "Launcher oficial da Artix", "aqw": "Cliente AQW", "skua": "Skua",
    "grimoire": "Grimoire", "aquastar": "Aquastar", "ruffle": "Ruffle", "flashplayer": "Flash Player",
    "flashplayer_32_sa": "Flash Player", "aqlite": "AQLite", "rbot": "RBot", "cetera": "Cetera",
}
BROWSERS = {"chrome", "msedge", "firefox", "opera", "brave"}


def _check(cid: str, label: str, status: str, detail: str = "", fix: str = "") -> dict:
    return {"id": cid, "label": label, "status": status, "detail": detail, "fix": fix}


def npcap_installed() -> bool:
    if sys.platform != "win32":
        return False
    sysdir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "Npcap" / "wpcap.dll"
    if sysdir.exists():
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\npcap"):
            return True
    except OSError:
        return False


def _interfaces() -> tuple[list[str], str | None]:
    try:
        from scapy.all import conf, get_working_ifaces  # noqa: F401
        if not conf.use_pcap:
            return [], "O scapy não achou o Npcap"
        return [str(getattr(i, "description", None) or i.name) for i in get_working_ifaces()], None
    except Exception as e:  # scapy ausente ou quebrado
        return [], str(e)


def _game_connections(ports: set[int]) -> tuple[list[dict], list[str]]:
    """Conexões abertas para as portas do jogo e programas de AQW rodando agora."""
    conns: list[dict] = []
    running: list[str] = []
    try:
        import psutil
    except ImportError:
        return conns, running
    names: dict[int, str] = {}
    try:
        for p in psutil.process_iter(["pid", "name"]):
            n = (p.info.get("name") or "").lower().removesuffix(".exe")
            names[p.info["pid"]] = p.info.get("name") or "?"
            if n in CLIENTS and CLIENTS[n] not in running:
                running.append(CLIENTS[n])
    except Exception:
        pass
    try:
        for c in psutil.net_connections(kind="tcp"):
            if c.raddr and c.raddr.port in ports and c.status == "ESTABLISHED":
                conns.append({"process": names.get(c.pid or -1, "?"), "remote": f"{c.raddr.ip}:{c.raddr.port}"})
    except Exception:
        pass
    return conns, running


def _browser_open() -> bool:
    try:
        import psutil
        return any((p.info.get("name") or "").lower().removesuffix(".exe") in BROWSERS
                   for p in psutil.process_iter(["name"]))
    except Exception:
        return False


def run(status: dict, traffic: dict, started_at: float | None, out_dir: Path, wiki_pages: int | None,
        admin_only: bool, is_admin: bool, ports: set[int] | None = None, version: str = "") -> dict:
    checks: list[dict] = []

    # 1. Npcap
    if npcap_installed():
        checks.append(_check("npcap", "Npcap instalado", "ok"))
    else:
        checks.append(_check("npcap", "Npcap instalado", "fail", "O driver do Npcap não foi encontrado.",
                             "Instale o Npcap (npcap.com) ou rode o instalador do AQW Infos de novo."))

    # 2. Restrição a administradores
    if admin_only and not is_admin:
        checks.append(_check("admin", "Npcap liberado para o app", "fail",
                             "O Npcap foi instalado com 'Restrict Npcap driver's access to Administrators only'.",
                             "Reinstale o Npcap desmarcando essa opção, ou abra o AQW Infos como administrador."))
    else:
        checks.append(_check("admin", "Npcap liberado para o app", "ok",
                             "Rodando como administrador." if admin_only else ""))

    # 3. Placas de rede vistas pelo scapy
    ifaces, err = _interfaces()
    if err:
        checks.append(_check("ifaces", "Placas de rede", "fail", err,
                             "Reinstale o Npcap com 'WinPcap API-compatible mode' marcado."))
    else:
        loop = any("loopback" in i.lower() for i in ifaces)
        checks.append(_check("ifaces", "Placas de rede", "ok" if ifaces else "fail",
                             f"{len(ifaces)} placa(s)" + (", com loopback" if loop else ", sem o adaptador de loopback"),
                             "" if loop else "Sem o loopback, clientes com ponte local (Aquastar, Ruffle) podem não ser vistos: "
                                             "reinstale o Npcap com 'Support loopback traffic' marcado."))

    # 4. Programas e conexões do jogo
    conns, running = _game_connections(ports or set(range(5588, 5595)))
    if conns:
        procs = sorted({c["process"] for c in conns})
        checks.append(_check("game", "Conexão com o servidor do jogo", "ok",
                             f"{len(conns)} conexão(ões): {', '.join(procs)}"))
    elif running:
        checks.append(_check("game", "Conexão com o servidor do jogo", "warn",
                             f"{', '.join(running)} aberto, mas sem conexão com os servidores da Artix.",
                             "Entre num servidor no jogo. Se já entrou, o cliente pode estar usando um proxy remoto "
                             "(ex.: aqw-on-browser com proxy da Cloudflare): aí a conexão não sai do seu PC e não dá para capturar."))
    elif _browser_open():
        checks.append(_check("game", "Conexão com o servidor do jogo", "warn",
                             "Nenhum cliente de AQW conectado. Jogar pelo navegador costuma usar proxy remoto, que não dá para capturar.",
                             "Use o launcher oficial, Skua, Grimoire ou Aquastar (ponte local)."))
    else:
        checks.append(_check("game", "Conexão com o servidor do jogo", "info", "O jogo não está aberto.",
                             "Abra o AQW e entre no personagem."))

    # 5. Captura
    if not status.get("running"):
        checks.append(_check("capture", "Captura ligada", "info", "A captura está parada.",
                             "Clique em 'Iniciar captura'."))
    else:
        got_in, got_out = traffic.get("in", 0), traffic.get("out", 0)
        age = time.time() - traffic["last"] if traffic.get("last") else None
        since = time.time() - started_at if started_at else 0
        if got_in:
            detail = f"{got_in} mensagens do servidor, {got_out} do cliente"
            detail += f"; última há {round(age)}s" if age is not None else ""
            checks.append(_check("capture", "Captura recebendo o jogo", "ok" if (age or 0) < 120 else "warn", detail,
                                 "" if (age or 0) < 120 else "Nada novo há mais de 2 minutos: o jogo ainda está conectado?"))
        elif conns and since > 20:
            checks.append(_check("capture", "Captura recebendo o jogo", "fail",
                                 "O jogo está conectado, mas nenhuma mensagem chegou à captura.",
                                 "Pare e inicie a captura de novo. Se continuar, reinstale o Npcap (WinPcap API-compatible + loopback)."))
        else:
            checks.append(_check("capture", "Captura recebendo o jogo", "info", "Ainda sem mensagens do jogo.",
                                 "Entre no personagem (ou relogue, se já estava dentro)."))
        if got_in:
            ch = status.get("character")
            checks.append(_check("character", "Personagem detectado", "ok" if ch else "warn",
                                 ch or "As mensagens chegam, mas o login não foi visto.",
                                 "" if ch else "Relogue o personagem com a captura ligada: o nome e o inventário vêm no login."))

    # 6. Pasta de dados
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=out_dir, delete=True):
            pass
        checks.append(_check("data", "Pasta de dados", "ok", str(out_dir)))
    except OSError as e:
        checks.append(_check("data", "Pasta de dados", "fail", f"{out_dir}: {e}",
                             "Libere a escrita em Documentos (antivírus ou 'Acesso controlado a pastas')."))

    # 7. Wiki offline
    if wiki_pages:
        checks.append(_check("wiki", "Wiki offline", "ok", f"{wiki_pages:,} páginas guardadas".replace(",", ".")))
    else:
        checks.append(_check("wiki", "Wiki offline", "warn", "Nenhuma página guardada ainda.",
                             "O pacote da wiki é importado na primeira abertura; com internet, as páginas são baixadas ao abrir."))

    worst = "ok"
    for c in checks:
        if c["status"] == "fail":
            worst = "fail"
            break
        if c["status"] == "warn":
            worst = "warn"
    return {"checks": checks, "overall": worst, "version": version, "at": time.strftime("%H:%M:%S")}
