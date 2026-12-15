"""AQW Infos como aplicativo de janela (WebView2), sem navegador.

O servidor local continua existindo, mas só dentro do app: escuta em
127.0.0.1 numa porta livre e fecha junto com a janela.
Inclui o Overlay In-Game (janela sem borda, sempre por cima, veja _Overlay).
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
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
OVERLAY_NAME = "AQW Infos Overlay"

# Constantes Windows para overlay
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000
GWL_EXSTYLE = -20
LWA_ALPHA = 0x00000002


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

    # Janela principal
    window = webview.create_window(
        APP_NAME, f"http://127.0.0.1:{port}/",
        width=1280, height=820, min_size=(900, 600), background_color="#0E0F14",
    )
    overlay = _Overlay(app.state.overlay_config, port)

    def on_closed():
        overlay.stop()
        app.state.session.stop()
        server.should_exit = True

    window.events.closed += on_closed
    # overlay.run roda numa thread própria depois que a interface sobe
    webview.start(overlay.run, private_mode=False, storage_path=str(out_dir.parent / "webview"))


class _Overlay:
    """Janela do Overlay In-Game: sem borda, sempre por cima, cliques passam para o jogo
    (segure Alt para clicar/arrastar). Segue a config do servidor (/api/overlay/config)."""

    HEIGHT = 400

    def __init__(self, config, port: int) -> None:
        self.config = config
        self.port = port
        self.window = None
        self.visible = False
        self.hwnd = 0
        self.applied: tuple | None = None
        self.ticks = 0
        self._stop = threading.Event()
        if sys.platform == "win32":
            u = ctypes.windll.user32
            u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            u.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
            u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
            u.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
            u.FindWindowW.restype = wt.HWND

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception:
                traceback.print_exc()
            self._stop.wait(0.08)  # rápido o bastante para o Alt responder na hora

    def stop(self) -> None:
        self._stop.set()
        if self.window:
            try:
                self.window.destroy()  # senão a janela escondida segura o app aberto
            except Exception:
                pass

    def _tick(self) -> None:
        cfg = self.config.get()
        if cfg.get("enabled") and not self.visible:
            self._show(cfg)
        elif not cfg.get("enabled") and self.visible:
            self.window.hide()
            self.visible = False
        if not self.visible:
            return
        self._apply(cfg)
        self.ticks += 1
        if self.ticks % 25 == 0:  # ~2s: guarda a posição se o overlay foi arrastado
            try:
                x, y = self.window.x, self.window.y
                if (x, y) != (cfg.get("x"), cfg.get("y")):
                    self.config.update({"x": x, "y": y})
            except Exception:
                pass

    def _show(self, cfg: dict) -> None:
        if self.window is None:
            self.window = webview.create_window(
                OVERLAY_NAME, f"http://127.0.0.1:{self.port}/overlay.html",
                width=int(cfg.get("width") or 320), height=self.HEIGHT,
                x=int(cfg.get("x") or 50), y=int(cfg.get("y") or 50),
                frameless=True, easy_drag=True, on_top=True, focus=False,
                background_color="#0E0F14",  # o pywebview só aceita #RRGGBB (sem transparência)
            )
            self.window.events.shown.wait(10)
        else:
            self.window.show()
        self.hwnd = ctypes.windll.user32.FindWindowW(None, OVERLAY_NAME) if sys.platform == "win32" else 0
        self.applied = None  # reaplica estilo/opacidade
        self.visible = True

    def _apply(self, cfg: dict) -> None:
        alt = sys.platform == "win32" and bool(ctypes.windll.user32.GetAsyncKeyState(0x12) & 0x8000)  # VK_MENU
        passthrough = bool(cfg.get("click_through", True)) and not alt
        opacity = max(0.3, min(1.0, float(cfg.get("opacity") or 0.9)))
        width = int(cfg.get("width") or 320)
        want = (passthrough, opacity, width)
        if want == self.applied:
            return
        if self.applied is None or self.applied[2] != width:
            try:
                self.window.resize(width, self.HEIGHT)
            except Exception:
                pass
        if self.hwnd:
            u = ctypes.windll.user32
            style = u.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE) | WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_NOACTIVATE
            style = style | WS_EX_TRANSPARENT if passthrough else style & ~WS_EX_TRANSPARENT
            u.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, style)
            u.SetLayeredWindowAttributes(self.hwnd, 0, int(opacity * 255), LWA_ALPHA)
        self.applied = want


if __name__ == "__main__":
    main()
