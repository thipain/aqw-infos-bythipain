"""Importa o banco exportado pelo script do Skua (Documentos\\AQW Infos\\exports).

Desde o cliente AQW 5.0 o banco vem por HTTPS (api/char/bank), então a escuta
passiva não consegue lê-lo. O script do Skua lê o banco que o próprio bot já
carregou e salva um JSON; aqui juntamos esse banco à captura do personagem.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Callable

from .collector import Collector


def _documents_dir() -> Path:
    """Mesma pasta que o C# usa (Environment.SpecialFolder.MyDocuments), inclusive se
    ela estiver redirecionada para o OneDrive."""
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:  # CSIDL_PERSONAL
            return Path(buf.value)
    except Exception:
        pass
    return Path(os.environ.get("USERPROFILE", Path.home())) / "Documents"


def default_exports_dir() -> Path:
    return _documents_dir() / "AQW Infos" / "exports"


def read_export(path: Path) -> tuple[str | None, list[dict]]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    items = data.get("items") or []
    if isinstance(items, dict):
        items = list(items.values())
    items = [i for i in items if isinstance(i, dict) and "ItemID" in i]
    return data.get("character"), items


def _latest_capture(out_dir: Path, character: str | None) -> Path | None:
    if not character:
        return None
    folder = out_dir / re.sub(r"[^\w\-]", "_", character)
    files = sorted(folder.glob("captura_*.json"), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def merge_into_capture(out_dir: Path, character: str | None, items: list[dict]) -> Path:
    """Coloca o banco na captura mais recente do personagem (ou cria uma só com o banco)."""
    path = _latest_capture(out_dir, character)
    now = datetime.now()
    if path:
        payload = json.loads(path.read_text(encoding="utf-8"))
    else:
        name = re.sub(r"[^\w\-]", "_", character or "desconhecido")
        path = out_dir / name / f"captura_{now:%Y%m%d_%H%M%S}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"character": character, "captured_at": now.isoformat(timespec="seconds"), "sections": {}}
    payload["sections"]["bank"] = items
    payload["counts"] = {s: len(v) for s, v in payload["sections"].items()}
    payload["bank_imported_at"] = now.isoformat(timespec="seconds")
    payload["updated_at"] = now.isoformat(timespec="seconds")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return path


class BankImporter:
    def __init__(self, exports_dir: Path, out_dir: Path, on_event: Callable[[str], None]) -> None:
        self.exports_dir = exports_dir
        self.out_dir = out_dir
        self.on_event = on_event

    def scan(self, live: Collector | None) -> int:
        """Importa os arquivos novos. Devolve quantos foram importados."""
        if not self.exports_dir.exists():
            return 0
        done = 0
        for f in sorted(self.exports_dir.glob("banco_*.json")):
            try:
                character, items = read_export(f)
            except (OSError, ValueError) as e:
                self.on_event(f"Não consegui ler {f.name}: {e}")
                self._archive(f, "com_erro")
                continue
            if live is not None and (live.character in (None, character)):
                if live.character is None and character:
                    live.character = character
                live.sections.pop("bank", None)
                live._add_items("bank", items, "script do Skua")
                target = "captura ao vivo"
            else:
                target = str(merge_into_capture(self.out_dir, character, items))
            self.on_event(f"Banco importado do Skua: {len(items)} itens ({character or '?'}) -> {target}")
            self._archive(f, "importados")
            done += 1
        return done

    def _archive(self, f: Path, sub: str) -> None:
        dest = self.exports_dir / sub
        dest.mkdir(exist_ok=True)
        try:
            shutil.move(str(f), dest / f.name)
        except OSError:
            pass
