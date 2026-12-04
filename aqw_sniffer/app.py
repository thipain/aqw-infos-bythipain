"""App local: servidor web + captura passiva.

Uso (PowerShell, na pasta sniffer):
    .\\.venv\\Scripts\\python -m aqw_sniffer.app
Abre http://127.0.0.1:8765 no navegador.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import json
import re
import threading
import time
import webbrowser
from collections import deque
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .analysis import analyze, diff, faction_list
from .badges import CHARPAGE_TTL, charpage_cache, charpage_image, fetch_badges, fetch_charpage
from .bank_import import BankImporter, default_exports_dir
from .collector import Collector
from .planner import Planner, norm_name
from .translate import Translator
from .wiki import WikiClient, bundled_packs

WEB_DIR = Path(__file__).parent / "web"
HOST, PORT = "127.0.0.1", 8765


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return True


def npcap_admin_only() -> bool:
    """True se o Npcap foi instalado com "Restrict Npcap driver's access to Administrators only"."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\npcap\Parameters") as k:
            return bool(winreg.QueryValueEx(k, "AdminOnly")[0])
    except OSError:
        return False


def admin_needed() -> bool:
    return npcap_admin_only() and not is_admin()


class CaptureSession:
    """Liga/desliga a captura e guarda o log de eventos para a interface."""

    def __init__(self, out_dir: Path) -> None:
        self.out_dir = out_dir
        self.lock = threading.RLock()
        self.events: deque[dict] = deque(maxlen=200)
        self.collector: Collector | None = None
        self.sniffer = None
        self.error: str | None = None
        self.clients: list[str] = []
        self.imports = 0  # muda quando um banco do Skua é importado (a interface recarrega)
        self.importer = BankImporter(default_exports_dir(), out_dir, self._event)
        threading.Thread(target=self._watch_exports, daemon=True).start()

    def _watch_exports(self) -> None:
        while True:
            try:
                with self.lock:
                    live = self.collector if self.running else None
                    if self.importer.scan(live):
                        self.imports += 1
            except Exception as e:
                self._event(f"Erro ao importar banco: {e}")
            time.sleep(2)

    def _event(self, text: str) -> None:
        with self.lock:
            self.events.append({"t": datetime.now().strftime("%H:%M:%S"), "text": text})
            if text.startswith("AQW detectado:"):
                self.clients.append(text.split(":", 1)[1].strip())

    def _handle(self, msg) -> None:
        with self.lock:
            if self.collector:
                self.collector.handle(msg)

    @property
    def running(self) -> bool:
        return self.sniffer is not None

    def start(self, debug: bool = False) -> None:
        with self.lock:
            if self.running:
                return
            self.error = None
            self.clients = []
            self.events.clear()
            self.collector = Collector(self.out_dir, on_event=self._event)
            if debug:
                self.collector.enable_debug_log()
        try:
            from .capture import Sniffer

            sniffer = Sniffer(on_message=self._handle, on_event=self._event)
            sniffer.start()
        except Exception as e:
            with self.lock:
                self.error = f"{e}. Instale o Npcap (npcap.com) sem marcar a opção de restringir a administradores."
                self.collector = None
            raise
        with self.lock:
            self.sniffer = sniffer
        self._event("Aguardando o AQW... Se o jogo já estava aberto, relogue o personagem.")

    def stop(self) -> str | None:
        with self.lock:
            sniffer, col = self.sniffer, self.collector
            self.sniffer = None
        if sniffer:
            r = sniffer.reasm
            if r.gaps or r.pending_bytes():
                self._event(
                    f"Diagnóstico: {r.gaps} pacote(s) perdido(s), "
                    f"{r.pending_bytes()} bytes aguardando pedaços que não chegaram."
                )
            threading.Thread(target=sniffer.stop, daemon=True).start()
        saved = None
        if col:
            with self.lock:
                if col.sections:
                    saved = str(col.save())
                col.close()
        self._event("Captura encerrada." + (f" Salva em {saved}" if saved else ""))
        return saved

    def status(self) -> dict:
        with self.lock:
            col = self.collector
            return {
                "running": self.running,
                "adminNeeded": admin_needed(),
                "error": self.error,
                "character": col.character if col else None,
                "counts": col.status() if col else {},
                "imports": self.imports,
                "exportsDir": str(self.importer.exports_dir),                "clients": list(dict.fromkeys(self.clients)),
                "events": list(self.events),
            }

    def live_sections(self) -> dict | None:
        with self.lock:
            col = self.collector
            if not col or not col.sections:
                return None
            return {"character": col.character, "captured_at": "ao vivo",
                    "sections": {s: list(v.values()) for s, v in col.sections.items()},
                    "player": dict(col.player), "factions": list(col.factions)}

    def farm(self) -> dict:
        with self.lock:
            col = self.collector
            if not col:
                return {"active": False, "running": self.running}
            return {**col.farm.summary(col.inventory_qty), "running": self.running}

    def farm_reset(self) -> None:
        with self.lock:
            if self.collector:
                self.collector.farm.reset()


def create_app(out_dir: Path, debug: bool = False) -> FastAPI:
    app = FastAPI(title="AQW Infos")
    session = CaptureSession(out_dir)

    @app.middleware("http")
    async def no_stale_assets(request, call_next):
        # Sem isso o WebView/navegador guarda o JS/CSS antigo depois de atualizar o app.
        resp = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    def _safe_path(rel: str) -> Path:
        path = (out_dir / rel).resolve()
        if out_dir.resolve() not in path.parents or path.suffix != ".json":
            raise HTTPException(404)
        if not path.exists():
            raise HTTPException(404)
        return path

    @app.get("/api/status")
    def status():
        return session.status()

    @app.post("/api/capture/start")
    def start():
        try:
            session.start(debug=debug)
        except Exception:
            pass
        return session.status()

    @app.post("/api/capture/stop")
    def stop():
        saved = session.stop()
        return {**session.status(), "saved": saved}

    captures_meta: dict[Path, tuple[float, dict | None]] = {}

    @app.get("/api/captures")
    def captures():
        # Cada captura tem o banco inteiro (MBs): o resumo de cada arquivo só é lido de novo se ele mudou.
        out = []
        if out_dir.exists():
            files = [(f, f.stat().st_mtime) for f in out_dir.glob("*/captura_*.json")]
            for f, mtime in sorted(files, key=lambda x: -x[1]):
                cached = captures_meta.get(f)
                if not cached or cached[0] != mtime:
                    try:
                        meta = json.loads(f.read_text(encoding="utf-8"))
                        info = {"path": f.relative_to(out_dir).as_posix(), "character": meta.get("character"),
                                "capturedAt": meta.get("captured_at"), "counts": meta.get("counts", {})}
                    except Exception:
                        info = None
                    captures_meta[f] = cached = (mtime, info)
                if cached[1]:
                    out.append(cached[1])
        return out

    def _load(path: str | None) -> dict:
        if path:
            return json.loads(_safe_path(path).read_text(encoding="utf-8"))
        live = session.live_sections()
        if not live:
            raise HTTPException(404, "Nenhuma captura em andamento")
        return live

    def _profile(character: str | None, data: dict) -> dict:
        """Gold/espaços e reputação da própria captura; se faltar, da captura mais recente que tiver."""
        player, factions = data.get("player") or {}, data.get("factions") or []
        if (player and factions) or not character:
            return {"player": player, "factions": factions}
        folder = out_dir / re.sub(r"[^\w\-]", "_", character)
        for f in sorted(folder.glob("captura_*.json"), key=lambda p: -p.stat().st_mtime):
            try:
                other = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            player = player or other.get("player") or {}
            factions = factions or other.get("factions") or []
            if player and factions:
                break
        return {"player": player, "factions": factions}

    analysis_cache: dict[str, tuple[tuple, bytes]] = {}

    @app.get("/api/capture")
    def capture(path: str | None = None):
        # A análise de uma captura salva só muda se algum arquivo do personagem mudar; o JSON vai
        # pronto (o conversor genérico do FastAPI levava quase 1 s para os ~1 MB de itens).
        stamp = None
        if path:
            folder = _safe_path(path).parent
            stamp = tuple(sorted((f.name, f.stat().st_mtime) for f in folder.glob("captura_*.json")))
            hit = analysis_cache.get(path)
            if hit and hit[0] == stamp:
                return Response(hit[1], media_type="application/json")
        data = _load(path)
        character = data.get("character")
        prof = _profile(character, data)
        body = json.dumps({"character": character, "capturedAt": data.get("captured_at"),
                           **analyze(data.get("sections", {}), prof["player"], prof["factions"])},
                          ensure_ascii=False).encode("utf-8")
        if path:
            analysis_cache.clear()  # guarda só a última (é a que está na tela)
            analysis_cache[path] = (stamp, body)
        return Response(body, media_type="application/json")

    @app.get("/api/diff")
    def capture_diff(a: str, b: str | None = None):
        old, new = _load(a), _load(b)
        return {"from": old.get("captured_at"), "to": new.get("captured_at"),
                **diff(old.get("sections", {}), new.get("sections", {}), old, new)}

    @app.get("/api/farm")
    def farm():
        return session.farm()

    @app.post("/api/farm/reset")
    def farm_reset():
        session.farm_reset()
        return session.farm()

    wiki = WikiClient(out_dir.parent / "wiki-cache")
    wiki.load_packs(bundled_packs(wiki.dir))
    plan_jobs: dict[tuple, dict] = {}
    plan_lock = threading.Lock()

    def _plan_inputs(path: str | None) -> tuple[dict[str, int], dict[str, int], int | None]:
        owned: dict[str, int] = {}
        factions: dict[str, int] = {}
        level = None
        try:
            data = _load(path)
            for lst in data.get("sections", {}).values():
                for it in lst:
                    k = norm_name(it.get("sName") or "")
                    owned[k] = owned.get(k, 0) + int(it.get("iQty") or 0)
            prof = _profile(data.get("character"), data)
            for f in faction_list(prof["factions"]):
                factions[f["name"]] = f["rank"]
            level = (prof["player"] or {}).get("level")
            if level is None and data.get("character"):
                # Capturas antigas não guardam o nível: usa o do CharPage, se já foi buscado.
                cp = out_dir / re.sub(r"[^\w\-]", "_", data["character"]) / "charpage.json"
                try:
                    level = int(json.loads(cp.read_text(encoding="utf-8")).get("level") or 0) or None
                except (OSError, ValueError):
                    pass
        except HTTPException:
            pass  # sem captura: planeja mesmo assim, sem marcar o que tem
        return owned, factions, level

    @app.get("/api/plan")
    def plan(q: str = "", slug: str | None = None, path: str | None = None):
        """A árvore inteira pode ler centenas de páginas na primeira vez: roda em segundo plano
        e a interface pergunta de novo até ficar pronta (mostrando quantas páginas já leu)."""
        key = (q.strip().lower()[:200], slug, path)
        with plan_lock:
            job = plan_jobs.get(key)
            if not job:
                job = {"done": False, "pages": 0, "result": None}
                plan_jobs[key] = job
                owned, factions, level = _plan_inputs(path)

                def work(job=job, owned=owned, factions=factions, level=level):
                    try:
                        result = Planner(wiki).plan(q[:200], owned, factions, slug=slug, level=level,
                                                    progress=lambda n: job.update(pages=n))
                    except Exception as e:
                        result = {"error": "failed", "message": str(e)}
                    job.update(done=True, result=result)

                threading.Thread(target=work, daemon=True).start()
            if not job["done"]:
                return {"running": True, "pages": job["pages"]}
            plan_jobs.pop(key, None)
        if job["result"].get("error") == "failed":
            raise HTTPException(502, f"Não consegui montar o plano: {job['result']['message']}")
        return job["result"]

    dailies_file = out_dir / "dailies.json"

    @app.get("/api/dailies")
    def dailies_get():
        try:
            return json.loads(dailies_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"items": [], "weeklyDay": 1}

    @app.put("/api/dailies")
    def dailies_put(body: dict):
        doc = {"items": list(body.get("items") or [])[:300], "weeklyDay": int(body.get("weeklyDay") or 0) % 7}
        dailies_file.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        return doc

    @app.get("/api/badges/missing")
    def badges_missing(character: str):
        try:
            mine = fetch_badges(character, out_dir)
            catalog = wiki.badge_catalog()
        except LookupError as e:
            raise HTTPException(404, str(e))
        except Exception as e:
            raise HTTPException(502, f"Não consegui montar a lista: {e}")
        have = {norm_name(b.get("title") or "") for b in mine.get("badges", [])}
        missing = [b for b in catalog if norm_name(b["title"]) not in have]
        return {"total": len(catalog), "have": len(catalog) - len(missing), "missing": missing}

    @app.get("/api/badges/howto")
    def badge_howto(slug: str):
        if not re.fullmatch(r"charpage:\d{1,5}", slug):
            raise HTTPException(404, "Conquista sem página na wiki")
        try:
            info = wiki.badge_howto(slug)
        except Exception as e:
            raise HTTPException(502, f"Não consegui falar com a AQW Wiki: {e}")
        if not info:
            raise HTTPException(404, "Página da conquista não encontrada")
        texts = [info["requirements"], info["notes"]]
        try:
            info["requirementsPt"], info["notesPt"] = translator.translate_many(texts)
        except Exception:
            info["requirementsPt"], info["notesPt"] = texts
        return info

    charpage_refreshing: set[str] = set()

    @app.get("/api/charpage")
    def charpage(character: str, refresh: bool = False):
        # Abre na hora com o que já foi buscado; se estiver velho, atualiza em segundo plano
        # (a próxima abertura já vem com o visual novo).
        cached = None if refresh else charpage_cache(character, out_dir)
        if cached and "key" not in cached:
            cached = None  # cache de versão antiga, sem a chave do visual
        if cached:
            if time.time() - cached.get("ts", 0) > CHARPAGE_TTL and character not in charpage_refreshing:
                charpage_refreshing.add(character)

                def bg():
                    try:
                        fetch_charpage(character, out_dir, force=True)
                    except Exception:
                        pass
                    finally:
                        charpage_refreshing.discard(character)

                threading.Thread(target=bg, daemon=True).start()
            return cached
        try:
            return fetch_charpage(character, out_dir, force=refresh)
        except LookupError as e:
            raise HTTPException(404, str(e))
        except Exception as e:
            raise HTTPException(502, f"Não consegui falar com o CharPage: {e}")

    @app.get("/api/charpage/image")
    def charpage_image_get(character: str):
        f = charpage_image(character, out_dir)
        if not f.exists():
            raise HTTPException(404)
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})

    @app.put("/api/charpage/image")
    def charpage_image_put(character: str, body: dict):
        """A interface desenha o personagem uma vez (Ruffle escondido) e manda a foto para guardar."""
        cp = charpage_cache(character, out_dir)
        m = re.match(r"^data:image/jpeg;base64,([A-Za-z0-9+/=]+)$", str(body.get("data") or ""))
        if not cp or not m or not cp.get("key") or body.get("key") != cp.get("key"):
            raise HTTPException(400, "Imagem inválida ou de outro visual")
        raw = base64.b64decode(m.group(1))
        if len(raw) > 3_000_000:
            raise HTTPException(413)
        charpage_image(character, out_dir).write_bytes(raw)
        cp["imageKey"] = cp["key"]
        (charpage_image(character, out_dir).with_name("charpage.json")).write_text(
            json.dumps(cp, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True}

    @app.get("/api/events")
    def events():
        return wiki.events_status()

    @app.post("/api/events")
    def events_build():
        wiki.build_events()
        return wiki.events_status()

    translator = Translator(out_dir / "traducoes.json")

    @app.post("/api/translate")
    def translate(body: dict):
        text = str(body.get("text") or "")[:5000]
        try:
            return {"text": translator.translate(text)}
        except Exception as e:
            raise HTTPException(502, f"Tradutor indisponível: {e}")

    @app.post("/api/translate-many")
    def translate_many(body: dict):
        texts = [str(t)[:5000] for t in (body.get("texts") or [])][:500]
        return {"texts": translator.translate_many(texts)}

    @app.get("/api/badges")
    def badges(character: str, refresh: bool = False):
        try:
            return fetch_badges(character, out_dir, force=refresh)
        except LookupError as e:
            raise HTTPException(404, str(e))
        except Exception as e:
            raise HTTPException(502, f"Não consegui falar com o CharPage: {e}")


    @app.get("/api/wiki/search")
    def wiki_search(q: str, exact: bool = False):
        return {"results": wiki.search(q[:200], exact=exact), "index": wiki.index_status()}

    @app.get("/api/wiki/page")
    def wiki_page(slug: str):
        try:
            page = wiki.page(slug[:300])
        except Exception as e:
            raise HTTPException(502, f"Não consegui falar com a AQW Wiki: {e}")
        if not page:
            raise HTTPException(404, "Página não encontrada na wiki")
        return page

    @app.get("/api/wiki/index")
    def wiki_index():
        try:
            wiki.ensure_titles()
        except Exception:
            pass  # sem internet: mostra o que tiver
        return wiki.index_status()

    @app.post("/api/wiki/index")
    def wiki_index_build():
        wiki.build_quest_index()
        return wiki.index_status()

    @app.get("/")
    def index():
        return FileResponse(WEB_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
    app.state.session = session
    return app


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser(prog="aqw_sniffer.app")
    ap.add_argument("--out", default="capturas")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--port", type=int, default=PORT)
    args = ap.parse_args()

    app = create_app(Path(args.out).resolve(), debug=args.debug)
    url = f"http://{HOST}:{args.port}"
    print(f"AQW Infos rodando em {url}  (Ctrl+C para sair)")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        uvicorn.run(app, host=HOST, port=args.port, log_level="warning")
    finally:
        app.state.session.stop()


if __name__ == "__main__":
    main()
