"""Escuta passiva do tráfego do AQW via Npcap/scapy.

Nada é enviado nem alterado: só lemos cópias dos pacotes que já passam pela
placa de rede. Funciona com qualquer cliente (launcher oficial, Ruffle,
Skua, Grimoire...), porque todos terminam numa conexão TCP com os servidores
da Artix. Escutamos todas as interfaces, incluindo o loopback, para pegar
também o trecho cliente -> ponte local usado pelos launchers Ruffle.
"""
from __future__ import annotations

import json
import socket
import urllib.request
from typing import Callable

from .protocol import FlowKey, Message, StreamReassembler, parse_message

SERVERS_URL = "https://game.aq.com/game/api/data/servers"
DEFAULT_PORTS = set(range(5588, 5595))


def fetch_game_ports() -> tuple[set[int], dict[str, str]]:
    """Portas e IPs dos servidores do jogo (API pública da Artix)."""
    ports = set(DEFAULT_PORTS)
    ip_names: dict[str, str] = {}
    try:
        with urllib.request.urlopen(SERVERS_URL, timeout=10) as r:
            servers = json.load(r)
        for s in servers:
            port = int(s.get("iPort", 0))
            if port:
                ports.add(port)
            host = s.get("sIP")
            if host:
                try:
                    for ip in {a[4][0] for a in socket.getaddrinfo(host, None)}:
                        ip_names[ip] = f"{s.get('sName')} ({host}:{port})"
                except OSError:
                    pass
    except Exception:
        pass  # sem internet/API fora: usa as portas padrão
    return ports, ip_names


def process_for_port(local_port: int) -> str | None:
    """Nome do programa dono da conexão (Skua.exe, ArtixGameLauncher.exe...)."""
    try:
        import psutil
    except ImportError:
        return None
    try:
        for c in psutil.net_connections(kind="tcp"):
            if c.laddr and c.laddr.port == local_port and c.pid:
                return psutil.Process(c.pid).name()
    except Exception:
        return None
    return None


class Sniffer:
    def __init__(
        self,
        on_message: Callable[[Message], None],
        on_event: Callable[[str], None] = print,
    ) -> None:
        self.on_message = on_message
        self.on_event = on_event
        self.ports, self.ip_names = fetch_game_ports()
        self.reasm = StreamReassembler()
        self._known_flows: set[FlowKey] = set()
        self._sniffer = None

    def bpf(self) -> str:
        lo, hi = min(self.ports), max(self.ports)
        return f"tcp and portrange {lo}-{hi}"

    def start(self) -> None:
        from scapy.all import AsyncSniffer, conf, get_working_ifaces

        conf.verb = 0
        if not conf.use_pcap:
            raise RuntimeError("Npcap não encontrado")
        ifaces = [i for i in get_working_ifaces()]
        self._sniffer = AsyncSniffer(
            iface=ifaces or None, filter=self.bpf(), prn=self._on_packet, store=False
        )
        self._sniffer.start()

    def stop(self) -> None:
        if self._sniffer:
            try:
                self._sniffer.stop()
            except Exception:
                pass

    def _on_packet(self, pkt) -> None:
        from scapy.all import IP, IPv6, TCP

        if TCP not in pkt:
            return
        ip = pkt[IP] if IP in pkt else (pkt[IPv6] if IPv6 in pkt else None)
        if ip is None:
            return
        tcp = pkt[TCP]
        sport, dport = int(tcp.sport), int(tcp.dport)
        if sport in self.ports:
            direction, server, client_port = "in", ip.src, dport
        elif dport in self.ports:
            direction, server, client_port = "out", ip.dst, sport
        else:
            return

        key: FlowKey = (ip.src, sport, ip.dst, dport)
        flow_id = (server, client_port)
        if flow_id not in self._known_flows:
            self._known_flows.add(flow_id)
            name = self.ip_names.get(server, server)
            proc = process_for_port(client_port) or "processo desconhecido"
            self.on_event(f"AQW detectado: {proc} -> {name}")

        flags = int(tcp.flags)
        payload = bytes(tcp.payload)
        # Pacotes pequenos vêm com preenchimento (zeros) da camada Ethernet;
        # o tamanho real do payload sai do cabeçalho IP.
        if IP in pkt:
            plen = int(ip.len) - int(ip.ihl) * 4 - int(tcp.dataofs) * 4
        else:
            plen = int(ip.plen) - int(tcp.dataofs) * 4
        if 0 <= plen < len(payload) and int(getattr(ip, "len", 1) or 1):
            payload = payload[:plen]
        for raw in self.reasm.feed(key, int(tcp.seq), payload, syn=bool(flags & 0x02)):
            msg = parse_message(raw, direction)
            if msg:
                self.on_message(msg)
        if flags & 0x04 or flags & 0x01:  # RST / FIN: conexão encerrada
            self.reasm.reset(key)
