// AQW Infos — ajudas de gameplay: avisos do farm, objetivo fixado, próximos ranks, bônus equipados,
// mapas que mais rendem, planos salvos, material no banco, Daily Quest Board e busca rápida (Ctrl+K).
// Usa os utilitários de app.js e features.js ($, esc, fmt, api, state, farmState, dailies, runPlan...).

// Mesmo critério do servidor (planner.norm_name): sem acento, sem "(Axe)" no fim, só letras e números.
const normName = (s) => fold(s).replace(/\([^)]*\)\s*$/, "").replace(/[^a-z0-9]+/g, " ").trim();
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, JSON.stringify(v)); } catch { /* sem storage */ } },
};
const charKey = () => state.data?.character || "-";

/* ================= avisos ================= */
const alertCfg = { sound: true, flash: true, desktop: false, ...store.get("alerts", {}) };
["sound", "flash", "desktop"].forEach((k) => {
  const el = $(`#al-${k}`);
  el.checked = !!alertCfg[k];
  el.addEventListener("change", async () => {
    alertCfg[k] = el.checked;
    if (k === "desktop" && el.checked && "Notification" in window && Notification.permission === "default") {
      try { await Notification.requestPermission(); } catch { /* sem permissão */ }
    }
    store.set("alerts", alertCfg);
  });
});

// O navegador só deixa tocar som depois de um clique na página: o áudio nasce no primeiro clique.
let audioCtx = null;
document.addEventListener("pointerdown", () => {
  try { audioCtx ||= new (window.AudioContext || window.webkitAudioContext)(); audioCtx.resume(); } catch { /* sem áudio */ }
}, { passive: true });
function beep() {
  if (!audioCtx) return;
  const t = audioCtx.currentTime;
  [880, 1320].forEach((freq, i) => {
    const o = audioCtx.createOscillator(), g = audioCtx.createGain(), at = t + i * 0.18;
    o.type = "sine";
    o.frequency.value = freq;
    g.gain.setValueAtTime(0.0001, at);
    g.gain.exponentialRampToValueAtTime(0.25, at + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, at + 0.16);
    o.connect(g).connect(audioCtx.destination);
    o.start(at);
    o.stop(at + 0.17);
  });
}

function toast(title, body = "") {
  const el = document.createElement("div");
  el.className = "toast";
  el.innerHTML = `<b>${esc(title)}</b>${body ? `<span>${esc(body)}</span>` : ""}`;
  el.addEventListener("click", () => el.remove());
  $("#toasts").appendChild(el);
  while ($("#toasts").children.length > 5) $("#toasts").firstChild.remove();
  setTimeout(() => el.remove(), 9000);
}

function notify(title, body) {
  toast(title, body);
  if (alertCfg.sound) beep();
  if (alertCfg.flash) api("/api/attention", { method: "POST" }).catch(() => {});
  if (alertCfg.desktop && document.hidden && "Notification" in window && Notification.permission === "granted") {
    try { new Notification(title, { body }); } catch { /* sem notificação */ }
  }
}
$("#al-test").addEventListener("click", () => notify("Aviso de teste", "É assim que o app avisa quando uma quest fica pronta ou um material chega no limite."));

// Compara com a última leitura do farm: só avisa o que acabou de acontecer.
const alertSeen = { init: false, ready: new Set(), cap: new Set(), goal: new Set(), goalAll: false, goalId: null };
window.farmAlerts = (f) => {
  if (!f || !f.active) { alertSeen.init = false; return; }
  const g = goalStatus(f);
  const ready = new Set(f.quests.filter((q) => q.ready).map((q) => q.id));
  const cap = new Set(f.capped.map((i) => i.itemId));
  const goalDone = new Set(g ? g.rows.filter((r) => r.done).map((r) => r.key) : []);
  if (alertSeen.init) {
    f.quests.filter((q) => q.ready && !alertSeen.ready.has(q.id)).forEach((q) => notify("Quest pronta para entregar", q.name));
    f.capped.filter((i) => !alertSeen.cap.has(i.itemId))
      .forEach((i) => notify("Material no limite", `${i.name} (${fmt(i.now)}/${fmt(i.stack)}): o que dropar agora se perde`));
    if (g && g.id === alertSeen.goalId) {
      if (g.allDone && !alertSeen.goalAll) notify("Objetivo completo!", `Você já juntou tudo para ${g.name}`);
      else g.rows.filter((r) => r.done && !alertSeen.goal.has(r.key))
        .forEach((r) => notify("Material do objetivo completo", `${r.name}: ${fmt(r.have)}/${fmt(r.need)}`));
    }
  }
  Object.assign(alertSeen, { init: true, ready, cap, goal: goalDone, goalAll: !!g?.allDone, goalId: g?.id ?? null });
};

/* ================= objetivo do farm (fixado no planejador) ================= */
const goalKey = () => `farmGoal:${charKey()}`;
const getGoal = () => store.get(goalKey(), null);
window.isGoal = (name) => getGoal()?.name === name;
window.pinGoal = (r, t) => {
  if (window.isGoal(r.root.name)) {
    store.set(goalKey(), null);
    toast("Objetivo desafixado", r.root.name);
    return;
  }
  // "1,000,000 Gold x2" e as compras em gold viram uma linha só de Gold (comparada com o gold do personagem).
  const goldLeaf = (x) => /^\s*[\d][\d,.]*\s*(k|m)?\s*gold\s*$/i.exec(x.n.name);
  let gold = t.gold || 0;
  t.leaves.forEach((x) => {
    const m = goldLeaf(x);
    if (m) gold += Number(m[0].replace(/[^\d]/g, "")) * ({ k: 1e3, m: 1e6 }[(m[1] || "").toLowerCase()] || 1) * Math.max(0, x.need - x.n.have);
  });
  store.set(goalKey(), {
    id: Date.now(), name: r.root.name, slug: r.root.slug || null, gold,
    mats: t.leaves.filter((x) => !goldLeaf(x))
      .map((x) => ({ name: x.n.name, slug: x.n.slug || null, need: x.need, have: Math.min(x.n.have, x.need), perRun: !!x.perRun })),
  });
  toast("Objetivo fixado", `${r.root.name}: acompanhe o progresso em Farm ao vivo`);
};

// Quanto de cada material você tem agora: o número do jogo (iQtyNow) ou o da captura + o que ganhou.
function goalStatus(f) {
  const g = getGoal();
  if (!g) return null;
  const byName = new Map((f?.items || []).map((i) => [normName(i.name), i]));
  const rows = g.mats.map((m) => {
    const it = byName.get(normName(m.name));
    const have = it ? (it.now != null ? it.now : m.have + it.gained - it.used) : m.have;
    const left = Math.max(0, m.need - have), per = it?.perHour || 0;
    return { ...m, key: normName(m.name), have, left, perHour: per, farming: !!it,
             etaMin: left ? (per ? Math.round((left / per) * 60) : null) : 0, done: left === 0 };
  });
  if (g.gold) {
    const have = (state.data?.player?.gold || 0) + (f?.active ? f.gold : 0), per = f?.active ? f.goldPerHour : 0;
    const left = Math.max(0, g.gold - have);
    rows.unshift({ name: "Gold", need: g.gold, have, left, perHour: per, farming: !!(f?.active && f.gold), key: "__gold",
                   etaMin: left ? (per ? Math.round((left / per) * 60) : null) : 0, done: left === 0 });
  }
  const open = rows.filter((r) => !r.done);
  return { id: g.id, name: g.name, slug: g.slug, rows, allDone: !open.length, ready: rows.length - open.length,
           etaAll: open.length && open.every((r) => r.etaMin != null) ? Math.max(...open.map((r) => r.etaMin)) : null };
}

function renderGoal(f) {
  const box = $("#farm-goal"), g = goalStatus(f);
  box.hidden = !g;
  if (!g) return;
  const rows = [...g.rows].sort((a, b) => a.done - b.done || (b.key === "__gold") - (a.key === "__gold") || b.farming - a.farming || a.name.localeCompare(b.name));
  const shown = rows.slice(0, 14);
  box.innerHTML = `
    <header><h3>Objetivo: ${g.slug ? `<a href="#" data-wiki="${esc(g.slug)}">${esc(g.name)}</a>` : esc(g.name)}</h3>
      <span class="hint">${g.allDone ? "Tudo pronto: vá fazer o merge/entregar!" : `${g.ready} de ${g.rows.length} materiais completos${g.etaAll != null ? ` · ~${fmtMin(g.etaAll)} no ritmo atual` : ""}`}</span></header>
    ${bar(pct(g.ready, g.rows.length), g.allDone)}
    <div class="goal-rows">${shown.map((r) => `
      <div class="goal-row ${r.done ? "done" : ""} ${r.farming ? "farming" : ""}">
        <div class="name">${r.slug ? `<a href="#" data-wiki="${esc(r.slug)}">${esc(r.name)}</a>` : esc(r.name)}${r.perRun ? ` <span class="muted small">(por entrega)</span>` : ""}</div>
        <div class="muted small">${fmt(Math.min(r.have, r.need))}/${fmt(r.need)}${r.done ? " ✓" : r.perHour ? ` · ${fmt(r.perHour)}/h · ~${fmtMin(r.etaMin)}` : r.farming ? "" : " · não está caindo agora"}</div>
        ${bar(pct(r.have, r.need), r.done)}
      </div>`).join("")}</div>
    ${rows.length > shown.length ? `<p class="muted small">e mais ${rows.length - shown.length} materiais no planejador.</p>` : ""}
    <div class="goal-actions">
      <button class="btn btn-sm" id="goal-open">Abrir no planejador</button>
      <button class="btn btn-sm" id="goal-unpin">Desafixar</button>
    </div>`;
  $("#goal-open").addEventListener("click", () => { showTab("planner"); $("#plan-q").value = g.name; runPlan(g.name, g.slug); });
  $("#goal-unpin").addEventListener("click", () => { store.set(goalKey(), null); renderGoal(f); });
}

/* ================= próximos ranks e bônus equipados ================= */
function renderProgress(f) {
  const p = f?.progress;
  const rows = [];
  if (p?.level) {
    const l = p.level;
    rows.push(`<div class="prog"><div class="name">Nível ${l.level} → ${l.level + 1}</div>
      <div class="sub">Faltam ${fmt(l.left)} XP${l.etaMin != null && f.expPerHour ? ` · ~${fmtMin(l.etaMin)}` : ""}</div>${bar(pct(l.exp, l.expToLevel))}</div>`);
  }
  if (p?.class) {
    const c = p.class;
    rows.push(`<div class="prog"><div class="name">${esc(c.name)} · rank ${c.rank}</div>
      <div class="sub">${c.rank >= 10 ? "Rank máximo" : `Faltam ${fmt(c.nextLeft)} CP para o rank ${c.rank + 1}${c.perHour ? ` (~${fmtMin(c.nextEtaMin)}) · rank 10 em ~${fmtMin(c.maxEtaMin)}` : ""}`}</div>
      ${bar(c.rank >= 10 ? 100 : pct(302500 - c.maxLeft, 302500), c.rank >= 10)}</div>`);
  }
  (p?.factions || []).forEach((r) => rows.push(`<div class="prog"><div class="name">${esc(r.name)} · rank ${r.rank}</div>
    <div class="sub">+${fmt(r.gained)} rep · ${fmt(r.perHour)}/h${r.rank >= 10 ? " · rank máximo" : ` · próximo rank em ~${fmtMin(r.nextEtaMin)} · rank 10 em ~${fmtMin(r.maxEtaMin)}`}</div>
    ${bar(r.pct, r.rank >= 10)}</div>`));
  $("#farm-progress").innerHTML = rows.join("")
    || `<div class="none">Com a captura ligada desde o login, aparecem aqui o tempo até o próximo nível, o rank da classe equipada e o das facções que você estiver upando.</div>`;
}

function renderFarmGear(f) {
  const g = f?.gear || [];
  $("#farm-gear").innerHTML = g.map((b) => `
    <div class="prog">
      <div class="name">${esc(b.label)} <span class="muted small">+${b.current}% agora · até +${b.best}%</span></div>
      ${b.swaps.length ? b.swaps.map((s) => `<div class="sub swap">${esc(s.slotLabel)}: <b>${esc(s.name)}</b> (+${s.pct}%)${s.section === "bank" ? ` <span class="tag">no banco</span>` : ""}
        ${s.curName ? `<span class="muted">no lugar de ${esc(s.curName)}${s.curPct ? ` (+${s.curPct}%)` : ""}</span>` : ""}</div>`).join("")
        : `<div class="sub good">✓ Você já usa o melhor que tem</div>`}
    </div>`).join("")
    || `<div class="none">Com a captura ligada, mostra o bônus de gold, XP, class points e reputação que você está usando e qual item seu dá mais.</div>`;
}

/* ================= mapas que mais rendem ================= */
const mapsState = { at: 0, data: null, sort: "goldPerHour" };
window.loadFarmMaps = async (force = false) => {
  if (!force && Date.now() - mapsState.at < 30000 && mapsState.data) return drawMaps();
  mapsState.at = Date.now();
  const c = state.data?.character;
  mapsState.data = await api(`/api/farm/history${c ? `?character=${encodeURIComponent(c)}` : ""}`).catch(() => null);
  drawMaps();
};
const MAP_COLS = [["killsPerHour", "Kills/h"], ["goldPerHour", "Gold/h"], ["expPerHour", "XP/h"], ["cpPerHour", "CP/h"],
                  ["repPerHour", "Rep/h"], ["questsPerHour", "Quests/h"]];
function drawMaps() {
  const maps = [...(mapsState.data?.maps || [])].sort((a, b) => b[mapsState.sort] - a[mapsState.sort]);
  $("#farm-maps").innerHTML = maps.length ? `
    <div class="table-wrap"><table class="maps-table"><thead><tr><th>Mapa</th><th class="num">Tempo</th>
      ${MAP_COLS.map(([k, l]) => `<th class="num ${k === mapsState.sort ? "sorted" : ""}" data-msort="${k}">${l}</th>`).join("")}</tr></thead>
      <tbody>${maps.slice(0, 25).map((m) => `<tr><td>${esc(m.map)}</td><td class="num">${fmtDur(m.sec)}</td>
        ${MAP_COLS.map(([k]) => `<td class="num">${fmt(m[k])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
    <p class="muted small">Clique numa coluna para ordenar. Cada "Nova sessão" e cada "Parar e salvar" guarda a sessão aqui.</p>`
    : `<div class="none">Ainda sem sessões. Farme com a captura ligada: o tempo e os ganhos de cada mapa vão sendo somados.</div>`;
}
$("#farm-maps").addEventListener("click", (e) => {
  const th = e.target.closest("[data-msort]");
  if (th) { mapsState.sort = th.dataset.msort; drawMaps(); }
});

window.renderFarmExtras = (f) => {
  renderGoal(f);
  renderProgress(f);
  renderFarmGear(f);
  window.loadFarmMaps();
};

/* ================= planejador: material no banco e planos salvos ================= */
const secIdx = { data: null, map: new Map() };
function sectionQty() {
  if (secIdx.data !== state.data) {
    secIdx.data = state.data;
    secIdx.map = new Map();
    (state.data?.items || []).forEach((i) => {
      const k = normName(i.name), e = secIdx.map.get(k) || { inventory: 0, bank: 0, house: 0 };
      e[i.section] = (e[i.section] || 0) + i.qty;
      secIdx.map.set(k, e);
    });
  }
  return secIdx.map;
}
window.bankNote = (x) => {
  const e = sectionQty().get(normName(x.n.name));
  if (!e || !e.bank || e.inventory >= x.need) return "";
  return `<span class="pn-tag bank" title="Quests e merges só contam o que está no inventário">${fmt(e.bank)} no banco: leve ao inventário</span>`;
};

const plansKey = () => `plans:${charKey()}`;
window.savePlanSummary = (r, t, ready, total) => {
  const list = store.get(plansKey(), []).filter((p) => p.name !== r.root.name);
  if (!r.root.ok && total) {
    // mats: o que a Limpeza não deve mandar descartar (materiais e itens intermediários do plano).
    // A árvore inteira (não só o que falta): o que você já juntou é justamente o que não pode sumir.
    const names = new Set(), seen = new Set();
    const walk = (n) => {
      if (!n || seen.has(n)) return;
      seen.add(n);
      if (n.kind === "item" && n !== r.root && n.name) names.add(n.name);
      (n.children || []).forEach(walk);
      walk(n.quest);
    };
    walk(r.root);
    const mats = [...names].slice(0, 300);
    list.unshift({ name: r.root.name, slug: r.root.slug || null, ready, total, quests: t.quests.length, at: Date.now(), mats });
  }
  store.set(plansKey(), list.slice(0, 30));
};
const planTip = $("#plan-out").innerHTML;
window.renderSavedPlans = () => {
  const list = store.get(plansKey(), []).map((p) => ({ ...p, pct: pct(p.ready, p.total) })).sort((a, b) => b.pct - a.pct);
  $("#plan-out").innerHTML = (list.length ? `
    <div class="card saved-plans"><header><h3>Seus planos</h3><span class="hint">Do mais perto ao mais longe (na última vez que você abriu cada um)</span></header>
      ${list.map((p) => `<div class="row saved-plan" data-plan="${esc(p.name)}" data-slug="${esc(p.slug || "")}">
        <div style="min-width:0"><div class="name">${esc(p.name)} ${p.pct >= 80 ? `<span class="tag equip">Quase lá</span>` : ""}${window.isGoal(p.name) ? ` <span class="tag">Objetivo do farm</span>` : ""}</div>
          <div class="sub">${p.ready}/${p.total} materiais · ${p.quests} quests · ${new Date(p.at).toLocaleDateString("pt-BR")}</div></div>
        <div class="right">${p.pct}% ${bar(p.pct, p.pct >= 100)}<button class="ddel" data-forget title="Esquecer">×</button></div></div>`).join("")}
    </div>` : "") + planTip;
};
$("#plan-out").addEventListener("click", (e) => {
  const row = e.target.closest("[data-plan]");
  if (!row) return;
  if (e.target.closest("[data-forget]")) {
    store.set(plansKey(), store.get(plansKey(), []).filter((p) => p.name !== row.dataset.plan));
    window.renderSavedPlans();
    return;
  }
  $("#plan-q").value = row.dataset.plan;
  runPlan(row.dataset.plan, row.dataset.slug || null);
});

/* ================= dailies: Daily Quest Board e marcação automática ================= */
$("#daily-board").addEventListener("click", async () => {
  const box = $("#daily-picker");
  if (!box.hidden) { box.hidden = true; return; }
  box.hidden = false;
  box.innerHTML = `<div class="wiki-loading">Lendo a Daily Quest Board na wiki...</div>`;
  try {
    const p = await api("/api/wiki/page?slug=daily-quest-board-s-quests");
    const have = new Set(dailies.doc.items.map((i) => normName(i.name)));
    box.innerHTML = `
      <div class="picker-grid">${p.quests.map((q) => `<label class="toggle"><input type="checkbox" value="${q.index}"
        ${have.has(normName(q.title)) ? "checked disabled" : ""}> ${esc(q.title)}</label>`).join("")}</div>
      <div class="picker-actions"><button class="btn btn-accent btn-sm" id="daily-board-add" type="button">Adicionar selecionadas</button>
        <span class="muted small">Quests da Daily Quest Board (Yulgar's Inn). Algumas são só para membros.</span></div>`;
    $("#daily-board-add").addEventListener("click", async () => {
      $$("#daily-picker input:checked:not(:disabled)").forEach((c, n) => {
        const q = p.quests.find((x) => String(x.index) === c.value);
        if (q) dailies.doc.items.push({ id: Date.now().toString(36) + n, name: q.title, slug: p.slug, quest: q.index,
                                        note: "Daily Quest Board (Yulgar's Inn)", freq: "daily", doneAt: null });
      });
      box.hidden = true;
      renderDailies();
      await saveDailies();
    });
  } catch (err) {
    box.innerHTML = `<p class="wiki-error">Não consegui abrir a página da wiki (${esc(err.message)}).</p>`;
  }
});

// A captura marca a daily sozinha quando a quest é entregue; aqui a tela só acompanha.
let dailiesRev = null;
setInterval(() => {
  const rev = state.status?.dailiesRev;
  if (rev == null) return;
  if (dailiesRev != null && rev !== dailiesRev) {
    toast("Daily marcada como feita", "Você entregou uma quest da sua lista de dailies.");
    if ($("#tab-dailies").classList.contains("active")) loadDailies();
  }
  dailiesRev = rev;
}, 2000);

/* ================= busca rápida (Ctrl+K) ================= */
const pal = { items: [], i: 0, seq: 0, timer: null };
// Os comandos ! (searchCommandsCache, parsePaletteQuery, executePaletteCommand...) ficam no app.js.

function openPalette() {
  $("#palette").hidden = false;
  $("#palette-q").value = "";
  palRender("");
  setTimeout(() => $("#palette-q").focus(), 0);
}
const closePalette = () => { $("#palette").hidden = true; };
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    $("#palette").hidden ? openPalette() : closePalette();
  }
});
$("#quick-btn").addEventListener("click", openPalette);
$("#palette").addEventListener("click", (e) => {
  if (e.target.id === "palette") return closePalette();
  const li = e.target.closest("[data-pi]");
  if (li) palRun(Number(li.dataset.pi));
});
$("#palette-q").addEventListener("input", (e) => palRender(e.target.value));
$("#palette-q").addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    pal.i = Math.max(0, Math.min(pal.items.length - 1, pal.i + (e.key === "ArrowDown" ? 1 : -1)));
    palDraw();
  } else if (e.key === "Enter") {
    e.preventDefault();
    // Se for um comando, executa direto
    const raw = e.target.value.trim();
    if (raw.startsWith("!")) {
      const parsed = parsePaletteQuery(raw);
      if (executePaletteCommand(parsed.cmd, parsed.query)) return;
    }
    palRun(pal.i);
  } else if (e.key === "Escape") {
    closePalette();
  }
});

async function palRender(raw) {
  const q = raw.trim();
  const parsed = parsePaletteQuery(q);
  const f = fold(parsed.query);

  // Se for comando, mostra sugestões de comandos
  if (parsed.type === "command") {
    if (!searchCommandsCache) await loadSearchCommands();
    const matches = searchCommandsCache.commands.filter((c) =>
      c.trigger.startsWith(parsed.cmd) || c.aliases?.some((a) => a.startsWith(parsed.cmd)));
    if (matches.length) {
      pal.items = matches.map((c) => ({
        kind: "Comando", title: c.trigger, sub: `${c.label} — ${c.desc}`,
        run: () => executePaletteCommand(c.trigger, parsed.query),
      }));
      pal.i = 0;
      palDraw();
      return;
    }
    // Comando não encontrado: cai pra busca normal
  }

  const out = [];
  if (parsed.type === "normal" && f.length >= 2) {
    (state.data?.items || []).filter((i) => fold(i.name).includes(f)).slice(0, 8).forEach((i) => out.push({
      kind: "Seu item", title: i.name,
      sub: `${i.type} · ${SECTION_LABELS[i.section] || i.section}${i.stack > 1 ? ` · ${fmt(i.qty)}` : ""}`,
      run: () => openItem(i.id),
    }));
  }
  if (parsed.type === "normal") {
    Object.entries(PAGES).forEach(([k, [t, sub]]) => {
      if (!f || fold(`${t} ${sub}`).includes(f)) out.push({ kind: "Tela", title: t, sub, run: () => showTab(k) });
    });
  }
  if (parsed.type === "normal" && f.length >= 2) {
    out.push({ kind: "Planejar", title: `Planejar “${q}”`, sub: "O que falta para você conseguir",
               run: () => { showTab("planner"); $("#plan-q").value = q; runPlan(q); } });
    out.push({ kind: "Wiki", title: `Buscar “${q}” na wiki`, sub: "Quests, itens, monstros, locais",
               run: () => { showTab("wiki"); $("#wiki-q").value = q; wikiSearch(q, true, true); } });
  }
  pal.items = out;
  pal.i = 0;
  palDraw();
  clearTimeout(pal.timer);
  const seq = ++pal.seq;
  if (parsed.type === "normal" && f.length >= 3) {
    pal.timer = setTimeout(async () => {
      try {
        const r = await api(`/api/wiki/search?q=${encodeURIComponent(q)}`);
        if (seq !== pal.seq) return;
        pal.items = [...pal.items, ...r.results.slice(0, 6).map((w) => ({
          kind: "Wiki", title: w.title, sub: w.from ? `em ${w.from}` : KIND_LABEL[w.kind] || w.kind,
          run: () => { showTab("wiki"); wiki.history = []; openWikiPage(w.slug, { quest: w.quest ?? null }); },
        }))];
        palDraw();
      } catch { /* sem wiki: fica o que tem */ }
    }, 250);
  }
}
function palDraw() {
  $("#palette-list").innerHTML = pal.items.map((it, i) => `
    <li data-pi="${i}" class="${i === pal.i ? "active" : ""}"><span class="kind">${esc(it.kind)}</span>
      <div style="min-width:0"><b>${esc(it.title)}</b>${it.sub ? `<small>${esc(it.sub)}</small>` : ""}</div></li>`).join("")
    || `<li class="none">Nada encontrado.</li>`;
  $("#palette-list .active")?.scrollIntoView({ block: "nearest" });
}
function palRun(i) {
  const it = pal.items[i];
  if (!it) return;
  closePalette();
  it.run();
}
