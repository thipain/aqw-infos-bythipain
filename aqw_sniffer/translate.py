"""Tradução EN -> PT das descrições dos itens, com cache local.

Só o texto da descrição (conteúdo público do jogo) é enviado ao tradutor; nada
da conta. Cada texto é traduzido uma única vez e fica em capturas/traducoes.json.
"""
from __future__ import annotations

import json
import threading
import urllib.parse
import urllib.request
from pathlib import Path

_URL = "https://translate.googleapis.com/translate_a/single"


class Translator:
    def __init__(self, cache_file: Path) -> None:
        self.cache_file = cache_file
        self.lock = threading.Lock()
        try:
            self.cache: dict[str, str] = json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.cache = {}

    def translate(self, text: str) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        with self.lock:
            if text in self.cache:
                return self.cache[text]
        result = self._remote(text)
        with self.lock:
            self.cache[text] = result
            self._save()
        return result

    def translate_many(self, texts: list[str]) -> list[str]:
        """Traduz vários textos (só os que não estão no cache vão para a rede)."""
        from concurrent.futures import ThreadPoolExecutor

        unique = list(dict.fromkeys(t.strip() for t in texts if t and t.strip()))
        with self.lock:
            missing = [t for t in unique if t not in self.cache]
        if missing:
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(self._safe_remote, missing))
            with self.lock:
                for src, dst in zip(missing, results):
                    if dst is not None:
                        self.cache[src] = dst
                self._save()
        with self.lock:
            return [self.cache.get((t or "").strip(), t) for t in texts]

    def _safe_remote(self, text: str) -> str | None:
        try:
            return self._remote(text)
        except Exception:
            return None

    def _save(self) -> None:
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.cache_file)

    @staticmethod
    def _remote(text: str) -> str:
        query = urllib.parse.urlencode({"client": "gtx", "sl": "en", "tl": "pt", "dt": "t", "q": text})
        req = urllib.request.Request(f"{_URL}?{query}", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.load(r)
        return "".join(part[0] for part in data[0] if part and part[0])
