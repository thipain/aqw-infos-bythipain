"""App local: servidor web + captura passiva.

Uso (PowerShell, na pasta sniffer):
    .\\.venv\\Scripts\\python -m aqw_sniffer.app
Abre http://127.0.0.1:8765 no navegador.
"""
from __future__ import annotations

import argparse
import base64
import csv
import ctypes
import io
import json
import re
import threading
import time
import webbrowser
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .analysis import (BOOST_LABELS, CLASS_RANKS, SLOT_LABELS, analyze, best_gear, class_rank, diff,
                       faction_list, normalize, owned, parse_boosts, slot_of)
from .badges import CHARPAGE_TTL, charpage_cache, charpage_image, fetch_badges, fetch_charpage
from .bank_import import BankImporter, default_exports_dir
from .characters import Characters
from .collector import Collector
from . import diagnostics
from .discard import check_inventory
from .forge import Forge
from . import classes as class_guide
from . import ultras as ultra_guide
from .planner import Planner, norm_name
from .translate import Translator
from .wiki import WikiClient, bundled_packs

# Helper para formatação de números (Python equivalent of JS fmt)
def fmt(n: int | float) -> str:
    try:
        return f"{int(n):,}".replace(",", ".")
    except Exception:
        return str(n)

# ============================================================
# Fase 1: Dicionário de tooltips, onboarding, legendas, busca !
# ============================================================

TOOLTIPS = {
    # HUD
    "hud-level": "Nível atual do personagem. Vem do pacote initUserData no login.",
    "hud-xp": "Experiência atual / XP para o próximo nível. Atualiza ao matar monstros.",
    "hud-gold": "Gold total do personagem (no inventário).",
    "hud-ac": "AdventureCoins da conta.",
    "hud-bag": "Espaços usados / total no inventário.",
    "hud-bank": "Espaços usados / total no banco.",
    "hud-house": "Espaços usados / total na casa.",

    # Farm ao vivo
    "farm-kills": "Monstros mortos nesta sessão de farm.",
    "farm-goldhr": "Gold ganho por hora (média da sessão atual).",
    "farm-exphr": "Experiência ganha por hora.",
    "farm-cphr": "Class Points ganhos por hora.",
    "farm-rephr": "Reputação ganha por hora (soma de todas as facções).",
    "farm-dropshr": "Drops únicos observados por hora.",
    "farm-qph": "Quests concluídas por hora.",
    "farm-elapsed": "Tempo decorrido desde o início da sessão (ou último 'Nova sessão').",
    "farm-current-class": "Classe equipada no momento.",
    "farm-class-rank": "Rank atual da classe equipada (1 a 10).",
    "farm-class-cp": "Class Points acumulados na classe atual.",
    "farm-next-rank": "Class Points que faltam para o próximo rank da classe.",
    "farm-next-eta": "Tempo estimado para o próximo rank, no ritmo atual.",
    "farm-rep-name": "Nome da facção.",
    "farm-rep-rank": "Rank atual da facção.",
    "farm-rep-rep": "Pontos de reputação atuais / necessários para o próximo rank.",
    "farm-rep-next": "Reputação que falta para o próximo rank.",
    "farm-rep-eta": "Tempo estimado para o próximo rank da facção.",
    "farm-gear-key": "Tipo de bônus (gold, exp, cp, rep, dmgall).",
    "farm-gear-current": "Soma dos bônus que você tem equipado AGORA.",
    "farm-gear-best": "Melhor soma possível com o que você tem no inventário/banco.",
    "farm-gear-swaps": "Itens que dariam mais bônus se equipados no lugar do atual.",
    "farm-quest-name": "Nome da quest aceita.",
    "farm-quest-progress": "Quantidade atual / necessária para completar.",
    "farm-quest-rate": "Quantos itens da quest você ganha por hora (observado).",
    "farm-quest-eta": "Tempo estimado para completar a quest no ritmo atual.",
    "farm-item-name": "Nome do item que dropou.",
    "farm-item-qty": "Quantidade que você tem agora (inventário + banco).",
    "farm-item-rate": "Drops por hora observados nesta sessão.",
    "farm-item-chance": "Chance observada: ~1 drop a cada N kills.",
    "farm-item-cap": "Aviso: item no limite de quantidade (stack cap).",
    "farm-done-name": "Quest concluída nesta sessão.",
    "farm-done-time": "Hora em que a quest foi entregue.",
    "farm-map-name": "Nome do mapa onde você farmou.",
    "farm-map-time": "Tempo total farmado neste mapa (todas as sessões).",
    "farm-map-kills": "Kills totais neste mapa.",
    "farm-map-goldhr": "Gold/hora médio neste mapa.",
    "farm-map-exphr": "XP/hora médio neste mapa.",
    "farm-map-cphr": "CP/hora médio neste mapa.",
    "farm-map-rephr": "Rep/hora médio neste mapa.",

    # Planejador
    "plan-target": "Item alvo que você quer conseguir.",
    "plan-tree": "Árvore completa: merges, quests, materiais e onde cada um vem.",
    "plan-gather": "Soma total de cada material (ex.: 7 merges × 4 Gold Voucher = 28).",
    "plan-order": "Ordem das quests; marque as que já fez para ajustar o plano.",
    "plan-have": "Itens que você já tem (inventário + banco + casa).",
    "plan-bank": "Itens que estão no banco (quests só contam inventário).",
    "plan-missing": "Itens que faltam, com onde dropar/comprar.",
    "plan-level": "Level necessário para a quest/merge.",
    "plan-rep": "Rank de reputação necessário.",

    # Dailies
    "daily-name": "Nome da daily/weekly/monthly.",
    "daily-freq": "Frequência: diária (reset meia-noite NY), semanal (dia escolhido), mensal.",
    "daily-done": "Marcada como feita hoje/semana/mês.",
    "daily-board": "Busca as quests da Daily Quest Board na wiki.",

    # Equipamento
    "gear-slot": "Espaço do equipamento (Weapon, Armor, Cape, Helm, Pet, etc.).",
    "gear-best": "Melhor item que você tem para este bônus neste espaço.",
    "gear-current": "Bônus do item que está equipado agora.",
    "gear-swap": "Trocar para este item daria mais bônus.",

    # Limpeza
    "cleanup-group": "Grupo de decisão: Pode descartar / Só volta no evento / Pensar duas vezes / Conferir antes / Não descarte.",
    "cleanup-rare": "Rare = nunca descartar (marcado na wiki).",
    "cleanup-seasonal": "Seasonal = só volta no evento correspondente.",
    "cleanup-pseudo": "Pseudo-Rare = volta, mas pode demorar ou ter requisitos.",
    "cleanup-ac": "Item de AC = custa dinheiro real.",
    "cleanup-member": "Só para membros ativos.",
    "cleanup-source": "Onde o item vem (drop, shop, merge, quest reward).",
    "cleanup-plan": "Itens dos seus planos ativos (Planejador) são protegidos.",

    # Sazonais
    "seasonal-event": "Evento do mês (ex.: Frostval, Mogloween, Birthday).",
    "seasonal-last": "Último mês em que o evento esteve ativo (padrão histórico).",
    "seasonal-return": "Próximo mês provável de retorno.",
    "seasonal-rares": "Seus itens Rare/Sazonal ligados a este evento.",

    # Wiki
    "wiki-search": "Busca por nome exato ou parcial (quest, item, monstro, NPC, local).",
    "wiki-page": "Conteúdo da página da wiki (requisitos, drops, recompensas, localização).",
    "wiki-translate": "Traduz o texto selecionado para português.",

    # Captura
    "capture-start": "Inicia a escuta passiva do tráfego de rede (precisa Npcap).",
    "capture-stop": "Para a captura e salva o JSON em capturas/<personagem>/.",
    "capture-live": "Dados ao vivo da captura em andamento.",
    "capture-debug": "Log de mensagens do servidor (sem senha/token) para depuração.",
    "capture-skua": "Script do Skua para exportar o banco (HTTPS api/char/bank).",

    # Geral
    "global-search": "Busca rápida: seus itens, telas, planejar item, buscar na wiki. Atalhos: !farm, !plan, !clean, !daily, !wiki.",
    "theme-select": "Tema visual: Dage (escuro vermelho), Nulgath (escuro verde), Drakath (escuro roxo), Artix (claro dourado).",
    "overlay": "Overlay In-Game: janela pequena sempre por cima do jogo com farm, classe, quests e objetivo (Alt+O).",
    "nav-items": "Tudo o que você tem: inventário, banco e casa, com filtros.",
    "nav-reputation": "Rank de cada facção e quanto falta para o próximo.",
    "nav-badges": "Conquistas (badges) que ainda faltam na sua conta.",
    "nav-classes": "Qual classe sua usar para farm, solo, suporte e ultra, e se o enhancement está certo.",
    "nav-ultras": "Todos os Ultra bosses: classes recomendadas, quais você já tem e o passo a passo de cada luta.",
    "nav-history": "O que mudou entre duas capturas (itens ganhos e perdidos).",
    "onboarding": "Assistente de primeira execução: detecta AQW, orienta captura, roda script Skua, escolhe objetivo.",
}

# Legenda visual unificada (cores + ícones + significados)
LEGEND_ITEMS = [
    {"key": "gain", "label": "Ganho / Pronto", "color": "var(--green)", "icon": "✓", "desc": "Valor positivo, quest pronta, material completo"},
    {"key": "partial", "label": "Parcial / Quase lá", "color": "var(--orange)", "icon": "◐", "desc": "Progresso entre 50-99%, material acima de 80% do necessário"},
    {"key": "missing", "label": "Falta / Atenção", "color": "var(--red)", "icon": "✕", "desc": "Valor zero, quest não iniciada, material abaixo de 50%"},
    {"key": "neutral", "label": "Neutro / Info", "color": "var(--blue)", "icon": "ℹ", "desc": "Dado informativo, sem julgamento de bom/ruim"},
    {"key": "rare", "label": "Rare (não descarte)", "color": "var(--purple)", "icon": "★", "desc": "Item marcado como Rare na wiki — nunca vai para 'Pode descartar'"},
    {"key": "seasonal", "label": "Sazonal (volta no evento)", "color": "var(--alt)", "icon": "♻", "desc": "Item Seasonal — só obtível durante o evento correspondente"},
    {"key": "ac", "label": "Item de AC", "color": "var(--gold)", "icon": "$", "desc": "Custa AdventureCoins (dinheiro real)"},
    {"key": "member", "label": "Só Member", "color": "var(--heading)", "icon": "◆", "desc": "Requer assinatura ativa"},
    {"key": "plan", "label": "Protegido por plano", "color": "var(--accent)", "icon": "🔒", "desc": "Material do seu objetivo fixado ou Planejador — não entra em 'Pode descartar'"},
]

# Passos do onboarding (wizard primeira execução)
ONBOARDING_STEPS = [
    {"id": "welcome", "title": "Bem-vindo ao AQW Infos", "text": "Este assistente vai te guiar na configuração inicial. Leva menos de 2 minutos."},
    {"id": "npcap", "title": "Npcap instalado?", "text": "O app precisa do Npcap (modo WinPcap API-compatible, SEM 'Restrict to Administrators').\n\nSe já instalou, clique em Continuar. Senão, abra npcap.com, instale e volte aqui.", "check": "npcap"},
    {"id": "aqw-open", "title": "AQW aberto?", "text": "Abra o AQW (qualquer cliente: launcher oficial, Ruffle/Aquastar, Skua, Grimoire) e entre no personagem.\n\nO inventário é capturado no LOGIN. Se já estava logado, faça relog.", "check": "aqw"},
    {"id": "capture", "title": "Iniciar captura", "text": "Vou iniciar a captura agora. Abra o Inventário, o Banco e a Casa no jogo.\n\nDepois clique em 'Próximo' para parar e salvar.", "action": "start_capture"},
    {"id": "skua", "title": "Banco via Skua (opcional)", "text": "Desde o cliente 5.0 o banco vem por HTTPS e a escuta não lê.\n\nNo Skua: carregue e rode o script <b>AQWInfos_ExportarBanco.cs</b> (ele fica em Documentos\\AQW Infos). O app importa automaticamente.", "check": "skua"},
    {"id": "goal", "title": "Escolha um objetivo (opcional)", "text": "Digite o nome de um item, classe ou arma que você quer farmar.\n\nExemplos: <i>Legion Revenant</i>, <i>Vampire Lord</i>, <i>Nulgath items</i>, <i>Rank 10 Evil</i>.\n\nIsso ativa o <b>Modo Objetivo Único</b>: o app filtra tudo e mostra só o que importa pra esse alvo.", "input": "goal"},
    {"id": "done", "title": "Pronto!", "text": "Tudo configurado. O app vai:\n• Monitorar farm ao vivo (gold, XP, drops, quests)\n• Avisar quando quest ficar pronta / material no limite\n• Mostrar tempo estimado pro seu objetivo\n• Proteger itens do seu plano na Limpeza\n\nBoa farm!"},
]

# Comandos de busca rápida (!comando)
SEARCH_COMMANDS = [
    {"trigger": "!farm", "aliases": ["!f"], "label": "Farm ao vivo", "desc": "Abre a aba Farm com estatísticas da sessão atual", "action": "tab:farm"},
    {"trigger": "!goal", "aliases": ["!g"], "label": "Objetivo Único", "desc": "Abre o Objetivo Único (ex.: !goal Legion Revenant)", "action": "tab:goal", "needs_query": True},
    {"trigger": "!plan", "aliases": ["!p"], "label": "Planejar item", "desc": "Abre o Planejador com o termo (ex.: !plan Legion Revenant)", "action": "tab:planner", "needs_query": True},
    {"trigger": "!clean", "aliases": ["!c"], "label": "Limpeza", "desc": "Abre a aba Limpeza (inventário + banco)", "action": "tab:cleanup"},
    {"trigger": "!daily", "aliases": ["!d"], "label": "Dailies", "desc": "Abre a aba Dailies com checklist do dia", "action": "tab:dailies"},
    {"trigger": "!wiki", "aliases": ["!w"], "label": "Buscar na Wiki", "desc": "Abre a Wiki e busca o termo (ex.: !wiki Legion Revenant)", "action": "tab:wiki", "needs_query": True},
    {"trigger": "!classes", "aliases": ["!cl"], "label": "Guia de classes", "desc": "Abre o Guia de classes (o que usar para farm, solo, suporte e ultra)", "action": "tab:classes"},
    {"trigger": "!ultras", "aliases": ["!ul"], "label": "Guia dos Ultras", "desc": "Abre o Guia dos Ultras (comps e como matar cada ultra boss)", "action": "tab:ultras"},
    {"trigger": "!gear", "aliases": ["!ge"], "label": "Equipamento", "desc": "Abre a aba Equipamento (melhores bônus)", "action": "tab:gear"},
    {"trigger": "!season", "aliases": ["!s", "!saz"], "label": "Sazonais", "desc": "Abre a aba Sazonais (eventos do mês)", "action": "tab:seasonal"},
    {"trigger": "!badges", "aliases": ["!b"], "label": "Conquistas", "desc": "Abre a aba Conquistas (badges que faltam)", "action": "tab:badges"},
    {"trigger": "!history", "aliases": ["!h"], "label": "Histórico", "desc": "Abre a aba Histórico (diff entre capturas)", "action": "tab:history"},
    {"trigger": "!capture", "aliases": ["!cap"], "label": "Captura", "desc": "Abre a aba Captura (iniciar/parar escuta)", "action": "tab:capture"},
    {"trigger": "!rep", "aliases": ["!r"], "label": "Reputação", "desc": "Abre a aba Reputação (ranks das facções)", "action": "tab:reputation"},
    {"trigger": "!items", "aliases": ["!i"], "label": "Meus itens", "desc": "Abre a aba Itens com filtro no termo (ex.: !items voucher)", "action": "tab:items", "needs_query": True},
    {"trigger": "!help", "aliases": ["!?"], "label": "Ajuda / Atalhos", "desc": "Mostra esta lista de comandos", "action": "help"},
]

WEB_DIR = Path(__file__).parent / "web"
HOST, PORT = "127.0.0.1", 8765

APP_VERSION = "2.1.0"  # igual à tag da release no GitHub (v2.1.0); o instalador usa a mesma
# Repositório "dono/nome" no GitHub para procurar atualização (vazio = não procura).
UPDATE_REPO = "thipain/aqw-infos-bythipain"


def _version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4]) or (0,)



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


class Dailies:
    """Checklist de dailies em dailies.json (a interface e a captura mexem no mesmo arquivo)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.Lock()
        self.rev = 0  # muda quando a captura marca uma daily sozinha (a interface recarrega)

    def read(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"items": [], "weeklyDay": 1}

    def write(self, body: dict) -> dict:
        doc = {"items": list(body.get("items") or [])[:300], "weeklyDay": int(body.get("weeklyDay") or 0) % 7}
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        return doc

    def mark_done(self, quest_name: str) -> str | None:
        """Marca a daily com o mesmo nome da quest entregue. Devolve o nome marcado."""
        key = norm_name(quest_name)
        if not key:
            return None
        with self.lock:
            doc = self.read()
            hit = next((i for i in doc.get("items", []) if norm_name(str(i.get("name") or "")) == key), None)
            if not hit:
                return None
            hit["doneAt"] = int(time.time() * 1000)
            self.path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
            self.rev += 1
            return hit["name"]

    def mark_boss(self, monster: str) -> str | None:
        """Marca o item com aquele boss (os semanais dos Ultras) quando ele morre com a captura ligada."""
        key = norm_name(monster)
        if not key:
            return None
        with self.lock:
            doc = self.read()
            hit = next((i for i in doc.get("items", []) if i.get("boss") and norm_name(str(i["boss"])) == key), None)
            if not hit:
                return None
            hit["doneAt"] = int(time.time() * 1000)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
            self.rev += 1
            return hit["name"]

    def add_ultra_weeklies(self, guide: dict) -> list[str]:
        """Põe na lista, como semanais, os Ultras de recompensa semanal do guia que ainda não estão lá."""
        with self.lock:
            doc = self.read()
            items = doc.setdefault("items", [])
            have = {norm_name(str(i.get("name") or "")) for i in items}
            added = []
            for n, b in enumerate(guide.get("bosses") or []):
                if b.get("status") != "weekly" or norm_name(b.get("name") or "") in have:
                    continue
                items.append({"id": f"u{int(time.time() * 1000):x}{n}", "name": b["name"], "slug": None, "quest": None,
                              "note": f"/join {b['join']}" if b.get("join") else "", "freq": "weekly",
                              "boss": b.get("boss") or b["name"], "doneAt": None})
                added.append(b["name"])
            if added:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
                self.rev += 1
            return added


FARM_KEYS = ("gold", "exp", "cp", "rep", "dmgall")


def _eta_min(left: float, per_hour: float) -> int | None:
    if left <= 0:
        return 0
    return round(left / per_hour * 60) if per_hour > 0 else None


class CaptureSession:
    """Liga/desliga a captura e guarda o log de eventos para a interface."""

    def __init__(self, out_dir: Path, dailies: Dailies | None = None) -> None:
        self.out_dir = out_dir
        self.dailies = dailies or Dailies(out_dir / "dailies.json")
        self.history_file = out_dir / "farm_sessions.json"
        self.on_farm_saved = None  # chamado com o resumo da sessão de farm guardada
        self.on_quest_done = None  # chamado com (personagem, nome da quest) ao entregar uma quest
        self.combat_file = out_dir / "combat_sessions.json"
        self.traffic: dict = {}   # mensagens do jogo vistas nesta captura (para o diagnóstico)
        self.started_at: float | None = None
        self._gear_cache: tuple[tuple, list[dict]] | None = None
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
            self.traffic[msg.direction] = self.traffic.get(msg.direction, 0) + 1
            self.traffic["last"] = time.time()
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
            self.traffic = {}
            self.started_at = time.time()
            self.collector = Collector(self.out_dir, on_event=self._event)
            self.collector.farm.on_quest_done = self._quest_done
            self.collector.combat.load_rules(ultra_guide.load_guide(self.out_dir.parent))
            self.collector.combat.on_boss_kill = self._boss_kill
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

    def _quest_done(self, _qid: int, name: str) -> None:
        marked = self.dailies.mark_done(name)
        if marked:
            self._event(f"Daily marcada como feita: {marked}")
        if self.on_quest_done:
            try:
                self.on_quest_done(self.collector.character if self.collector else None, name)
            except Exception:
                pass

    def _boss_kill(self, monster: str) -> None:
        self._event(f"Boss derrotado: {monster}")
        marked = self.dailies.mark_boss(monster)
        if marked:
            self._event(f"Semanal marcada como feita: {marked}")

    # ---------- combate ----------
    def combat(self) -> dict:
        with self.lock:
            col = self.collector
            if not col:
                return {"current": None, "fights": [], "byClass": [], "party": [], "alerts": [], "deaths": 0,
                        "running": self.running}
            return {**col.combat.summary(), "running": self.running}

    def combat_reset(self) -> None:
        with self.lock:
            if self.collector:
                self._save_combat()
                self.collector.combat.reset()

    def read_combat_history(self) -> list[dict]:
        try:
            data = json.loads(self.combat_file.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save_combat(self) -> None:
        """Guarda as lutas da sessão (por classe) para comparar o DPS entre sessões."""
        col = self.collector
        if not col:
            return
        fights = [f for f in col.combat.session_record() if f.get("damage")]
        if not fights:
            return
        entry = {"character": col.character, "date": datetime.now().isoformat(timespec="seconds"),
                 "fights": [{k: f.get(k) for k in ("class", "target", "sec", "damage", "dps", "maxHit", "critPct",
                                                    "missPct", "taken", "deaths")} for f in fights]}
        hist = self.read_combat_history()[-99:] + [entry]
        try:
            self.combat_file.write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    # ---------- histórico de sessões de farm ----------
    def read_history(self) -> list[dict]:
        try:
            data = json.loads(self.history_file.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save_farm_session(self) -> None:
        """Guarda a sessão de farm (com os números por mapa) antes de zerar ou parar."""
        col = self.collector
        if not col or not col.farm.started:
            return
        f = col.farm.summary()
        if not (f["kills"] or f["questsDone"]):
            return
        entry = {
            "character": col.character, "start": datetime.fromtimestamp(col.farm.started).isoformat(timespec="seconds"),
            "sec": f["elapsedSec"], "kills": f["kills"], "gold": f["gold"], "exp": f["exp"], "cp": f["cp"],
            "quests": f["questsDone"], "drops": f["drops"], "maps": f["maps"],
        }
        hist = self.read_history()[-199:] + [entry]
        try:
            self.history_file.write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
        if self.on_farm_saved:
            try:
                self.on_farm_saved(f)
            except Exception:
                pass

    def stop(self) -> str | None:
        with self.lock:
            sniffer, col = self.sniffer, self.collector
            self.sniffer = None
            try:
                self._save_farm_session()
            except Exception:
                pass
            try:
                self._save_combat()
            except Exception:
                pass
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
                "dailiesRev": self.dailies.rev,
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
            s = col.farm.summary(col.inventory_qty)
            return {**s, "running": self.running, "progress": self._progress(col, s), "gear": self._gear(col)}

    def farm_reset(self) -> None:
        with self.lock:
            if self.collector:
                self._save_farm_session()
                self.collector.farm.reset()

    @staticmethod
    def _progress(col: Collector, s: dict) -> dict:
        """Quanto falta para o próximo nível, rank da classe e rank das facções, no ritmo da sessão."""
        out: dict = {"level": None, "class": None, "factions": []}
        p = col.player
        if p.get("expToLevel") and p.get("level") is not None:
            left = max(0, int(p["expToLevel"]) - int(p.get("exp") or 0))
            out["level"] = {"level": p["level"], "exp": p.get("exp") or 0, "expToLevel": p["expToLevel"],
                            "left": left, "etaMin": _eta_min(left, s["expPerHour"]) if s["active"] else None}
        cur = next((c for c in s["classes"] if c["name"] == s.get("currentClass")), None)
        if cur:
            rank = class_rank(cur["now"])
            hours = max(s["elapsedSec"] / 3600, 1 / 60)
            per_h = cur["gained"] / hours if s["active"] else 0
            nxt = CLASS_RANKS[rank] if rank < 10 else None
            out["class"] = {"name": cur["name"], "cp": cur["now"], "rank": rank, "perHour": round(per_h, 1),
                            "nextLeft": None if nxt is None else nxt - cur["now"],
                            "nextEtaMin": None if nxt is None else _eta_min(nxt - cur["now"], per_h),
                            "maxLeft": max(0, CLASS_RANKS[9] - cur["now"]),
                            "maxEtaMin": _eta_min(CLASS_RANKS[9] - cur["now"], per_h)}
        facs = {f["name"]: f for f in faction_list(col.factions)}
        for r in s["rep"]:
            f = facs.get(r["name"])
            if not f:
                continue
            out["factions"].append({**r, "rank": f["rank"], "rep": f["rep"], "pct": f["pct"], "next": f["next"],
                                    "nextEtaMin": None if f["next"] is None else _eta_min(f["next"], r["perHour"]),
                                    "maxEtaMin": _eta_min(CLASS_RANKS[9] - f["rep"], r["perHour"])})
        return out

    def _gear(self, col: Collector) -> list[dict]:
        """Bônus equipados agora x o melhor que você tem para cada tipo de farm."""
        key = tuple(len(v) for v in col.sections.values())
        if not self._gear_cache or self._gear_cache[0] != key:
            items = [normalize(it, sec) for sec, lst in col.sections.items() if sec in ("inventory", "bank")
                     for it in lst.values()]
            self._gear_cache = (key, best_gear(items))
        best = {g["key"]: g for g in self._gear_cache[1]}
        if not best:
            return []
        worn = {slot: {b["key"]: b["pct"] for b in parse_boosts(it.get("sMeta"))} for slot, it in col.equipped_now().items()}
        names = {slot: it.get("sName") or "?" for slot, it in col.equipped_now().items()}
        out = []
        for k in FARM_KEYS:
            g = best.get(k)
            if not g:
                continue
            current = sum(v.get(k, 0) for v in worn.values())
            swaps = [{"slot": p["slot"], "slotLabel": p["slotLabel"], "name": p["item"]["name"], "pct": p["pct"],
                      "section": p["item"]["section"], "curPct": worn.get(p["slot"], {}).get(k, 0),
                      "curName": names.get(p["slot"])}
                     for p in g["picks"] if p["pct"] > worn.get(p["slot"], {}).get(k, 0)]
            out.append({"key": k, "label": BOOST_LABELS.get(k, g["label"]), "current": current, "best": g["total"],
                        "swaps": swaps})
        return out


def create_app(out_dir: Path, debug: bool = False) -> FastAPI:
    app = FastAPI(title="AQW Infos")
    dailies = Dailies(out_dir / "dailies.json")
    session = CaptureSession(out_dir, dailies)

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
            data = json.loads(_safe_path(path).read_text(encoding="utf-8"))
            return _fill_missing(data, _safe_path(path))
        live = session.live_sections()
        if not live:
            raise HTTPException(404, "Nenhuma captura em andamento")
        return _fill_missing(live, None)

    def _fill_missing(data: dict, own: Path | None) -> dict:
        """O inventário e a casa só chegam no login. Captura ligada com o jogo já aberto (ou só com o banco
        do Skua) fica sem eles: usa os da captura anterior mais recente do personagem que tiver, e avisa."""
        character = data.get("character")
        secs = data.setdefault("sections", {})
        missing = [s for s in ("inventory", "house", "bank") if not secs.get(s)]
        if not character or not missing:
            return data
        folder = out_dir / re.sub(r"[^\w\-]", "_", character)
        files = sorted(folder.glob("captura_*.json"), key=lambda p: -p.stat().st_mtime)
        filled = {}
        for f in files:
            if own is not None and f.resolve() == own.resolve():
                continue
            if not missing:
                break
            try:
                other = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            for s in list(missing):
                lst = [i for i in (other.get("sections") or {}).get(s) or [] if owned(i, s)]
                if lst:
                    secs[s] = lst
                    filled[s] = other.get("bank_imported_at") if s == "bank" and other.get("bank_imported_at") \
                        else other.get("captured_at")
                    missing.remove(s)
        if filled:
            data["filled"] = filled
        return data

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
        body = json.dumps({"character": character, "capturedAt": data.get("captured_at"), "filled": data.get("filled"),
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

    @app.get("/api/farm/history")
    def farm_history(character: str | None = None):
        """Sessões salvas somadas por mapa: quais mapas rendem mais por hora."""
        sessions = [h for h in session.read_history() if not character or h.get("character") == character]
        live = session.farm()
        maps_lists = [h.get("maps") or [] for h in sessions] + [live.get("maps") or []]
        by: dict[str, dict] = {}
        for lst in maps_lists:
            for m in lst:
                cur = by.setdefault(m["map"], {"map": m["map"], "sessions": 0, "sec": 0, "kills": 0, "gold": 0,
                                               "exp": 0, "cp": 0, "rep": 0, "quests": 0, "drops": 0})
                cur["sessions"] += 1
                for k in ("sec", "kills", "gold", "exp", "cp", "rep", "quests", "drops"):
                    cur[k] += m.get(k) or 0
        maps = []
        for m in by.values():
            if m["sec"] < 60:
                continue  # pouco tempo: a taxa por hora não diz nada
            h = m["sec"] / 3600
            maps.append({**m, **{f"{k}PerHour": round(m[k] / h) for k in ("kills", "gold", "exp", "cp", "rep", "quests")}})
        maps.sort(key=lambda m: -m["goldPerHour"])
        return {"sessions": sessions[-30:][::-1], "maps": maps}

    @app.post("/api/attention")
    def attention():
        """Faz o ícone do app piscar na barra de tarefas (aviso de farm com o jogo na frente)."""
        try:
            import ctypes.wintypes as wt

            class FLASHWINFO(ctypes.Structure):
                _fields_ = [("cbSize", wt.UINT), ("hwnd", wt.HWND), ("dwFlags", wt.DWORD),
                            ("uCount", wt.UINT), ("dwTimeout", wt.DWORD)]

            user32 = ctypes.windll.user32
            hwnd = user32.FindWindowW(None, "AQW Infos")
            if hwnd and user32.GetForegroundWindow() != hwnd:
                info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x3 | 0xC, 0, 0)  # tudo, até voltar ao app
                user32.FlashWindowEx(ctypes.byref(info))
                return {"ok": True}
        except Exception:
            pass
        return {"ok": False}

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

    discard_jobs: dict[str, dict] = {}

    @app.get("/api/ultras")
    def ultras_guide(path: str | None = None):
        """Guia dos Ultras. Funciona sem captura; com captura, marca as classes que você já tem em cada comp."""
        try:
            data = _load(path)
        except HTTPException:
            data = {}
        return {"character": data.get("character"),
                **ultra_guide.build(data.get("sections", {}), ultra_guide.load_guide(out_dir.parent))}

    @app.get("/api/classes")
    def classes_guide(path: str | None = None):
        """Guia de classes: o que usar para farm/solo/suporte/ultra com as classes que você tem,
        rank de cada uma e o enhancement que o jogo recomenda x o que está nela."""
        data = _load(path)
        prof = _profile(data.get("character"), data)
        return {"character": data.get("character"),
                **class_guide.build(data.get("sections", {}), prof["player"], class_guide.load_guide(out_dir.parent))}

    @app.get("/api/cleanup/check")
    def cleanup_check(path: str | None = None, refresh: bool = False, scope: str = "discard"):
        """Confere na wiki cada item: o que dá para descartar sem perder de vez (scope=discard, só o
        inventário) ou o que não volta mais (scope=all, a conta toda). Roda em segundo plano (a interface
        pergunta de novo) e o resultado fica guardado até a captura mudar."""
        scope = scope if scope in ("all", "bank") else "discard"
        data = _load(path)
        secs = data.get("sections", {})
        wanted = {"all": ("inventory", "bank", "house"), "bank": ("bank",)}.get(scope, ("inventory",))
        raw = [(it, sec) for sec in wanted for it in secs.get(sec, []) if owned(it, sec)]
        stamp = json.dumps(sorted((sec, str(i.get("CharItemID") or i.get("ItemID")), i.get("iQty")) for i, sec in raw))
        key = f"{scope}:{path or 'live'}"
        with plan_lock:
            job = discard_jobs.get(key)
            if refresh or not job or job["stamp"] != stamp or (job["done"] and job["result"].get("error")):
                job = {"stamp": stamp, "done": False, "n": 0, "total": 0, "result": None}
                discard_jobs[key] = job
                prof = _profile(data.get("character"), data)
                items = [normalize(it, sec) for it, sec in raw]

                def work(job=job, items=items, player=prof["player"]):
                    try:
                        result = check_inventory(wiki, items, player, scope=scope,
                                                 progress=lambda n, t: job.update(n=n, total=t))
                    except Exception as e:
                        result = {"error": str(e)}
                    job.update(done=True, result=result)

                threading.Thread(target=work, daemon=True).start()
        if not job["done"]:
            return {"running": True, "n": job["n"], "total": job["total"]}
        if job["result"].get("error"):
            raise HTTPException(502, f"Não consegui conferir na wiki: {job['result']['error']}")
        return job["result"]

    @app.get("/api/dailies")
    def dailies_get():
        return dailies.read()

    @app.put("/api/dailies")
    def dailies_put(body: dict):
        return dailies.write(body)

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

    # ============================================================
    # Fase 1: onboarding, dicas, legenda, comandos !
    # ============================================================

    @app.get("/api/tooltips")
    def get_tooltips():
        """Dicionário completo de tooltips para a interface."""
        return TOOLTIPS

    @app.get("/api/legend")
    def get_legend():
        """Legenda visual unificada (cores, ícones, significados)."""
        return {"items": LEGEND_ITEMS}

    @app.get("/api/onboarding")
    def get_onboarding():
        """Passos do wizard de primeira execução."""
        return {"steps": ONBOARDING_STEPS}

    @app.get("/api/search-commands")
    def get_search_commands():
        """Comandos de busca rápida (!farm, !plan, !clean, etc.)."""
        return {"commands": SEARCH_COMMANDS}

    @app.post("/api/onboarding/start-capture")
    def onboarding_start_capture():
        """Inicia captura durante o onboarding."""
        try:
            session.start(debug=False)
        except Exception as e:
            raise HTTPException(500, f"Falha ao iniciar captura: {e}")
        return session.status()

    @app.post("/api/onboarding/stop-capture")
    def onboarding_stop_capture():
        """Para captura durante o onboarding e salva."""
        saved = session.stop()
        return {**session.status(), "saved": saved}

    @app.get("/api/onboarding/check-aqw")
    def onboarding_check_aqw():
        """Verifica se AQW foi detectado na captura atual."""
        status = session.status()
        return {
            "detected": len(status.get("clients", [])) > 0,
            "clients": status.get("clients", []),
            "character": status.get("character"),
            "counts": status.get("counts", {}),
        }

    @app.get("/api/onboarding/check-skua")
    def onboarding_check_skua():
        """Verifica se houve importação de banco do Skua recentemente."""
        status = session.status()
        return {"imports": status.get("imports", 0), "exports_dir": status.get("exportsDir")}

    # ============================================================
    # Fase 2: Modo "Objetivo Único"
    # ============================================================

    def _read_json(file: Path, default):
        try:
            if file.exists():
                return json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        return default

    def _write_json(file: Path, data) -> None:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _int(v, default: int = 0) -> int:
        try:
            return int(v)
        except (TypeError, ValueError):
            return default

    class GoalManager:
        """Objetivo único do jogador (persiste em goal.json)."""

        def __init__(self, out_dir: Path) -> None:
            self.file = out_dir / "goal.json"
            data = _read_json(self.file, None)
            self._cache: dict | None = data if isinstance(data, dict) else None

        def get(self) -> dict | None:
            return self._cache

        def set(self, data: dict) -> dict:
            data = {**data, "updatedAt": datetime.now().isoformat(timespec="seconds")}
            self._cache = data
            _write_json(self.file, data)
            return data

        def clear(self) -> None:
            self._cache = None
            try:
                self.file.unlink(missing_ok=True)
            except OSError:
                pass

    goal_manager = GoalManager(out_dir)
    owned_cache: dict = {"key": None, "counts": {}}

    def _owned_counts() -> dict[str, int]:
        """Quantos de cada item você tem (inventário + banco + casa), pelo nome em minúsculas.
        Usa a captura ao vivo; sem ela, a captura salva mais recente (com cache pela data do arquivo)."""
        data = session.live_sections()
        if data:
            data = _fill_missing(data, None)
        else:
            files = sorted(out_dir.glob("*/captura_*.json"), key=lambda p: -p.stat().st_mtime)
            if not files:
                return {}
            key = (str(files[0]), files[0].stat().st_mtime)
            if owned_cache["key"] == key:
                return owned_cache["counts"]
            data = None
            for f in files[:20]:  # a mais recente que tenha itens (captura vazia não conta)
                try:
                    d = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if any(d.get("sections", {}).values()):
                    data = _fill_missing(d, f)
                    break
            if data is None:
                return {}
            owned_cache["key"] = key
            owned_cache["counts"] = counts = _count_owned(data)
            return counts
        return _count_owned(data)

    def _count_owned(data: dict) -> dict[str, int]:
        counts: dict[str, int] = {}
        secs = data.get("sections", {})
        for sec in ("inventory", "bank", "house"):
            for it in secs.get(sec, []):
                if not owned(it, sec):
                    continue
                n = normalize(it, sec)
                k = n["name"].strip().lower()
                counts[k] = counts.get(k, 0) + max(n["qty"], 1)
        return counts

    def _clean_materials(materials) -> list[dict]:
        out = []
        for m in materials if isinstance(materials, list) else []:
            if isinstance(m, str):
                m = {"name": m}
            if not isinstance(m, dict):
                continue
            name = str(m.get("name") or m.get("item") or "").strip()
            if not name:
                continue
            out.append({"name": name, "need": max(1, _int(m.get("need") or m.get("qty"), 1)),
                        "source": str(m.get("source") or "manual"), "location": str(m.get("location") or "")})
        return out

    def _goal_with_progress(goal: dict | None) -> dict:
        """O objetivo com o 'have' de cada material lido do que você tem agora."""
        if not goal:
            return {"active": False}
        try:
            counts = _owned_counts()
        except Exception:
            counts = {}
        mats = [{**m, "have": counts.get(str(m.get("name", "")).strip().lower(), 0)}
                for m in goal.get("materials", [])]
        return {**goal, "materials": mats, "active": True}

    @app.get("/api/goal")
    def get_goal():
        """Objetivo atual, com o progresso calculado pelo inventário/banco/casa."""
        return _goal_with_progress(goal_manager.get())

    @app.post("/api/goal")
    def create_goal(body: dict):
        """Cria/substitui o objetivo. body: {name, query, targetItem, materials[], source}"""
        name = str(body.get("name") or "").strip()
        query = str(body.get("query") or "").strip()
        target_item = str(body.get("targetItem") or "").strip()
        if not name and not query and not target_item:
            raise HTTPException(400, "Informe name, query ou targetItem")
        goal_manager.set({
            "name": name or target_item or query,
            "query": query,
            "targetItem": target_item,
            "materials": _clean_materials(body.get("materials")),
            "source": str(body.get("source") or "manual").strip(),
            "createdAt": datetime.now().isoformat(timespec="seconds"),
            "pinned": True,
        })
        return _goal_with_progress(goal_manager.get())

    @app.put("/api/goal")
    def update_goal(body: dict):
        """Atualiza campos do objetivo (materiais, nome, etc.)."""
        goal = goal_manager.get()
        if not goal:
            raise HTTPException(404, "Nenhum objetivo ativo")
        goal = dict(goal)
        for k in ("pinned", "name", "query", "targetItem"):
            if k in body:
                goal[k] = body[k]
        if "materials" in body:
            goal["materials"] = _clean_materials(body["materials"])
        goal_manager.set(goal)
        return _goal_with_progress(goal_manager.get())

    @app.delete("/api/goal")
    def delete_goal():
        """Remove o objetivo ativo."""
        goal_manager.clear()
        return {"active": False}

    @app.post("/api/goal/import")
    def import_wishlist(body: dict):
        """Importa wishlist em JSON: {items: [...]} ou uma lista simples."""
        json_data = body.get("json")
        if body.get("url") and not json_data:
            raise HTTPException(400, "Importação por URL ainda não suportada. Cole o JSON.")
        items = []
        if isinstance(json_data, dict):
            items = json_data.get("items") or json_data.get("goals") or []
        elif isinstance(json_data, list):
            items = json_data
        materials = _clean_materials(items)
        if not materials:
            raise HTTPException(400, "Nenhum item encontrado no JSON")
        for m in materials:
            m["source"] = "wishlist"
        main = materials[0]["name"]
        goal_manager.set({
            "name": main, "query": main, "targetItem": main, "materials": materials, "source": "json",
            "createdAt": datetime.now().isoformat(timespec="seconds"), "pinned": True,
        })
        return _goal_with_progress(goal_manager.get())

    # ============================================================
    # Fase 3: Overlay In-Game (HUD sobre o jogo)
    # ============================================================

    class OverlayConfig:
        """Configuração do overlay persistida em overlay.json."""
        DEFAULTS = {
            "enabled": False, "x": 50, "y": 50, "width": 320, "opacity": 0.9,
            "show_farm": True, "show_goal": True, "show_progress": True, "show_quests": True,
            "show_combat": True, "alert_sound": True,
            "click_through": True,  # o clique passa para o jogo, a menos que segure Alt
        }

        def __init__(self, out_dir: Path) -> None:
            self.file = out_dir / "overlay.json"
            data = _read_json(self.file, {})
            self._cache = {**self.DEFAULTS, **(data if isinstance(data, dict) else {})}
            self._lock = threading.Lock()

        def get(self) -> dict:
            return dict(self._cache)

        def update(self, data: dict) -> dict:
            with self._lock:
                self._cache = {**self._cache, **{k: v for k, v in data.items() if k in self.DEFAULTS}}
                _write_json(self.file, self._cache)
                return dict(self._cache)

    overlay_config = OverlayConfig(out_dir)

    @app.get("/api/overlay/config")
    def get_overlay_config():
        return overlay_config.get()

    @app.put("/api/overlay/config")
    def update_overlay_config(body: dict):
        return overlay_config.update(body)

    @app.post("/api/overlay/toggle")
    def toggle_overlay(body: dict):
        enabled = bool(body.get("enabled", False))
        overlay_config.update({"enabled": enabled})
        return {"enabled": enabled}

    @app.get("/api/overlay/data")
    def get_overlay_data():
        """Dados compactos para o overlay (polling leve)."""
        farm = session.farm()
        reps = farm.get("rep") or []
        progress = dict(farm.get("progress") or {})
        cls = progress.get("class")
        if cls:  # % dentro do rank atual (CLASS_RANKS[r-1] = início do rank r)
            r = cls["rank"]
            start, end = CLASS_RANKS[r - 1], (CLASS_RANKS[r] if r < 10 else None)
            pct = 100 if end is None else round((cls["cp"] - start) / max(1, end - start) * 100)
            progress["class"] = {**cls, "pct": max(0, min(100, pct))}
        return {
            "farm": {
                "active": farm.get("active", False),
                "running": farm.get("running", False),
                "elapsed": farm.get("elapsedSec", 0),
                "kills": farm.get("kills", 0),
                "goldPerHour": farm.get("goldPerHour", 0),
                "expPerHour": farm.get("expPerHour", 0),
                "cpPerHour": farm.get("cpPerHour", 0),
                "repPerHour": round(sum(r.get("perHour") or 0 for r in reps)),
                "currentClass": farm.get("currentClass"),
                "quests": [{"name": q["name"], "ready": q["ready"],
                            "have": sum(min(r["have"], r["need"]) for r in q.get("reqs", [])),
                            "need": sum(r["need"] for r in q.get("reqs", []))}
                           for q in (farm.get("quests") or [])][:5],
            },
            "goal": _goal_with_progress(goal_manager.get()),
            "progress": progress,
            "combat": _overlay_combat(),
        }

    def _overlay_combat() -> dict:
        c = _combat_with_tests()
        cur = c.get("current") or (c.get("fights") or [None])[0]
        return {"fight": {k: cur.get(k) for k in ("active", "sec", "dps", "damage", "targetDps", "maxHit", "critPct",
                                                   "target", "class", "deaths")} if cur else None,
                "alerts": c.get("alerts") or [], "boss": c.get("boss"),
                "party": [p for p in c.get("party") or []][:6]}

    @app.get("/")
    def index():
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/overlay.html")
    def overlay_page():
        return FileResponse(WEB_DIR / "overlay.html")

    # ============================================================
    # Fase 4: Resumo diário
    # (os avisos de som/piscar/notificação continuam no extras.js, com /api/attention)
    # ============================================================

    class DailySummary:
        def __init__(self, out_dir: Path) -> None:
            self.file = out_dir / "daily_summary.json"
            data = _read_json(self.file, {})
            self._cache = data if isinstance(data, dict) and isinstance(data.get("summaries"), list) else {"summaries": []}
            self._lock = threading.Lock()

        @staticmethod
        def _empty(date: str) -> dict:
            return {"date": date, "sessions": [], "total_gold": 0, "total_exp": 0, "total_cp": 0, "total_rep": 0,
                    "total_kills": 0, "total_drops": 0, "quests_done": 0, "goal_progress": []}

        def add_session(self, farm: dict, goal: dict | None) -> None:
            """Chamado quando uma sessão de farm é guardada (Parar captura ou Nova sessão)."""
            now = datetime.now()
            today = now.date().isoformat()
            reps = farm.get("rep") or []
            rep = sum(_int(r.get("gained")) for r in reps) if isinstance(reps, list) else _int(reps)
            rep_hr = sum(_int(r.get("perHour")) for r in reps) if isinstance(reps, list) else 0
            drops = farm.get("drops")
            drops = len(drops) if isinstance(drops, list) else _int(drops)
            entry = {
                "time": now.isoformat(timespec="seconds"),
                "elapsed": _int(farm.get("elapsedSec")), "kills": _int(farm.get("kills")),
                "gold": _int(farm.get("gold")), "exp": _int(farm.get("exp")), "cp": _int(farm.get("cp")),
                "rep": rep, "goldPerHour": _int(farm.get("goldPerHour")), "expPerHour": _int(farm.get("expPerHour")),
                "cpPerHour": _int(farm.get("cpPerHour")), "repPerHour": rep_hr,
                "quests": _int(farm.get("questsDone")), "drops": drops,
                "map": farm.get("map"),
            }
            with self._lock:
                summaries = self._cache["summaries"]
                day = next((s for s in summaries if s.get("date") == today), None)
                if not day:
                    day = self._empty(today)
                    summaries.append(day)
                day["sessions"].append(entry)
                day["total_gold"] += entry["gold"]
                day["total_exp"] += entry["exp"]
                day["total_cp"] += entry["cp"]
                day["total_rep"] += entry["rep"]
                day["total_kills"] += entry["kills"]
                day["total_drops"] = day.get("total_drops", 0) + entry["drops"]
                day["quests_done"] += entry["quests"]
                if goal:
                    p = self._goal_progress(goal)
                    day["goal_progress"] = [{"name": goal.get("name"), **p}]
                limit = now.date() - timedelta(days=30)
                self._cache["summaries"] = [s for s in summaries if _parse_day(s.get("date")) >= limit]
                _write_json(self.file, self._cache)

        @staticmethod
        def _goal_progress(goal: dict) -> dict:
            mats = goal.get("materials", [])
            need = sum(max(1, _int(m.get("need"), 1)) for m in mats)
            have = sum(min(_int(m.get("have")), max(1, _int(m.get("need"), 1))) for m in mats)
            done = sum(1 for m in mats if _int(m.get("have")) >= max(1, _int(m.get("need"), 1)))
            return {"pct": round(have / need * 100) if need else 0, "done": done, "total": len(mats)}

        def get(self, date: str) -> dict | None:
            return next((s for s in self._cache["summaries"] if s.get("date") == date), None)

        def get_today(self) -> dict | None:
            return self.get(datetime.now().date().isoformat())

        def get_all(self) -> list:
            return self._cache["summaries"]

        def generate_report(self, date: str | None = None) -> str:
            target = date or datetime.now().date().isoformat()
            s = self.get(target) or self._empty(target)
            n = len(s["sessions"])
            lines = [
                f"=== AQW Infos - Resumo do dia ({s['date']}) ===",
                f"Sessões de farm: {n}",
                f"Tempo total: {sum(x['elapsed'] for x in s['sessions']) // 60} min",
                f"Kills: {fmt(s['total_kills'])}",
                f"Gold: {fmt(s['total_gold'])} ({fmt(sum(x['goldPerHour'] for x in s['sessions']) // max(1, n))}/h em média)",
                f"XP: {fmt(s['total_exp'])}",
                f"CP: {fmt(s['total_cp'])}",
                f"Rep: {fmt(s['total_rep'])}",
                f"Quests concluídas: {s['quests_done']}",
                f"Drops: {fmt(s.get('total_drops', 0))}",
            ]
            if s["goal_progress"]:
                gp = s["goal_progress"][0]
                lines.append(f"Objetivo '{gp['name']}': {gp['pct']}% ({gp['done']}/{gp['total']} materiais)")
            return "\n".join(lines)

    def _parse_day(text) -> "datetime.date":
        try:
            return datetime.fromisoformat(str(text)).date()
        except ValueError:
            return datetime.min.date()

    daily_summary = DailySummary(out_dir)

    def _on_farm_saved(summary: dict) -> None:
        try:
            daily_summary.add_session(summary, _goal_with_progress(goal_manager.get()) if goal_manager.get() else None)
        except Exception:
            pass

    session.on_farm_saved = _on_farm_saved

    @app.get("/api/daily-summary")
    def get_daily_summary(date: str | None = None):
        if date:
            s = daily_summary.get(date)
            if not s:
                raise HTTPException(404, "Data não encontrada")
            return s
        return {"today": daily_summary.get_today(), "all": daily_summary.get_all()}

    @app.get("/api/daily-summary/report")
    def get_daily_report(date: str | None = None):
        return {"report": daily_summary.generate_report(date)}

    @app.post("/api/daily-summary/save-session")
    def save_daily_session():
        """Guarda a sessão de farm atual no resumo do dia sem zerar a sessão."""
        farm = session.farm()
        if not farm.get("active"):
            raise HTTPException(404, "Nenhuma sessão de farm ativa")
        _on_farm_saved(farm)
        return {"ok": True, "today": daily_summary.get_today()}

    # ============================================================
    # Fase 5: Qualidade de vida
    # ============================================================

    def _csv_response(rows: list[list], filename: str) -> Response:
        buf = io.StringIO()
        csv.writer(buf, delimiter=";").writerows(rows)  # ";" abre direto no Excel em português
        safe = re.sub(r"[^\w.\-]", "_", filename.encode("ascii", "ignore").decode()) or "export.csv"
        return Response(
            content=("﻿" + buf.getvalue()).encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename={safe}"},
        )

    @app.get("/api/export/farm-csv")
    def export_farm_csv():
        """Histórico de sessões de farm em CSV."""
        sessions = session.read_history()
        if not sessions:
            raise HTTPException(404, "Nenhuma sessão de farm salva")
        rows = [["Personagem", "Início", "Duração (min)", "Kills", "Gold", "XP", "CP", "Quests", "Drops", "Mapas"]]
        for s in sessions:
            maps = "; ".join(f"{m.get('map')} ({m.get('kills', 0)} kills, {m.get('gold', 0)} gold)"
                             for m in s.get("maps", []) if isinstance(m, dict))
            drops = s.get("drops", 0)
            rows.append([s.get("character", ""), s.get("start", ""), round(s.get("sec", 0) / 60, 1),
                         s.get("kills", 0), s.get("gold", 0), s.get("exp", 0), s.get("cp", 0),
                         s.get("quests", 0), len(drops) if isinstance(drops, list) else drops, maps])
        return _csv_response(rows, "farm_history.csv")

    @app.get("/api/export/goal-csv")
    def export_goal_csv():
        """Progresso do objetivo em CSV."""
        goal = goal_manager.get()
        if not goal:
            raise HTTPException(404, "Nenhum objetivo ativo")
        goal = _goal_with_progress(goal)
        rows = [["Objetivo", goal.get("name", "")], ["Item alvo", goal.get("targetItem", "")],
                ["Origem", goal.get("source", "")], ["Criado em", goal.get("createdAt", "")], [],
                ["Material", "Necessário", "Tem", "Progresso %", "Fonte", "Local"]]
        for m in goal["materials"]:
            need = max(1, _int(m.get("need"), 1))
            have = min(_int(m.get("have")), need)
            rows.append([m.get("name", ""), need, have, round(have / need * 100), m.get("source", ""), m.get("location", "")])
        return _csv_response(rows, f"goal_{goal.get('name', 'goal').replace(' ', '_')}.csv")

    SIM_GROUPS = [("safe", "Pode descartar"), ("caution", "Pensar duas vezes"), ("seasonal", "Só volta no evento"),
                  ("keep", "Não descarte (Rare)"), ("check", "Conferir antes")]

    @app.post("/api/cleanup/simulate")
    def simulate_cleanup(body: dict):
        """Quanto espaço a limpeza liberaria. Usa a mesma conferência (e o mesmo cache) da aba Limpeza:
        enquanto a wiki está sendo consultada, devolve {running, n, total} e a interface pergunta de novo."""
        scope = body.get("scope") if body.get("scope") in ("all", "bank") else "discard"
        result = cleanup_check(path=body.get("path") or None, refresh=False, scope=scope)
        if result.get("running"):
            return result
        groups = result.get("groups", {})
        safe = groups.get("safe", [])
        return {
            "scope": scope,
            "total_items": result.get("checked", 0),
            "groups": {label: len(groups.get(key, [])) for key, label in SIM_GROUPS},
            "simulated_freed_slots": len(safe),
            "total_slots_analyzed": result.get("checked", 0),
            "slots": result.get("slots"),
            "details": {
                "can_discard": [{"name": r.get("name"), "qty": r.get("qty") or 1} for r in safe[:30]],
                "think_twice": [{"name": r.get("name"), "reason": r.get("reason", "")}
                                for r in groups.get("caution", [])[:30]],
            },
        }

    MONTHS_PT = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto",
                 "Setembro", "Outubro", "Novembro", "Dezembro"]

    @app.get("/api/seasonal/calendar")
    def get_seasonal_calendar():
        """Próximos 12 meses com os eventos que costumam acontecer em cada um (lista de eventos da wiki)."""
        job = wiki.events_status()
        events = job.get("events") or []
        now = datetime.now()
        calendar = []
        for i in range(12):
            year, month = now.year + (now.month - 1 + i) // 12, (now.month - 1 + i) % 12 + 1
            month_events = [{"name": ev.get("name"), "slug": ev.get("slug"), "date": ev.get("date", ""),
                             "occasion": ev.get("occasion", ""),
                             # um mês só = data certa; vários meses = o evento varia
                             "confidence": "high" if len(ev.get("months") or []) == 1 else "medium"}
                            for ev in events if month in (ev.get("months") or [])]
            calendar.append({"month": f"{year}-{month:02d}", "label": f"{MONTHS_PT[month - 1]}/{year}",
                             "events": month_events, "is_current": i == 0})
        return {"calendar": calendar, "running": bool(job.get("running")), "loaded": bool(events)}

    @app.get("/api/wiki/history")
    def get_wiki_history():
        """Páginas da wiki visitadas recentemente."""
        data = _read_json(out_dir / "wiki_history.json", {"history": []})
        return data if isinstance(data, dict) and isinstance(data.get("history"), list) else {"history": []}

    @app.post("/api/wiki/history")
    def add_wiki_history(body: dict):
        slug = body.get("slug")
        if not slug:
            raise HTTPException(400, "Slug obrigatório")
        history = get_wiki_history()
        items = [h for h in history["history"] if h.get("slug") != slug]
        items.insert(0, {"slug": slug, "title": body.get("title") or slug, "time": datetime.now().isoformat(timespec="seconds")})
        history = {"history": items[:100]}
        _write_json(out_dir / "wiki_history.json", history)
        return history

    @app.get("/api/shortcuts")
    def get_shortcuts():
        return {"shortcuts": [
            {"keys": "Ctrl+K", "action": "Busca rápida (paleta)"},
            {"keys": "Alt+O", "action": "Alternar Overlay In-Game"},
            {"keys": "F1", "action": "Mostrar esta ajuda"},
            {"keys": "Esc", "action": "Fechar janela/paleta"},
            {"keys": "↑/↓", "action": "Navegar na paleta"},
            {"keys": "Enter", "action": "Selecionar na paleta / Executar comando !"},
            *({"keys": " / ".join([c["trigger"], *c["aliases"]]), "action": c["label"]} for c in SEARCH_COMMANDS),
        ]}

    update_cache: dict = {"at": 0.0, "data": None}

    @app.get("/api/update/check")
    def check_update(force: bool = False):
        """Procura versão nova no GitHub Releases (só leitura; nada é baixado). Guarda a resposta por 1 hora."""
        info = {"current": APP_VERSION, "latest": None, "has_update": False}
        if not UPDATE_REPO:
            return {**info, "error": "Repositório de atualização não configurado"}
        if not force and update_cache["data"] and time.time() - update_cache["at"] < 3600:
            return update_cache["data"]
        try:
            import urllib.request
            req = urllib.request.Request(f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest",
                                         headers={"User-Agent": "AQW-Infos"})
            with urllib.request.urlopen(req, timeout=10) as resp:  # verificação SSL normal
                data = json.loads(resp.read().decode())
        except Exception as e:
            return {**info, "error": str(e)}
        latest = str(data.get("tag_name") or "").lstrip("vV")
        # O instalador (.exe) anexado à release: o botão baixa direto, sem passar pela página.
        assets = [a for a in data.get("assets") or [] if str(a.get("name", "")).lower().endswith(".exe")]
        out = {**info, "latest": latest, "has_update": _version_tuple(latest) > _version_tuple(APP_VERSION),
               "url": data.get("html_url", ""), "notes": (data.get("body") or "")[:1500],
               "published_at": data.get("published_at", ""),
               "installer": {"name": assets[0]["name"], "url": assets[0].get("browser_download_url"),
                             "size": assets[0].get("size")} if assets else None}
        update_cache.update(at=time.time(), data=out)
        return out

    @app.post("/api/open-url")
    def open_url(body: dict):
        """Abre um link no navegador do Windows (a janela do app não abre links externos).
        Só aceita o GitHub do app e a wiki, para nenhuma página conseguir abrir outra coisa."""
        url = str(body.get("url") or "")
        allowed = (f"https://github.com/{UPDATE_REPO}/", "https://aqwwiki.wikidot.com/", "http://aqwwiki.wikidot.com/",
                   "https://npcap.com/")
        if not url.startswith(allowed):
            raise HTTPException(400, "Link não permitido")
        webbrowser.open(url)
        return {"ok": True}

    # ============================================================
    # Combate: medidor de dano, avisos dos Ultras, grupo
    # ============================================================
    test_alerts: list[dict] = []

    def _combat_with_tests() -> dict:
        c = session.combat()
        now = time.time()
        test_alerts[:] = [a for a in test_alerts if a["until"] > now]
        if test_alerts:
            c = {**c, "alerts": (c.get("alerts") or []) + [{**a, "left": round(a["until"] - now, 1)} for a in test_alerts]}
        return c

    @app.get("/api/combat")
    def combat():
        return _combat_with_tests()

    @app.post("/api/combat/reset")
    def combat_reset():
        session.combat_reset()
        return session.combat()

    @app.post("/api/combat/test-alert")
    def combat_test_alert(body: dict | None = None):
        level = (body or {}).get("level") if (body or {}).get("level") in ("info", "warn", "danger") else "danger"
        now = time.time()
        test_alerts.append({"id": int(now * 1000), "t": now, "until": now + 6, "level": level, "key": "test",
                            "text": "Teste: Counter Attack, PARE de atacar!" if level == "danger" else "Teste de aviso"})
        return {"ok": True}

    @app.get("/api/combat/history")
    def combat_history(character: str | None = None):
        """DPS por classe somando as sessões salvas e a atual (qual classe sua bate mais)."""
        sessions = [h for h in session.read_combat_history() if not character or h.get("character") == character]
        live = session.combat()
        fights = [f for h in sessions for f in h.get("fights") or []] + [
            f for f in (live.get("fights") or []) if f.get("damage")]
        by: dict[str, dict] = {}
        for f in fights:
            c = by.setdefault(f.get("class") or "?", {"class": f.get("class") or "?", "fights": 0, "sec": 0.0,
                                                        "damage": 0, "maxHit": 0, "deaths": 0, "best": 0})
            c["fights"] += 1
            c["sec"] += f.get("sec") or 0
            c["damage"] += f.get("damage") or 0
            c["maxHit"] = max(c["maxHit"], f.get("maxHit") or 0)
            c["deaths"] += f.get("deaths") or 0
            c["best"] = max(c["best"], f.get("dps") or 0)
        classes = [{**c, "sec": round(c["sec"]), "dps": round(c["damage"] / max(1, c["sec"]))}
                   for c in by.values() if c["damage"]]
        classes.sort(key=lambda c: -c["dps"])
        return {"byClass": classes, "sessions": len(sessions)}

    # ============================================================
    # Seus personagens: busca, materiais e evolução
    # ============================================================
    chars = Characters(out_dir)

    @app.get("/api/characters")
    def characters():
        return {"characters": chars.overview()}

    @app.get("/api/characters/search")
    def characters_search(q: str = ""):
        return chars.search(q[:100])

    @app.get("/api/characters/goal")
    def characters_goal():
        """Materiais do objetivo fixado em cada personagem (quem tem quanto e onde)."""
        goal = goal_manager.get()
        if not goal:
            return {"active": False}
        names = [m.get("name") for m in goal.get("materials") or [] if m.get("name")]
        counts = chars.counts(names)
        mats = []
        for m in goal.get("materials") or []:
            per = counts.get(m.get("name"), {})
            total = sum(v["total"] for v in per.values())
            mats.append({"name": m.get("name"), "need": max(1, _int(m.get("need"), 1)), "total": total,
                         "characters": [{"character": c, **v} for c, v in sorted(per.items())]})
        return {"active": True, "name": goal.get("name"), "materials": mats,
                "characters": [c["character"] for c in chars.overview()]}

    @app.get("/api/timeline")
    def timeline(character: str):
        return chars.timeline(character)

    # ============================================================
    # Forge: enhancements, quest que libera e o que falta
    # ============================================================
    forge = Forge(wiki, out_dir)

    @app.get("/api/forge")
    def forge_status(path: str | None = None):
        try:
            data = _load(path)
        except HTTPException:
            data = {"sections": {}}
        character = data.get("character")
        prof = _profile(character, data)
        owned_counts = _count_owned(data)
        bs = next((f["rank"] for f in faction_list(prof["factions"]) if f["name"].lower() == "blacksmithing"), None)
        if bs is None and prof["factions"]:
            bs = 0  # tem a lista de facções e Blacksmithing não está nela: rank 0
        ranks: dict[str, int] = {}
        for sec in ("inventory", "bank"):
            for it in data.get("sections", {}).get(sec, []):
                if it.get("sType") == "Class" and owned(it, sec):
                    k = (it.get("sName") or "").lower().strip()
                    ranks[k] = max(ranks.get(k, 0), class_rank(int(it.get("iQty") or 0)))
        return forge.status(character, owned_counts, (prof["player"] or {}).get("level"), bs, class_ranks=ranks)

    @app.put("/api/forge")
    def forge_mark(body: dict):
        character, quest = str(body.get("character") or ""), str(body.get("quest") or "")
        if not character or not quest:
            raise HTTPException(400, "Informe character e quest")
        forge.set_unlocked(character, quest, bool(body.get("done")))
        return {"ok": True}

    session.on_quest_done = lambda character, name: forge.quest_done(character, name)

    # ============================================================
    # Semanais dos Ultras na lista de Dailies
    # ============================================================
    @app.post("/api/dailies/ultras")
    def dailies_add_ultras():
        added = dailies.add_ultra_weeklies(ultra_guide.load_guide(out_dir.parent))
        return {"added": added, **dailies.read()}

    # ============================================================
    # Diagnóstico da captura
    # ============================================================
    @app.get("/api/diagnostics")
    def run_diagnostics():
        st = session.status()
        ports = None
        if session.sniffer is not None:
            ports = set(getattr(session.sniffer, "ports", set()) or set()) or None
        try:
            pages = wiki.store.count()
        except Exception:
            pages = None
        return diagnostics.run(st, dict(session.traffic), session.started_at, out_dir, pages,
                               npcap_admin_only(), is_admin(), ports, APP_VERSION)

    # ============================================================
    # Card da build (imagem para compartilhar)
    # ============================================================
    @app.get("/api/build-card")
    def build_card(path: str | None = None):
        data = _load(path)
        character = data.get("character")
        prof = _profile(character, data)
        inv = [it for it in data.get("sections", {}).get("inventory", []) if owned(it, "inventory")]
        worn = {}
        for it in inv:
            if it.get("bEquip"):
                slot = slot_of(normalize(it, "inventory"))
                if slot:
                    worn[slot] = it
        if not path and session.collector is not None:
            with session.lock:
                for slot, it in session.collector.equipped_now().items():
                    base = next((x for x in inv if x.get("ItemID") == it.get("ItemID")), None)
                    worn[slot] = {**(base or {}), **it}
        order = ["Class", "Weapon", "Armor", "Helm", "Cape", "Pet", "Misc"]
        slots = []
        for slot in order + [s for s in worn if s not in order]:
            it = worn.get(slot)
            if not it:
                continue
            n = normalize(it, "inventory")
            slots.append({"slot": slot, "label": SLOT_LABELS.get(slot, slot), "name": n["name"],
                          "boosts": [{"label": b["label"], "pct": b["pct"]} for b in n["boosts"]],
                          "enh": class_guide.enh_name(it.get("EnhPatternID")) if it.get("EnhPatternID") else None,
                          "enhLevel": it.get("EnhLvl"), "special": bool(it.get("ProcID")),
                          "rarity": n["rarityName"], "ac": n["ac"],
                          "rank": class_rank(int(it.get("iQty") or 0)) if slot == "Class" else None})
        cls = next((s for s in slots if s["slot"] == "Class"), None)
        best = None
        if cls:
            hist = combat_history(character)
            best = next((c for c in hist["byClass"] if c["class"] == cls["name"]), None)
        totals: dict[str, int] = {}
        for s in slots:
            for b in s["boosts"]:
                totals[b["label"]] = totals.get(b["label"], 0) + b["pct"]
        return {"character": character, "level": (prof["player"] or {}).get("level"), "slots": slots,
                "class": cls, "boostTotals": [{"label": k, "pct": v} for k, v in sorted(totals.items(), key=lambda x: -x[1])],
                "dps": best, "capturedAt": data.get("captured_at")}

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
    app.state.session = session
    app.state.goal_manager = goal_manager
    app.state.overlay_config = overlay_config
    app.state.daily_summary = daily_summary
    app.state.wiki = wiki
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
