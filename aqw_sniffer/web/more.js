/* Telas novas: Combate, Personagens, Forge, evolução no Histórico, card da build, diagnóstico e
   semanais dos Ultras. Usa os ajudantes de app.js/features.js/extras.js ($, api, esc, fmt, stat, toast...). */

const jsonPost = (path, body, method = "POST") =>
  api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) });
const srcParam = () => (state.source ? `?path=${encodeURIComponent(state.source)}` : "");
const fmtShort = (n) => {
  const v = Number(n || 0), a = Math.abs(v);
  if (a >= 1e9) return `${(v / 1e9).toFixed(1).replace(".", ",")} bi`;
  if (a >= 1e6) return `${(v / 1e6).toFixed(1).replace(".", ",")} mi`;
  if (a >= 1e4) return `${Math.round(v / 1e3)} mil`;
  return fmt(v);
};
const signed = (n) => (n > 0 ? `+${fmt(n)}` : n < 0 ? `−${fmt(-n)}` : "0");
const STATUS_ICON = { ok: "✓", warn: "!", fail: "✕", info: "i" };

/* ---------- dica flutuante usada pelos gráficos ---------- */
const vizTip = (() => {
  const el = document.createElement("div");
  el.className = "viz-tip";
  el.hidden = true;
  document.body.appendChild(el);
  return {
    show(html, x, y) {
      el.innerHTML = html;
      el.hidden = false;
      const w = el.offsetWidth, h = el.offsetHeight;
      el.style.left = `${Math.min(window.innerWidth - w - 8, Math.max(8, x - w / 2))}px`;
      el.style.top = `${y - h - 12 < 8 ? y + 16 : y - h - 12}px`;
    },
    hide() { el.hidden = true; },
  };
})();

/* ============================================================
   COMBATE
   ============================================================ */
const combatView = { timer: null, seen: new Set(), bg: null };

function renderCombat(c, hist) {
  const cur = c.current || (c.fights || [])[0];
  $("#combat-dot").classList.toggle("on", !!c.current?.active);
  $("#combat-stats").innerHTML = [
    stat(cur ? fmt(cur.dps) : "—", cur?.active ? "DPS agora" : "DPS da última luta"),
    stat(cur ? fmt(cur.maxHit) : "—", "Maior golpe"),
    stat(cur ? `${cur.critPct}%` : "—", "Críticos"),
    stat(fmt(c.deaths || 0), "Mortes na sessão"),
  ].join("");
  $("#combat-target").textContent = cur
    ? `${cur.target || "—"} · ${cur.class || "classe ?"} · ${fmtDur(Math.round(cur.sec))}${cur.active ? " · lutando" : ""}`
    : c.running ? "Ataque um monstro" : "Ligue a captura na aba Captura";
  $("#combat-current").innerHTML = cur ? `
    <div class="kv-grid">
      <span>Dano total</span><b>${fmt(cur.damage)}</b>
      <span>Dano no alvo (pela vida dele)</span><b>${fmt(cur.targetDamage)} · ${fmt(cur.targetDps)}/s</b>
      <span>Acertos / críticos</span><b>${fmt(cur.hits)} / ${fmt(cur.crits)}</b>
      <span>Erros e esquivas</span><b>${fmt(cur.misses + cur.dodges)} (${cur.missPct}%)</b>
      <span>Dano recebido</span><b>${fmt(cur.taken)}</b>
      <span>Cura</span><b>${fmt(cur.healed)}</b>
      <span>Kills</span><b>${fmt(cur.kills)}</b>
    </div>` : `<div class="none muted">Nenhuma luta ainda nesta sessão.</div>`;

  // Ultra boss: barra de vida e regras do guia
  const b = c.boss;
  $("#combat-boss-hint").textContent = c.rules ? `${c.rules} avisos carregados do Guia dos Ultras` : "Avisos do Guia dos Ultras";
  $("#combat-boss").innerHTML = b ? `
    <div class="boss-name"><b>${esc(b.name)}</b><span class="muted small">${esc(b.ultra)}</span></div>
    <div class="hpbar" role="meter" aria-valuenow="${b.pct}" aria-valuemin="0" aria-valuemax="100" aria-label="Vida do boss">
      <span style="width:${Math.max(0, Math.min(100, b.pct))}%"></span></div>
    <div class="boss-hp"><span>${fmt(b.hp)} / ${fmt(b.hpMax)}</span><b>${b.pct.toLocaleString("pt-BR")}%</b></div>`
    : `<div class="none muted">Entre no mapa de um Ultra (ex.: /join ultradarkon) para ver a vida do boss e os avisos na hora certa.</div>`;

  // Grupo
  const party = c.party || [];
  $("#combat-party").innerHTML = party.length ? party.map((p) => `
    <div class="row party-row${p.dead ? " dead" : ""}">
      <div style="min-width:0;flex:1"><div class="name">${esc(p.name)}</div>
        <div class="hpbar sm"><span style="width:${p.pct ?? 0}%"></span></div></div>
      <div class="right">${p.dead ? `<span class="tag hot">morto</span>` : `${p.pct ?? "?"}%`}</div>
    </div>`).join("") : `<div class="none">Ninguém visto no mapa ainda.</div>`;

  // Dano por classe (barras horizontais, uma cor só: é magnitude)
  const rows = (hist?.byClass?.length ? hist.byClass : c.byClass || []).slice(0, 10);
  const max = Math.max(1, ...rows.map((r) => r.dps));
  $("#combat-classes").innerHTML = rows.length ? `<div class="hbars">${rows.map((r) => `
    <div class="hbar" tabindex="0" data-tip="${esc(`<b>${esc(r.class)}</b><br>${fmt(r.dps)} de dano por segundo<br>${fmt(r.fights)} lutas · ${fmtDur(r.sec)}<br>Maior golpe ${fmt(r.maxHit)}${r.deaths ? ` · ${fmt(r.deaths)} mortes` : ""}`)}">
      <span class="hbar-label">${esc(r.class)}</span>
      <span class="hbar-track"><span style="width:${(r.dps / max) * 100}%"></span></span>
      <span class="hbar-val">${fmt(r.dps)}</span>
    </div>`).join("")}</div>`
    : `<div class="none muted">Lute com classes diferentes para comparar o dano.</div>`;

  const fights = (c.fights || []).filter((f) => f.damage || f.taken);
  $("#combat-log").innerHTML = fights.length ? `
    <div class="table-wrap"><table class="data-table"><thead><tr>
      <th>Alvo</th><th>Classe</th><th class="num">Tempo</th><th class="num">Dano</th><th class="num">DPS</th>
      <th class="num">Maior golpe</th><th class="num">Crít.</th><th class="num">Recebido</th><th class="num">Mortes</th></tr></thead>
      <tbody>${fights.map((f) => `<tr><td>${esc(f.target || "—")}</td><td>${esc(f.class || "—")}</td>
        <td class="num">${fmtDur(Math.round(f.sec))}</td><td class="num">${fmt(f.damage)}</td><td class="num">${fmt(f.dps)}</td>
        <td class="num">${fmt(f.maxHit)}</td><td class="num">${f.critPct}%</td><td class="num">${fmt(f.taken)}</td>
        <td class="num">${fmt(f.deaths)}</td></tr>`).join("")}</tbody></table></div>`
    : `<div class="none muted">As lutas aparecem aqui quando terminam.</div>`;

  renderCombatAlerts(c.alerts || []);
}

function renderCombatAlerts(alerts) {
  $("#combat-alerts").innerHTML = alerts.map((a) => `
    <div class="combat-alert ${esc(a.level)}"><span class="ca-icon" aria-hidden="true">${a.level === "danger" ? "⚠" : "!"}</span>
      <span>${esc(a.text)}</span><span class="ca-left">${Math.ceil(a.left)}s</span></div>`).join("");
}

// Aviso novo de perigo: som e notificação mesmo fora da aba Combate.
function announceAlerts(alerts) {
  for (const a of alerts) {
    if (combatView.seen.has(a.id)) continue;
    combatView.seen.add(a.id);
    if (a.level === "danger" && a.key !== "test") {
      toast("Combate", a.text);
      if (alertCfg.sound) beep();
    }
  }
  if (combatView.seen.size > 200) combatView.seen = new Set([...combatView.seen].slice(-50));
}

async function pollCombat() {
  clearTimeout(combatView.timer);
  if (!$("#tab-combat").classList.contains("active")) return;
  try {
    const [c, hist] = await Promise.all([api("/api/combat"), combatView.histAt > Date.now() - 30000 ? combatView.hist : api("/api/combat/history")]);
    if (hist !== combatView.hist) { combatView.hist = hist; combatView.histAt = Date.now(); }
    renderCombat(c, hist);
    announceAlerts(c.alerts || []);
  } catch { /* servidor ocupado: tenta de novo */ }
  combatView.timer = setTimeout(pollCombat, 1000);
}
tabHooks.combat = () => { combatView.histAt = 0; pollCombat(); };
$("#combat-reset").addEventListener("click", async () => {
  if (!confirm("Zerar o medidor? As lutas desta sessão são salvas no histórico de dano por classe antes.")) return;
  await api("/api/combat/reset", { method: "POST" }).catch(() => null);
  combatView.histAt = 0;
  pollCombat();
});
$("#combat-test").addEventListener("click", async () => {
  await api("/api/combat/test-alert", { method: "POST" }).catch(() => null);
  if (alertCfg.sound) beep();
  pollCombat();
});
// Fora da aba: olha os avisos a cada 3 s enquanto a captura está ligada.
combatView.bg = setInterval(async () => {
  if (document.hidden || $("#tab-combat").classList.contains("active") || !state.status?.running) return;
  try {
    const c = await api("/api/combat");
    $("#combat-dot").classList.toggle("on", !!c.current?.active);
    announceAlerts(c.alerts || []);
  } catch { /* nada */ }
}, 3000);

/* Dica nas barras de classe */
document.addEventListener("pointerover", (e) => {
  const t = e.target.closest?.("[data-tip]");
  if (!t) return;
  const r = t.getBoundingClientRect();
  vizTip.show(t.dataset.tip, r.left + r.width / 2, r.top);
});
document.addEventListener("pointerout", (e) => { if (e.target.closest?.("[data-tip]")) vizTip.hide(); });
document.addEventListener("focusin", (e) => {
  const t = e.target.closest?.("[data-tip]");
  if (t) { const r = t.getBoundingClientRect(); vizTip.show(t.dataset.tip, r.left + r.width / 2, r.top); }
});
document.addEventListener("focusout", () => vizTip.hide());

/* ============================================================
   PERSONAGENS
   ============================================================ */
const charsView = { timer: null };

async function renderCharacters() {
  const [ov, goal] = await Promise.all([api("/api/characters").catch(() => ({ characters: [] })),
                                         api("/api/characters/goal").catch(() => ({ active: false }))]);
  const list = ov.characters || [];
  $("#chars-cards").innerHTML = list.length ? list.map((c) => `
    <article class="card char-mini">
      <header><h3>${esc(c.character)}</h3><span class="hint">Nível ${esc(c.level ?? "?")} · captura de ${esc((c.capturedAt || "").slice(0, 10).split("-").reverse().join("/"))}</span></header>
      <div class="kv-grid">
        <span>Gold</span><b>${fmt(c.gold)}</b>
        <span>ACs</span><b>${fmt(c.coins)}</b>
        <span>Inventário / banco / casa</span><b>${fmt(c.counts.inventory)} / ${fmt(c.counts.bank)} / ${fmt(c.counts.house)}</b>
        <span>Classes (rank 10)</span><b>${fmt(c.classes)} (${fmt(c.classesR10)})</b>
        <span>Facções (rank 10)</span><b>${fmt(c.factions)} (${fmt(c.factionsR10)})</b>
      </div>
    </article>`).join("") : `<div class="empty"><p>Nenhuma captura ainda. Entre no jogo com a captura ligada em cada personagem.</p></div>`;

  if (!goal.active) {
    $("#chars-goal").innerHTML = `<div class="none muted">Fixe um objetivo na aba <a href="#" data-goto="goal">Objetivo</a> para ver os materiais dele em cada personagem.</div>`;
  } else {
    const names = goal.characters || [];
    $("#chars-goal").innerHTML = `<p class="muted small">Objetivo: <b>${esc(goal.name)}</b></p>
      <div class="table-wrap"><table class="data-table"><thead><tr><th>Material</th><th class="num">Precisa</th>
        ${names.map((n) => `<th class="num">${esc(n)}</th>`).join("")}<th class="num">Somado</th></tr></thead>
      <tbody>${goal.materials.map((m) => {
        const per = Object.fromEntries(m.characters.map((c) => [c.character, c]));
        return `<tr><td>${esc(m.name)}</td><td class="num">${fmt(m.need)}</td>
          ${names.map((n) => { const c = per[n]; return `<td class="num" title="${c ? `inventário ${fmt(c.inventory)} · banco ${fmt(c.bank)} · casa ${fmt(c.house)}` : ""}">${c ? fmt(c.total) : "—"}</td>`; }).join("")}
          <td class="num"><b>${fmt(m.total)}</b> ${m.total >= m.need ? `<span class="tag equip">✓ dá</span>` : ""}</td></tr>`;
      }).join("")}</tbody></table></div>
      <p class="muted small">Itens não passam de um personagem para outro sozinhos: use o banco compartilhado só onde o jogo permite.</p>`;
  }
  if ($("#chars-q").value.trim()) searchCharacters();
}

async function searchCharacters() {
  const q = $("#chars-q").value.trim();
  if (q.length < 2) { $("#chars-results").innerHTML = `<div class="none">Digite pelo menos 2 letras.</div>`; return; }
  const r = await api(`/api/characters/search?q=${encodeURIComponent(q)}`).catch(() => ({ items: [] }));
  if ($("#chars-q").value.trim() !== q) return;
  $("#chars-results").innerHTML = r.items.length ? r.items.map((it) => `
    <div class="row"><div style="min-width:0">
      <div class="name">${esc(it.name)}</div>
      <div class="sub">${esc(it.type || "")}${it.ac ? " · AC" : ""}${it.member ? " · Member" : ""} — ${it.where.map((w) =>
        `${esc(w.character)}: ${SECTION_LABELS[w.section] || esc(w.section)}${w.classRank ? ` (rank ${w.classRank})` : w.qty > 1 ? ` ×${fmt(w.qty)}` : ""}`).join(" · ")}</div>
    </div><div class="right">${it.total > 1 ? `×${fmt(it.total)}` : ""}</div></div>`).join("")
    : `<div class="none">Nada com "${esc(q)}" nas suas capturas.</div>`;
}
$("#chars-q").addEventListener("input", () => { clearTimeout(charsView.timer); charsView.timer = setTimeout(searchCharacters, 250); });
tabHooks.characters = renderCharacters;

/* ============================================================
   EVOLUÇÃO (Histórico): um gráfico pequeno por medida, cada um com a própria escala
   ============================================================ */
const TL_METRICS = [
  { key: "gold", label: "Gold" },
  { key: "items", label: "Itens (inventário + banco + casa)" },
  { key: "classesR10", label: "Classes no rank 10" },
  { key: "factionsR10", label: "Facções no rank 10" },
  { key: "rep", label: "Reputação somada" },
  { key: "coins", label: "ACs" },
];
const tlView = { data: null };
// "Itens" só conta nos dias em que a captura tem inventário E banco (sem o banco a linha cairia sem motivo).
const tlValue = (p, key) => key === "items"
  ? (p.inventory == null || p.bank == null) ? null : p.inventory + p.bank + (p.house || 0)
  : p[key] ?? null;
const fmtDay = (d) => { const [y, m, dd] = d.slice(0, 10).split("-"); return `${dd}/${m}`; };

function lineChart(points, key, label) {
  const pts = points.map((p, i) => ({ i, date: p.date, v: tlValue(p, key) })).filter((p) => p.v !== null);
  if (pts.length < 2) return "";
  const W = 320, H = 132, L = 8, R = 8, T = 14, B = 22;
  const t0 = Date.parse(pts[0].date), t1 = Date.parse(pts.at(-1).date);
  let lo = Math.min(...pts.map((p) => p.v)), hi = Math.max(...pts.map((p) => p.v));
  if (lo === hi) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * 0.12; lo -= pad; hi += pad;
  const x = (d) => L + ((Date.parse(d) - t0) / Math.max(1, t1 - t0)) * (W - L - R);
  const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const path = pts.map((p, i) => `${i ? "L" : "M"}${x(p.date).toFixed(1)},${y(p.v).toFixed(1)}`).join("");
  const first = pts[0], last = pts.at(-1), d = last.v - first.v;
  const grid = [0.25, 0.75].map((f) => T + f * (H - T - B));
  return `
    <figure class="tl-chart" data-key="${key}">
      <figcaption><span>${esc(label)}</span><b>${fmtShort(last.v)}</b>
        <span class="tl-delta ${d > 0 ? "up" : d < 0 ? "down" : ""}">${d > 0 ? "▲" : d < 0 ? "▼" : "="} ${fmtShort(Math.abs(d))}</span></figcaption>
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}: de ${fmt(first.v)} para ${fmt(last.v)}">
        ${grid.map((g) => `<line class="tl-gridline" x1="${L}" x2="${W - R}" y1="${g}" y2="${g}"/>`).join("")}
        <line class="tl-axis" x1="${L}" x2="${W - R}" y1="${H - B}" y2="${H - B}"/>
        <path class="tl-line" d="${path}"/>
        <line class="tl-cross" x1="0" x2="0" y1="${T}" y2="${H - B}" hidden/>
        ${pts.map((p) => `<circle class="tl-dot" cx="${x(p.date).toFixed(1)}" cy="${y(p.v).toFixed(1)}" r="4"/>`).join("")}
        <text class="tl-tick" x="${L}" y="${H - 6}">${fmtDay(first.date)}</text>
        <text class="tl-tick" x="${W - R}" y="${H - 6}" text-anchor="end">${fmtDay(last.date)}</text>
        ${pts.map((p, i) => {
          const x0 = i ? (x(pts[i - 1].date) + x(p.date)) / 2 : 0;
          const x1 = i < pts.length - 1 ? (x(p.date) + x(pts[i + 1].date)) / 2 : W;
          return `<rect class="tl-hit" x="${x0.toFixed(1)}" y="0" width="${(x1 - x0).toFixed(1)}" height="${H}"
            data-x="${x(p.date).toFixed(1)}" data-date="${esc(p.date)}" data-v="${p.v}" data-d="${i ? p.v - pts[i - 1].v : ""}"/>`;
        }).join("")}
      </svg>
    </figure>`;
}

function renderTimeline() {
  const t = tlView.data;
  if (!t || (t.points || []).length < 2) {
    $("#tl-out").innerHTML = `<div class="none muted">Precisa de capturas em pelo menos 2 dias diferentes deste personagem.</div>`;
    $("#tl-hint").textContent = "Uma marca por dia com captura";
    return;
  }
  $("#tl-hint").textContent = `${t.points.length} dias com captura, de ${fmtDay(t.from)} a ${fmtDay(t.to)}`;
  if (tlView.table) {
    $("#tl-out").innerHTML = `<div class="table-wrap"><table class="data-table"><thead><tr><th>Dia</th>
      ${TL_METRICS.map((m) => `<th class="num">${esc(m.label)}</th>`).join("")}</tr></thead><tbody>
      ${t.points.map((p) => `<tr><td>${esc(p.date.slice(0, 10).split("-").reverse().join("/"))}</td>
        ${TL_METRICS.map((m) => { const v = tlValue(p, m.key); return `<td class="num">${v === null ? "—" : fmt(v)}</td>`; }).join("")}</tr>`).join("")}
      </tbody></table></div>`;
    return;
  }
  $("#tl-out").innerHTML = TL_METRICS.map((m) => lineChart(t.points, m.key, m.label)).join("")
    || `<div class="none muted">Sem dados suficientes.</div>`;
}

$("#tl-out").addEventListener("pointermove", (e) => {
  const hit = e.target.closest?.(".tl-hit");
  const svg = e.target.closest?.("svg");
  $$("#tl-out .tl-cross").forEach((c) => { if (!svg || !svg.contains(c)) c.setAttribute("hidden", ""); });
  if (!hit) { vizTip.hide(); return; }
  const cross = svg.querySelector(".tl-cross");
  cross.removeAttribute("hidden");
  cross.setAttribute("x1", hit.dataset.x); cross.setAttribute("x2", hit.dataset.x);
  const label = hit.closest("figure").querySelector("figcaption span").textContent;
  const d = hit.dataset.d === "" ? null : Number(hit.dataset.d);
  vizTip.show(`<b>${esc(hit.dataset.date.slice(0, 10).split("-").reverse().join("/"))}</b><br>${esc(label)}: ${fmt(hit.dataset.v)}${d === null ? "" : `<br>${signed(d)} desde a anterior`}`,
    e.clientX, hit.getBoundingClientRect().top + 10);
});
$("#tl-out").addEventListener("pointerleave", () => { vizTip.hide(); $$("#tl-out .tl-cross").forEach((c) => c.setAttribute("hidden", "")); });

async function loadTimeline() {
  const ch = $("#tl-char").value;
  if (!ch) return;
  tlView.data = await api(`/api/timeline?character=${encodeURIComponent(ch)}`).catch(() => null);
  renderTimeline();
}
async function setupTimeline() {
  const ov = await api("/api/characters").catch(() => ({ characters: [] }));
  const names = ov.characters.map((c) => c.character);
  const prev = $("#tl-char").value || state.data?.character;
  $("#tl-char").innerHTML = names.map((n) => `<option>${esc(n)}</option>`).join("");
  if (names.includes(prev)) $("#tl-char").value = prev;
  await loadTimeline();
}
$("#tl-char").addEventListener("change", loadTimeline);
$("#tl-table").addEventListener("click", () => {
  tlView.table = !tlView.table;
  $("#tl-table").textContent = tlView.table ? "Ver gráficos" : "Ver tabela";
  renderTimeline();
});
{
  const prevHist = tabHooks.history;
  tabHooks.history = async () => { await prevHist?.(); setupTimeline(); };
}

/* ============================================================
   FORGE
   ============================================================ */
const forgeView = { data: null, timer: null, open: new Set() };

function renderForge() {
  const f = forgeView.data;
  if (!f) return;
  if (f.running) {
    $("#forge-out").innerHTML = `<div class="empty"><p>Lendo as páginas da Forge na AQW Wiki (só na primeira vez)...</p></div>`;
    return;
  }
  if (f.error || !f.slots) {
    $("#forge-out").innerHTML = `<div class="empty"><p>Não consegui ler a Forge na wiki${f.error ? `: ${esc(f.error)}` : ""}.</p></div>`;
    return;
  }
  $("#forge-stats").innerHTML = [
    stat(`${fmt(f.unlocked)}/${fmt(f.total)}`, "Liberados"),
    stat(fmt(f.ready), "Prontos para fazer"),
    stat(f.blacksmithing ?? "?", "Rank de Blacksmithing"),
    stat(f.level ?? "?", "Nível"),
  ].join("");
  $("#forge-note").textContent = f.character
    ? `Personagem: ${f.character}. Com a captura ligada, o enhancement é marcado sozinho quando você entrega a quest dele.`
    : "Carregue uma captura para comparar com o que você tem.";
  const hide = $("#forge-hide-done").checked;
  $("#forge-out").innerHTML = `<div class="grid">${f.slots.map((s) => `
    <article class="card">
      <header><h3>${esc(s.label)}</h3><span class="hint">${s.enhancements.filter((e) => e.unlocked).length}/${s.enhancements.length} liberados</span></header>
      <div class="forge-list">${s.enhancements.filter((e) => !hide || !e.unlocked).map((e) => forgeRow(e, f.character)).join("")
        || `<div class="none muted">Todos liberados.</div>`}</div>
    </article>`).join("")}</div>
    <p class="muted small" style="margin-top:12px">Fonte: <a href="#" data-open-url="${esc(f.source)}">AQW Wiki: Cysero's Forge quests</a>.
      Itens de outras contas não contam. "Ter X" vale para inventário ou banco.</p>`;
}

function forgeRow(e, character) {
  const id = `${e.slot}:${e.name}`;
  const missing = [...e.checks.filter((c) => !c.ok), ...e.items.filter((i) => !i.ok)].length;
  const status = e.unlocked ? `<span class="tag equip">✓ Liberado</span>`
    : e.ready ? `<span class="tag ac">★ Pronto para fazer</span>`
    : `<span class="tag warn">Falta${missing > 1 ? `m ${missing}` : " 1"}</span>`;
  const open = forgeView.open.has(id);
  return `
    <details class="forge-row${e.unlocked ? " done" : ""}" data-id="${esc(id)}" ${open ? "open" : ""}>
      <summary><span class="name">${esc(e.name)}</span>${status}</summary>
      <div class="forge-body">
        ${e.effect.length ? `<ul class="forge-effect">${e.effect.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>` : ""}
        <p class="small"><b>Quest:</b> <a href="#" data-wiki-search="${esc(e.quest || e.name)}">${esc(e.quest || "?")}</a>${e.note ? ` <span class="muted">(${esc(e.note)})</span>` : ""}</p>
        ${e.checks.length ? `<ul class="checks">${e.checks.map((c) => `<li class="${c.ok ? "ok" : c.unknown ? "unk" : "no"}">
          <span aria-hidden="true">${c.ok ? "✓" : c.unknown ? "?" : "✕"}</span> ${esc(c.label)}</li>`).join("")}</ul>` : ""}
        ${e.items.length ? `<p class="small"><b>Itens que a quest pede:</b></p><ul class="checks">${e.items.map((i) => `<li class="${i.ok ? "ok" : "no"}">
          <span aria-hidden="true">${i.ok ? "✓" : "✕"}</span> ${esc(i.name)} <span class="muted">${fmt(i.have)}/${fmt(i.qty)}</span></li>`).join("")}</ul>` : ""}
        ${e.costs?.length ? `<p class="muted small">Custo do enhancement: ${e.costs.map((c) => `nível ${c.level}: ${fmt(c.gold)} gold`).join(" · ")}</p>` : ""}
        ${character && e.quest ? `<label class="toggle"><input type="checkbox" data-forge-quest="${esc(e.quest)}" ${e.unlocked ? "checked" : ""}> Já liberei este</label>` : ""}
      </div>
    </details>`;
}

async function loadForge() {
  clearTimeout(forgeView.timer);
  forgeView.data = await api(`/api/forge${srcParam()}`).catch((err) => ({ error: err.message }));
  renderForge();
  if (forgeView.data?.running && $("#tab-forge").classList.contains("active")) forgeView.timer = setTimeout(loadForge, 1500);
}
tabHooks.forge = loadForge;
$("#forge-hide-done").addEventListener("change", renderForge);
$("#forge-out").addEventListener("toggle", (e) => {
  const d = e.target.closest?.("details.forge-row");
  if (d) d.open ? forgeView.open.add(d.dataset.id) : forgeView.open.delete(d.dataset.id);
}, true);
$("#forge-out").addEventListener("change", async (e) => {
  const box = e.target.closest("[data-forge-quest]");
  if (!box || !forgeView.data?.character) return;
  await jsonPost("/api/forge", { character: forgeView.data.character, quest: box.dataset.forgeQuest, done: box.checked }, "PUT").catch(() => null);
  loadForge();
});

/* Links externos (wiki/GitHub) abrem no navegador do Windows. */
document.addEventListener("click", (e) => {
  const a = e.target.closest("[data-open-url]");
  if (!a) return;
  e.preventDefault();
  jsonPost("/api/open-url", { url: a.dataset.openUrl }).catch(() => window.open(a.dataset.openUrl, "_blank"));
});

/* ============================================================
   DIAGNÓSTICO E ATUALIZAÇÃO (aba Captura)
   ============================================================ */
async function runDiagnostics() {
  $("#diag-run").disabled = true;
  $("#diag-out").innerHTML = `<div class="none muted">Verificando...</div>`;
  try {
    const d = await api("/api/diagnostics");
    const word = { ok: "Tudo certo", warn: "Funciona, com avisos", fail: "Tem algo impedindo a captura" }[d.overall] || "";
    $("#diag-hint").textContent = `${word} · ${d.at} · versão ${d.version}`;
    $("#diag-out").innerHTML = d.checks.map((c) => `
      <div class="diag ${esc(c.status)}">
        <span class="diag-icon" aria-label="${esc(c.status)}">${STATUS_ICON[c.status] || "?"}</span>
        <div><b>${esc(c.label)}</b>${c.detail ? `<span class="muted"> — ${esc(c.detail)}</span>` : ""}
          ${c.fix && c.status !== "ok" ? `<div class="diag-fix">${esc(c.fix)}</div>` : ""}</div>
      </div>`).join("");
  } catch (e) {
    $("#diag-out").innerHTML = `<div class="none">Não consegui verificar (${esc(e.message)}).</div>`;
  } finally {
    $("#diag-run").disabled = false;
  }
}
$("#diag-run").addEventListener("click", runDiagnostics);
$("#update-run").addEventListener("click", async () => {
  $("#update-line").textContent = "Procurando...";
  const d = await checkForUpdates(true);
  $("#update-line").textContent = !d ? "Não consegui falar com o GitHub."
    : d.error ? `Não consegui falar com o GitHub (${d.error}).`
    : d.has_update ? `Versão ${d.latest} disponível.` : `Você está na versão mais nova (${d.current}).`;
});
{
  const prevCapture = tabHooks.capture;
  let diagDone = false;
  tabHooks.capture = async () => { await prevCapture?.(); if (!diagDone) { diagDone = true; runDiagnostics(); } };
}

/* ============================================================
   SEMANAIS DOS ULTRAS (aba Dailies)
   ============================================================ */
$("#daily-ultras").addEventListener("click", async () => {
  try {
    const r = await api("/api/dailies/ultras", { method: "POST" });
    toast("Dailies", r.added.length ? `Adicionadas: ${r.added.join(", ")}` : "Os Ultras semanais já estão na lista.");
    await loadDailies();
  } catch (e) {
    toast("Dailies", `Não consegui adicionar (${e.message}).`);
  }
});

/* ============================================================
   CARD DA BUILD (imagem para compartilhar)
   ============================================================ */
function wrapText(ctx, text, maxW) {
  if (ctx.measureText(text).width <= maxW) return text;
  let t = text;
  while (t.length > 1 && ctx.measureText(`${t}…`).width > maxW) t = t.slice(0, -1);
  return `${t}…`;
}

function drawBuildCard(b) {
  const css = getComputedStyle(document.documentElement);
  const v = (n, d) => css.getPropertyValue(n).trim() || d;
  const W = 900, rows = b.slots.length, H = 190 + rows * 46 + (b.boostTotals.length ? 70 : 0) + 34;
  const cv = document.createElement("canvas");
  cv.width = W * 2; cv.height = H * 2;
  const ctx = cv.getContext("2d");
  ctx.scale(2, 2);
  const g = ctx.createLinearGradient(0, 0, W, H);
  g.addColorStop(0, v("--card-2", "#23121a")); g.addColorStop(1, v("--bg", "#07040a"));
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  ctx.strokeStyle = v("--frame-hi", "#e0bd7a"); ctx.lineWidth = 2; ctx.strokeRect(10, 10, W - 20, H - 20);
  ctx.strokeStyle = v("--frame", "#8a6a3c"); ctx.lineWidth = 1; ctx.strokeRect(16, 16, W - 32, H - 32);

  const text = v("--text", "#f2e8de"), muted = v("--muted", "#ab9290"), heading = v("--heading", "#f6dcc4"), accent = v("--accent-2", "#ff5263");
  ctx.fillStyle = heading; ctx.font = "800 34px Cinzel, Georgia, serif";
  ctx.fillText(wrapText(ctx, b.character || "?", W - 300), 40, 66);
  ctx.fillStyle = muted; ctx.font = "600 16px Inter, Segoe UI, sans-serif";
  ctx.fillText(`Nível ${b.level ?? "?"}${b.class ? ` · ${b.class.name}${b.class.rank ? ` rank ${b.class.rank}` : ""}` : ""}`, 40, 94);
  if (b.dps) {
    ctx.textAlign = "right";
    ctx.fillStyle = heading; ctx.font = "800 30px Cinzel, Georgia, serif";
    ctx.fillText(fmt(b.dps.dps), W - 40, 66);
    ctx.fillStyle = muted; ctx.font = "600 13px Inter, Segoe UI, sans-serif";
    ctx.fillText(`dano por segundo (média de ${fmt(b.dps.fights)} lutas)`, W - 40, 88);
    ctx.textAlign = "left";
  }
  ctx.fillStyle = accent; ctx.fillRect(40, 116, W - 80, 2);

  let y = 150;
  for (const s of b.slots) {
    ctx.fillStyle = muted; ctx.font = "700 12px Inter, Segoe UI, sans-serif";
    ctx.fillText(s.label.toUpperCase(), 40, y);
    ctx.fillStyle = text; ctx.font = "600 18px Inter, Segoe UI, sans-serif";
    ctx.fillText(wrapText(ctx, s.name, 390), 150, y + 1);
    const extra = [s.enh && `${s.enh}${s.special ? " (especial)" : ""}${s.enhLevel ? ` ${s.enhLevel}` : ""}`,
                   ...s.boosts.map((x) => `+${x.pct}% ${x.label}`)].filter(Boolean).join(" · ");
    ctx.fillStyle = muted; ctx.font = "500 13px Inter, Segoe UI, sans-serif";
    ctx.textAlign = "right"; ctx.fillText(wrapText(ctx, extra, 300), W - 40, y); ctx.textAlign = "left";
    ctx.strokeStyle = v("--line", "#3d1a22"); ctx.beginPath(); ctx.moveTo(40, y + 18); ctx.lineTo(W - 40, y + 18); ctx.stroke();
    y += 46;
  }
  if (b.boostTotals.length) {
    ctx.fillStyle = muted; ctx.font = "700 12px Inter, Segoe UI, sans-serif";
    ctx.fillText("BÔNUS SOMADOS", 40, y + 6);
    ctx.fillStyle = text; ctx.font = "600 16px Inter, Segoe UI, sans-serif";
    ctx.fillText(wrapText(ctx, b.boostTotals.map((x) => `+${x.pct}% ${x.label}`).join("   "), W - 80), 40, y + 32);
    y += 70;
  }
  ctx.fillStyle = muted; ctx.font = "500 12px Inter, Segoe UI, sans-serif";
  ctx.fillText(`AQW Infos · ${new Date().toLocaleDateString("pt-BR")}`, 40, H - 30);
  return cv;
}

async function openBuildCard() {
  let b;
  try { b = await api(`/api/build-card${srcParam()}`); } catch (e) { toast("Card da build", `Sem captura para montar o card (${e.message}).`); return; }
  if (!b.slots.length) { toast("Card da build", "Nenhum item equipado nesta captura."); return; }
  const cv = drawBuildCard(b);
  const url = cv.toDataURL("image/png");
  const box = openModal(`
    <div class="build-card-modal">
      <img src="${url}" alt="Card da build de ${esc(b.character)}">
      <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap">
        <a class="btn btn-accent" href="${url}" download="Build-${esc(b.character)}.png">Baixar PNG</a>
        <button class="btn" id="bc-copy">Copiar imagem</button>
        <button class="btn" data-close-modal>Fechar</button>
        <span class="muted small" id="bc-msg"></span>
      </div>
    </div>`);
  box.querySelector("#bc-copy").addEventListener("click", async () => {
    try {
      const blob = await new Promise((r) => cv.toBlob(r, "image/png"));
      await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
      box.querySelector("#bc-msg").textContent = "Copiada. Cole no Discord com Ctrl+V.";
    } catch {
      box.querySelector("#bc-msg").textContent = "Esta janela não deixa copiar imagem: use Baixar PNG.";
    }
  });
}
$("#build-card-btn").addEventListener("click", openBuildCard);

/* Trocar a captura carregada atualiza a Forge; trocar de aba ou rolar esconde a dica dos gráficos. */
document.addEventListener("data-loaded", () => {
  if ($("#tab-forge").classList.contains("active")) loadForge();
});
document.addEventListener("click", (e) => { if (e.target.closest(".nav-item, [data-goto]")) vizTip.hide(); });
window.addEventListener("scroll", () => vizTip.hide(), { passive: true, capture: true });
