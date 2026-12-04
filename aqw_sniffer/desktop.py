"""AQW Infos como aplicativo de janela (WebView2), sem navegador.

O servidor local continua existindo, mas só dentro do app: escuta em
127.0.0.1 numa porta livre e fecha junto com a janela.
"""
from __future__ import annotations

import argparse
import ctypes
import os
import socket
import sys
import threading
import time
import traceback
from pathlib import Path

import uvicorn
import webview

from .app import create_app
from .bank_import import _documents_dir

APP_NAME = "AQW Infos"


def default_data_dir() -> Path:
    return _documents_dir() / APP_NAME / "capturas"


def _bundle_dir() -> Path:
    """Pasta dos arquivos que vão junto do app (no .exe, a pasta temporária do PyInstaller)."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def _install_skua_script() -> None:
    """Deixa o script do Skua em Documentos\\AQW Infos, fácil de achar no Skua."""
    src = _bundle_dir() / "skua" / "AQWInfos_ExportarBanco.cs"
    dst = _documents_dir() / APP_NAME / src.name
    try:
        if src.exists() and (not dst.exists() or dst.read_bytes() != src.read_bytes()):
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(src.read_bytes())
    except OSError:
        pass


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_until_up(port: int, timeout: float = 15) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def _log_file() -> Path:
    return _documents_dir() / APP_NAME / "aqw-infos.log"


def _redirect_output() -> None:
    """No .exe sem console, sys.stdout/stderr são None; manda tudo para um arquivo de log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        path = _log_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        f = open(path, "w", encoding="utf-8", buffering=1)
    except OSError:
        f = open(os.devnull, "w")
    if sys.stdout is None:
        sys.stdout = f
    if sys.stderr is None:
        sys.stderr = f


def _show_error(text: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10)
    except Exception:
        pass


def main() -> None:
    _redirect_output()
    try:
        _run()
    except SystemExit:
        raise
    except BaseException:
        traceback.print_exc()
        sys.stderr.flush()
        _show_error(f"O AQW Infos não conseguiu abrir.\n\nDetalhes em:\n{_log_file()}")
        raise SystemExit(1)


def _run() -> None:
    ap = argparse.ArgumentParser(prog="aqw-infos")
    ap.add_argument("--out", default=None, help="pasta das capturas")
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()

    if sys.platform == "win32":
        # Ícone próprio na barra de tarefas (senão o Windows agrupa como "python").
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("aqwinfos.app")
        except Exception:
            pass

    out_dir = Path(args.out).resolve() if args.out else default_data_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    _install_skua_script()
    app = create_app(out_dir, debug=args.debug)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", log_config=None))
    threading.Thread(target=server.run, daemon=True).start()
    if not _wait_until_up(port):
        _show_error(f"O servidor interno não subiu.\n\nDetalhes em:\n{_log_file()}")
        raise SystemExit(1)

    window = webview.create_window(
        APP_NAME, f"http://127.0.0.1:{port}/",
        width=1280, height=820, min_size=(900, 600), background_color="#0E0F14",
    )

    def on_closed():
        app.state.session.stop()
        server.should_exit = True

    window.events.closed += on_closed
    webview.start(private_mode=False, storage_path=str(out_dir.parent / "webview"))


if __name__ == "__main__":
    main()
