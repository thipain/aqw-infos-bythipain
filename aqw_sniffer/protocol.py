"""Remonta o fluxo TCP do AQW e extrai as mensagens do protocolo (SmartFox).

Independe de scapy/Npcap: recebe segmentos TCP já decodificados, o que
permite testar sem o jogo aberto.

O AQW troca mensagens terminadas em byte nulo (\\x00), em três formatos:
  - XML  : <msg t='sys'>...</msg>          (handshake/login)
  - XT   : %xt%cmd%room%arg1%arg2%           (texto separado por %)
  - JSON : {"t":"xt","b":{"r":-1,"o":{"cmd":"loadBank", ...}}}
"""
from __future__ import annotations

import base64
import json
import re
import zlib
from dataclasses import dataclass, field
from typing import Any

FlowKey = tuple[str, int, str, int]  # (src_ip, src_port, dst_ip, dst_port)


@dataclass
class Message:
    direction: str            # "in" (servidor -> cliente) ou "out" (cliente -> servidor)
    kind: str                 # "json", "xt", "xml"
    cmd: str | None
    raw: str
    data: Any = None          # dict do JSON, lista do XT ou None
    compressed: bool = False  # veio em base64 + zlib


@dataclass
class _Stream:
    next_seq: int | None = None
    pending: dict[int, bytes] = field(default_factory=dict)
    buffer: bytearray = field(default_factory=bytearray)
    resync: bool = False


class StreamReassembler:
    """Reordena segmentos TCP por número de sequência e corta mensagens em \\x00."""

    GAP_LIMIT = 256  # segmentos fora de ordem tolerados antes de desistir do buraco

    def __init__(self) -> None:
        self._streams: dict[FlowKey, _Stream] = {}
        self.gaps = 0

    def feed(self, key: FlowKey, seq: int, payload: bytes, syn: bool = False) -> list[bytes]:
        st = self._streams.setdefault(key, _Stream())
        if syn:
            st.next_seq = (seq + 1) & 0xFFFFFFFF
            st.pending.clear()
            st.buffer.clear()
            return []
        if not payload:
            return []
        if st.next_seq is None:
            # Começamos a escutar no meio da conexão: aceita a partir daqui.
            st.next_seq = seq

        diff = (seq - st.next_seq) & 0xFFFFFFFF
        if diff >= 0x80000000:
            # Segmento antigo (retransmissão). Aproveita só a parte nova, se houver.
            overlap = (st.next_seq - seq) & 0xFFFFFFFF
            if overlap >= len(payload):
                return []
            payload = payload[overlap:]
            seq = st.next_seq
            diff = 0

        if diff > 0:
            prev = st.pending.get(seq)
            if prev is None or len(payload) > len(prev):
                st.pending[seq] = payload
            if len(st.pending) < self.GAP_LIMIT:
                return []
            # Um pedaço nunca chegou (a captura perdeu o pacote): pula o buraco
            # em vez de travar o fluxo para sempre. A mensagem cortada é descartada.
            self.gaps += 1
            st.next_seq = min(st.pending, key=lambda s: (s - st.next_seq) & 0xFFFFFFFF)
            st.buffer.clear()
            st.resync = True
        else:
            st.buffer += payload
            st.next_seq = (seq + len(payload)) & 0xFFFFFFFF

        self._drain_pending(st)

        out: list[bytes] = []
        while True:
            idx = st.buffer.find(b"\x00")
            if idx < 0:
                break
            piece = bytes(st.buffer[:idx])
            del st.buffer[: idx + 1]
            if st.resync:
                st.resync = False  # começo de mensagem perdido no buraco
                continue
            out.append(piece)
        return out

    @staticmethod
    def _drain_pending(st: "_Stream") -> None:
        """Encaixa segmentos guardados, inclusive os que se sobrepõem parcialmente."""
        progressed = True
        while progressed and st.pending:
            progressed = False
            for pseq in list(st.pending):
                chunk = st.pending[pseq]
                behind = (st.next_seq - pseq) & 0xFFFFFFFF
                if behind >= 0x80000000:
                    continue  # ainda está à frente
                st.pending.pop(pseq)
                if behind < len(chunk):
                    st.buffer += chunk[behind:]
                    st.next_seq = (pseq + len(chunk)) & 0xFFFFFFFF
                progressed = True

    def pending_bytes(self) -> int:
        return sum(len(c) for st in self._streams.values() for c in st.pending.values())

    def reset(self, key: FlowKey) -> None:
        self._streams.pop(key, None)


_XML_ACTION = re.compile(r"action=['\"]([^'\"]+)['\"]")
_B64 = re.compile(r"^[A-Za-z0-9+/=_\-]{20,}$")


def try_decompress(raw: str) -> str | None:
    """Mensagens compactadas do AQW: "Z" + base64(zlib(json))."""
    if len(raw) < 20 or raw[:1] in "{%<":
        return None
    raw = re.sub(r"\s", "", raw)
    if not _B64.match(raw):
        return None
    bodies = [raw[1:], raw] if raw[0] == "Z" else [raw]
    candidates = []
    for s in bodies:
        for decode in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                candidates.append(decode(s + "=" * (-len(s) % 4)))
            except Exception:
                pass
    for blob in candidates:
        for wbits in (15, -15, 31, 47):
            try:
                text = zlib.decompress(blob, wbits).decode("utf-8", errors="replace")
            except Exception:
                continue
            if text[:1] in "{%<[":
                return text
    return None


def parse_message(raw_bytes: bytes, direction: str) -> Message | None:
    raw = raw_bytes.decode("utf-8", errors="replace").strip()
    if not raw:
        return None
    inflated = try_decompress(raw)
    if inflated is not None:
        msg = parse_message(inflated.encode("utf-8"), direction)
        if msg:
            msg.compressed = True
        return msg
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return Message(direction, "json", None, raw)
        cmd = None
        if isinstance(data, dict):
            body = data.get("b")
            if isinstance(body, dict):
                o = body.get("o")
                if isinstance(o, dict):
                    cmd = o.get("cmd")
        return Message(direction, "json", cmd, raw, data)
    if raw.startswith("%"):
        parts = raw.strip("%").split("%")
        # Servidor: %xt%cmd%room%...   Cliente: %xt%zm%cmd%room%...
        cmd = None
        if len(parts) >= 2:
            cmd = parts[2] if direction == "out" and len(parts) >= 3 else parts[1]
        return Message(direction, "xt", cmd, raw, parts)
    if raw.startswith("<"):
        m = _XML_ACTION.search(raw)
        return Message(direction, "xml", m.group(1) if m else None, raw)
    return Message(direction, "unknown", None, raw)


def is_sensitive(msg: Message) -> bool:
    """Mensagens do cliente que podem carregar token/senha: nunca são salvas."""
    if msg.direction != "out":
        return False
    low = msg.raw.lower()
    return msg.cmd == "login" or "<login" in low or "pword" in low or "token" in low
