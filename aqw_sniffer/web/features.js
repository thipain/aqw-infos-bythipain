// AQW Infos — telas extras (reputação, histórico, farm, planejador, dailies, equipamento, limpeza, sazonais)
// Usa os utilitários de app.js ($, $$, esc, fmt, api, state, showTab, tabHooks, openWikiPage, wiki, translations).

const pct = (a, b) => (b ? Math.min(100, Math.round((a / b) * 100)) : 0);
const bar = (p, full = false) => `<div class="bar ${full ? "full" : ""}"><span style="width:${p}%"></span></div>`;
const stat = (v, l) => `<div class="stat"><div class="v">${v}</div><div class="l">${l}</div></div>`;
const needData = (el, msg = "Carregue uma captura (menu à esquerda) para ver isto.") => {
  if (state.data) return false;
  $(el).innerHTML = `<div class="empty"><p>${msg}</p></div>`;
  return true;
};
const fmtDur = (sec) => {
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  if (h >= 24) return `${Math.floor(h / 24)}d ${h % 24}h`;
  return h ?`${h}h ${String(m).padStart(2, "0")}min` : m ? `${m}min ${String(s).padStart(2, "0")}s` : `${s}s`;
};

// Links da wiki em qualquer tela abrem na página Wiki do app.
function openInWiki(slug, frag = "", quest = null) {
  showTab("wiki");
  wiki.history = [];
  openWikiPage(slug, { frag, quest });
}
document.addEventListener("click", (e) => {
  const a = e.target.closest("a[data-wiki]");
  if (!a || a.closest("#wiki-page")) return;
  e.preventDefault();
  openInWiki(a.dataset.wiki, a.dataset.frag || "", a.dataset.quest != null && a.dataset.quest !== "" ? Number(a.dataset.quest) : null);
});

/* ================= reputação ================= */
const repFilter = { q: "", todo: false };
// Com o farm ao vivo ganhando reputação nesta facção, diz quanto tempo falta nesse ritmo.
function repEta(f) {
  const live = (farmState.last?.progress?.factions || []).find((x) => x.name === f.name);
  if (!live || f.rank >= 10 || !live.perHour) return "";
  return ` · <span class="eta">${fmt(live.perHour)}/h agora: ~${fmtMin(live.nextEtaMin)} para o próximo, ~${fmtMin(live.maxEtaMin)} para o rank 10</span>`;
}
const fmtMin = (m) => (m == null ? "?" : fmtDur(Math.round(m * 60)));

function renderReputation() {
  if (needData("#rep-list")) { $("#rep-stats").innerHTML = ""; return; }
  const list = state.data.factions || [];
  if (!list.length) {
    $("#rep-stats").innerHTML = "";
    $("#rep-list").innerHTML = `<div class="empty"><p>A reputação chega no login. Faça uma captura nova (entre no jogo com a captura ligada) para ver suas facções.</p></div>`;
    return;
  }
  const maxed = list.filter((f) => f.rank >= 10).length;
  const closest = list.filter((f) => f.rank < 10).sort((a, b) => a.next - b.next)[0];
  $("#rep-stats").innerHTML = [
    stat(`${maxed}/${list.length}`, "Facções no rank 10"),
    stat(fmt(list.reduce((s, f) => s + f.rep, 0)), "Reputação total"),
    stat(closest ? esc(closest.name) : "—", closest ? `Mais perto do próximo rank (${fmt(closest.next)})` : "Tudo no máximo"),
  ].join("");
  const q = repFilter.q.toLowerCase();
  const rows = list.filter((f) => (!q || f.name.toLowerCase().includes(q)) && (!repFilter.todo || f.rank < 10));
  $("#rep-list").innerHTML = rows.map((f) => `
    <div class="rep ${f.rank >= 10 ? "max" : ""}">
      <div class="rank">${f.rank}</div>
      <div class="rep-main">
        <div class="rep-name"><b>${esc(f.name)}</b><span class="muted">${fmt(f.rep)} rep</span></div>
        ${bar(f.pct)}
        <div class="sub">${f.rank >= 10 ? "Rank máximo" : `Faltam ${fmt(f.next)} para o rank ${f.rank + 1}`}${repEta(f)}</div>
      </div>
    </div>`).join("") || `<div class="none muted">Nenhuma facção com esse filtro.</div>`;
}
$("#rep-search").addEventListener("input", (e) => { repFilter.q = e.target.value; renderReputation(); });
$("#rep-todo").addEventListener("change", (e) => { repFilter.todo = e.target.checked; renderReputation(); });
tabHooks.reputation = renderReputation;

/* ================= histórico ================= */
async function setupHistory() {
  const list = await api("/api/captures").catch(() => []);
  const opt = (c) => `<option value="${esc(c.path)}">${esc(c.character || "?")} — ${c.capturedAt ? new Date(c.capturedAt).toLocaleString("pt-BR") : ""}</option>`;
  $("#hist-a").innerHTML = list.map(opt).join("");
  $("#hist-b").innerHTML = (state.status?.running ? `<option value="">● Ao vivo</option>` : "") + list.map(opt).join("");
  if (list.length > 1) $("#hist-a").value = list[1].path;
  if (list.length) $("#hist-b").value = state.status?.running ? "" : list[0].path;
  if (!list.length) $("#hist-out").innerHTML = `<div class="empty"><p>Faça pelo menos duas capturas para comparar.</p></div>`;
}

async function runHistory() {
  const a = $("#hist-a").value, b = $("#hist-b").value;
  const out = $("#hist-out");
  if (!a) return;
  out.innerHTML = `<div class="wiki-loading">Comparando...</div>`;
  try {
    const d = await api(`/api/diff?a=${encodeURIComponent(a)}${b ? `&b=${encodeURIComponent(b)}` : ""}`);
    const sign = (n) => (n > 0 ? `+${fmt(n)}` : fmt(n));
    const itemRow = (i, right) => `<div class="row" data-id="${esc(i.id)}"><div style="min-width:0"><div class="name">${esc(i.name)}</div>
      <div class="sub">${esc(i.type)}${i.isRare ? ` · <span class="tag rare">${esc(i.rarityName)}</span>` : ""}</div></div><div class="right">${right}</div></div>`;
    const card = (title, hint, body, wide = false) => `<article class="card ${wide ? "wide" : ""}"><header><h3>${title}</h3><span class="hint">${hint}</span></header><div class="list">${body}</div></article>`;
    const none = (t) => `<div class="none">${t}</div>`;
    out.innerHTML = `
      <div class="stats">
        ${stat(d.gold == null ? "—" : sign(d.gold), "Gold")}
        ${stat(fmt(d.added.length), "Itens novos")}
        ${stat(fmt(d.removed.length), "Itens que saíram")}
        ${stat(fmt(d.classes.length), "Classes que evoluíram")}
        ${stat(fmt(d.factions.length), "Facções que subiram")}
      </div>
      <div class="grid">
        ${card("Itens novos", `${d.added.length} itens`, d.added.map((i) => itemRow(i, `<span class="tag">${i.qty > 1 ? `x${fmt(i.qty)}` : esc(i.section)}</span>`)).join("") || none("Nada novo."))}
        ${card("Itens que saíram", `${d.removed.length} itens`, d.removed.map((i) => itemRow(i, `<span class="tag">${esc(i.section)}</span>`)).join("") || none("Nada saiu."))}
        ${card("Quantidades", "Recursos que mudaram", d.changed.map((i) => itemRow(i, `<div class="${i.delta > 0 ? "up" : "down"}">${sign(i.delta)}</div><div class="sub">${fmt(i.from)} → ${fmt(i.to)}</div>`)).join("") || none("Sem mudanças."))}
        ${card("Classes", "Pontos de classe ganhos", d.classes.map((c) => `<div class="row"><div><div class="name">${esc(c.name)}</div><div class="sub">+${fmt(c.cp)} CP</div></div><div class="right"><span class="tag">Rank ${c.from} → ${c.to}</span></div></div>`).join("") || none("Nenhuma classe evoluiu."))}
        ${card("Reputação", "Facções que subiram", d.factions.map((f) => `<div class="row"><div><div class="name">${esc(f.name)}</div><div class="sub">+${fmt(f.rep)} rep</div></div><div class="right"><span class="tag">Rank ${f.from} → ${f.to}</span></div></div>`).join("") || none("Sem dados de reputação nas duas capturas."))}
      </div>`;
  } catch (e) {
    out.innerHTML = `<p class="wiki-error">Não consegui comparar (${esc(e.message)}).</p>`;
  }
}
$("#hist-go").addEventListener("click", runHistory);
tabHooks.history = async () => { await setupHistory(); if ($("#hist-a").value) runHistory(); };

/* ================= farm ao vivo ================= */
let farmTimer = null;
const farmState = { last: null };
async function pollFarm() {
  clearTimeout(farmTimer);
  let f;
  try { f = await api("/api/farm"); } catch { f = null; }
  $("#farm-dot").classList.toggle("on", !!f?.running && !!f?.active);
  farmState.last = f;
  try { window.farmAlerts?.(f); } catch { /* aviso nunca quebra o painel */ }
  if ($("#tab-farm").classList.contains("active")) renderFarm(f);
  farmTimer = setTimeout(pollFarm, $("#tab-farm").classList.contains("active") ? 2000 : 6000);
}

function renderFarm(f) {
  if (!f || !f.running) {
    $("#farm-line").innerHTML = f?.active
      ? "Captura parada. Mostrando a última sessão."
      : `Ligue a captura (botão <b>Iniciar captura</b>) e jogue: os números aparecem sozinhos.`;
  } else {
    $("#farm-line").textContent = (f.active ? `Sessão de farm: ${fmtDur(f.elapsedSec)}` : "Captura ligada. Esperando o primeiro kill, drop ou quest...")
      + (f.map ? ` · mapa ${f.map}` : "");
  }
  try { window.renderFarmExtras?.(f); } catch { /* idem */ }
  if (!f || !f.active) {
    $("#farm-stats").innerHTML = "";
    ["#farm-quests", "#farm-items", "#farm-done"].forEach((s) => ($(s).innerHTML = `<div class="none">Nada ainda.</div>`));
    $("#farm-feed").innerHTML = "";
    $("#farm-cap").hidden = true;
    return;
  }
  $("#farm-stats").innerHTML = [
    stat(fmtDur(f.elapsedSec), "Tempo"),
    stat(fmt(f.kills), `Kills · ${fmt(f.killsPerHour)}/h`),
    stat(fmt(f.gold), `Gold · ${fmt(f.goldPerHour)}/h`),
    stat(fmt(f.exp), `XP · ${fmt(f.expPerHour)}/h`),
    stat(fmt(f.cp), `Class Points · ${fmt(f.cpPerHour)}/h`),
    stat(fmt(f.questsDone), `Quests · ${fmt(f.questsPerHour)}/h`),
  ].join("");
  $("#farm-cap").hidden = !f.capped.length;
  $("#farm-cap").innerHTML = f.capped.length
    ? `<b>No limite:</b> ${f.capped.map((i) => `${esc(i.name)} (${fmt(i.now)}/${fmt(i.stack)})`).join(", ")}. O que dropar disso agora se perde.`
    : "";
  $("#farm-quests").innerHTML = f.quests.map((q) => `
    <div class="fq ${q.ready ? "ready" : ""}">
      <div class="name">${esc(q.name)} ${q.ready ? '<span class="tag equip">Pronta para entregar</span>' : ""}</div>
      ${q.reqs.map((r) => `
        <div class="fq-req"><span>${esc(r.name)}</span><span class="muted">${fmt(Math.min(r.have, r.need))}/${fmt(r.need)}${r.etaMin ? ` · ~${r.etaMin} min` : ""}</span></div>
        ${bar(pct(r.have, r.need))}`).join("")}
    </div>`).join("") || `<div class="none">Aceite uma quest no jogo: ela aparece aqui quando o jogo mandar os detalhes dela.</div>`;
  $("#farm-items").innerHTML = f.items.map((i) => `
    <div class="row"><div style="min-width:0"><div class="name">${esc(i.name)}</div>
      <div class="sub">+${fmt(i.gained)} · ${fmt(i.perHour)}/h${i.used ? ` · entregou ${fmt(i.used)}` : ""}${i.killsPer && f.kills >= 10 ? ` · ~1 a cada ${fmt(Math.round(i.killsPer))} kills` : ""}</div></div>
      <div class="right">${i.now != null ? `${fmt(i.now)}${i.stack ? ` / ${fmt(i.stack)}` : ""}` : ""}
      ${i.stack && i.now != null ? bar(pct(i.now, i.stack), i.atCap) : ""}</div></div>`).join("") || `<div class="none">Nenhum item ganho ainda.</div>`;
  $("#farm-qph").textContent = `${fmt(f.questsPerHour)} por hora`;
  $("#farm-done").innerHTML = f.recentQuests.map((q) => `
    <div class="row"><div><div class="name">${esc(q.name)}</div><div class="sub">${q.t}</div></div>
      <div class="right sub">${q.gold ? `${fmt(q.gold)} gold` : ""}${q.exp ? ` · ${fmt(q.exp)} XP` : ""}</div></div>`).join("") || `<div class="none">Nenhuma quest entregue ainda.</div>`;
  $("#farm-feed").innerHTML = f.feed.map((e) => `<li><span class="t">${e.t}</span>${esc(e.text)}</li>`).join("");
}
$("#farm-reset").addEventListener("click", async () => {
  renderFarm(await api("/api/farm/reset", { method: "POST" }));
  window.loadFarmMaps?.(true);
});
tabHooks.farm = pollFarm;
pollFarm();

/* ================= planejador ================= */
// Quests que você marcou como feitas (por personagem), para o plano esconder o que já passou.
const planState = { r: null, seq: 0 };
const planDoneKey = () => `planDone:${state.data?.character || "-"}`;
function planDoneSet() {
  try { return new Set(JSON.parse(localStorage.getItem(planDoneKey()) || "[]")); } catch { return new Set(); }
}
function savePlanDone(set) {
  try { localStorage.setItem(planDoneKey(), JSON.stringify([...set])); } catch { /* sem storage */ }
}
const questKey = (q) => `${q.slug}|${q.name}`.toLowerCase();

async function runPlan(q, slug = null) {
  q = q.trim();
  if (!q && !slug) return;
  const seq = ++planState.seq;
  const out = $("#plan-out");
  const params = new URLSearchParams({ q });
  if (slug) params.set("slug", slug);
  if (state.source) params.set("path", state.source);
  out.innerHTML = `<div class="wiki-loading" id="plan-loading">Lendo a wiki e comparando com o seu personagem...</div>`;
  try {
    let r;
    for (;;) {
      r = await api(`/api/plan?${params}`);
      if (seq !== planState.seq) return;  // outra busca começou
      if (!r.running) break;
      $("#plan-loading").textContent = `Montando a árvore completa: ${r.pages} páginas da wiki lidas... `
        + "(a primeira vez de cada item demora; depois fica salvo)";
      await new Promise((ok) => setTimeout(ok, 700));
    }
    if (r.error === "notfound") {
      out.innerHTML = `<div class="wiki-tip"><b>Não achei “${esc(q)}” na wiki.</b> Confira o nome exato (como aparece no jogo) ou busque na página Wiki.</div>`;
      return;
    }
    if (r.error === "ambiguous") {
      out.innerHTML = `<div class="card"><h3 class="plan-q">Qual deles?</h3><p class="muted">“${esc(r.title)}” pode ser:</p>
        <div class="qchips">${r.options.map((o) => `<button data-slug="${esc(o.slug)}">${esc(o.title)}</button>`).join("")}</div></div>`;
      $$("#plan-out .qchips button").forEach((b) => b.addEventListener("click", () => runPlan(b.textContent, b.dataset.slug)));
      return;
    }
    planState.r = r;
    renderPlan();
  } catch (e) {
    if (seq === planState.seq) out.innerHTML = `<p class="wiki-error">Não consegui montar o plano (${esc(e.message)}).</p>`;
  }
}

/* ---- contas: o que falta juntar, somando a árvore inteira ---- */
const goldOf = (n) => {
  const m = (n.price || []).map((p) => p.text.match(/([\d][\d,.]*)\s*gold\b/i)).find(Boolean);
  return m ? Number(m[1].replace(/[,.]/g, "")) : 0;
};

function howText(n) {
  if (n.hints?.length) return n.hints.map((h) => h.html || esc(h.text)).join(" · ");
  if (n.drops?.length) {
    const kind = n.drops[0].kind === "Monstros dos mapas" ? "Drop de todos os monstros em" : "Drop de";
    const list = n.drops.slice(0, 6).map((d) => d.html || esc(d.text)).join(", ");
    const said = n.drops.some((d) => /^\s*dropped by/i.test(d.text));  // a wiki já escreveu "Dropped by ..."
    return `${said ? "" : `${kind} `}${list}${n.drops.length > 6 ? ` e mais ${n.drops.length - 6}` : ""}`;
  }
  if (n.via === "shop") {
    if (goldOf(n) === 0 && (n.price || []).some((x) => /\b0\s*gold\b/i.test(x.text))) {
      return `Grátis na loja ${(n.sources || []).slice(0, 2).map((s) => s.html || esc(s.text)).join(", ")}`;
    }
    const p = (n.price || []).find((x) => /\d/.test(x.text));
    const where = (n.sources || []).length > 3 ? `em várias lojas (ex.: ${n.sources[0].html || esc(n.sources[0].text)})`
      : (n.sources || []).map((s) => s.html || esc(s.text)).join(", ");
    return `Compra${p ? ` por ${p.html || esc(p.text)}` : ""}${where ? ` ${where.startsWith("em") ? "" : "em "}${where}` : ""}`;
  }
  if (n.sources?.length) return n.sources.slice(0, 4).map((s) => s.html || esc(s.text)).join(" · ");
  if (n.price?.length) return n.price.map((p) => p.html || esc(p.text)).join(" · ");
  return `<span class="muted">A wiki não diz de onde vem.</span>`;
}

// Percorre a árvore como você vai jogar: quests marcadas como feitas e itens que você já tem
// não entram; numa escolha ("uma destas quests") conta a que você marcou, senão a primeira.
function planTotals(root) {
  const done = planDoneSet();
  const leaves = new Map(), crafted = new Map(), quests = [], questSeen = new Map();
  let gold = 0;

  const add = (map, n, k, rep) => {
    const key = n.name.toLowerCase();
    const cur = map.get(key) || { n, need: 0, perRun: false };
    cur.need += k;
    cur.perRun = cur.perRun || rep;
    map.set(key, cur);
  };
  // rep = está dentro de uma quest que precisa ser repetida (a quantidade é por entrega).
  function item(n, mult, rep) {
    const k = n.need * mult;
    if (n.ok && n.have >= k) return;
    if (n.children.length) {
      add(crafted, n, k, rep);
      n.children.forEach((c) => item(c, k, rep));
    } else if (n.quest) {
      add(crafted, n, k, rep);
      quest(n.quest, rep || k - n.have > 1 ? { name: n.name, need: k, have: n.have } : null, rep);
    } else {
      add(leaves, n, k, rep);
    }
  }
  function quest(q, reward, rep) {
    const key = questKey(q);
    if (done.has(key)) return;
    const seen = questSeen.get(key);
    if (seen) { if (reward) seen.rewards.push(reward); return; }
    const entry = { q, rewards: reward ? [reward] : [] };
    questSeen.set(key, entry);
    const repeat = rep || !!reward;
    q.children.forEach((c) => node(c, repeat));
    quests.push(entry);  // depois das anteriores: fica na ordem em que dá para fazer
  }
  function node(c, rep) {
    if (c.kind === "item") item(c, 1, c.role === "inventory" ? false : rep);
    else if (c.kind === "quest") quest(c, null, false);
    else if (c.kind === "choice") {
      if (c.children.some((q) => done.has(questKey(q)))) return;
      if (c.children[0]) quest(c.children[0], null, false);
    }
  }
  if (!root.ok) {
    root.children.forEach((c) => item(c, 1, false));
    if (root.quest) quest(root.quest, null, false);
  }
  const list = [...leaves.values()].map((x) => ({ ...x, missing: Math.max(0, x.need - x.n.have) }));
  list.forEach((x) => { gold += goldOf(x.n) * x.missing; });
  list.sort((a, b) => (a.missing === 0) - (b.missing === 0) || a.n.name.localeCompare(b.n.name));
  return { leaves: list, crafted: [...crafted.values()], quests, gold };
}

/* ---- árvore ---- */
function planItem(n, depth, top = false) {
  const have = n.need === 1 ? (n.ok ? "tem" : "não tem") : `${fmt(Math.min(n.have, n.need))}/${fmt(n.need)}`;
  const role = { inventory: "No inventário", turnin: "Entregar", material: n.via ? "" : "" }[n.role] || "";
  const viaLbl = { merge: "Merge", quest: "Quest", drop: "Drop", shop: "Loja" }[n.via] || "";
  const kids = [...(n.quest ? [n.quest] : []), ...n.children];
  const body = (!n.ok || top) ? `
      ${n.via === "merge" ? `<div class="pn-line"><span class="lbl">Merge</span> ${(n.sources || []).slice(0, 2).map((s) => s.html || esc(s.text)).join(" · ")}</div>` : ""}
      ${!n.children.length && !n.quest ? `<div class="pn-line"><span class="lbl">Como</span> ${howText(n)}</div>` : ""}
      ${(n.altQuests || []).length ? `<div class="pn-line"><span class="lbl">Ou</span> recompensa de ${n.altQuests.map((q) => `<a href="#" data-wiki="${esc(q.slug)}">${esc(q.name)}</a>`).join(", ")}</div>` : ""}
      ${n.ranks.map((r) => `<div class="pn-line ${r.have != null && r.have >= r.rank ? "good" : "bad"}"><span class="lbl">Rank</span> ${r.rank} ${esc(r.faction)} — você tem ${r.have ?? "?"}</div>`).join("")}
      ${n.cycle ? `<div class="pn-line muted">(já aparece mais acima)</div>` : ""}` : "";
  const head = `
      <span class="pn-check">${n.ok ? "✓" : ""}</span>
      ${n.slug ? `<a href="#" data-wiki="${esc(n.slug)}" class="pn-name">${esc(n.name)}</a>` : `<b class="pn-name">${esc(n.name)}</b>`}
      ${role ? `<span class="pn-tag">${role}</span>` : ""}${viaLbl && !n.ok ? `<span class="pn-tag via">${viaLbl}</span>` : ""}
      <span class="pn-qty">${have}</span>
      ${n.need > 1 && !n.ok ? bar(pct(n.have, n.need)) : ""}`;
  if (!kids.length || n.ok) return `<li class="pn ${n.ok ? "ok" : ""} ${top ? "top" : ""}"><div class="pn-head">${head}</div>${body}</li>`;
  return `<li class="pn ${top ? "top" : ""}"><details ${depth < 3 ? "open" : ""}>
      <summary class="pn-head">${head}</summary>${body}
      <ul class="pn-kids">${kids.map((c) => planAny(c, depth + 1)).join("")}</ul></details></li>`;
}

function planQuest(q, depth) {
  const done = planDoneSet().has(questKey(q));
  const reqs = `
      ${q.level ? `<div class="pn-line ${q.levelOk === false ? "bad" : q.levelOk ? "good" : ""}"><span class="lbl">Nível</span> ${q.level}${q.levelOk === false ? " — você ainda não tem" : ""}</div>` : ""}
      ${q.ranks.map((r) => `<div class="pn-line ${r.have != null && r.have >= r.rank ? "good" : "bad"}"><span class="lbl">Rank</span> ${r.rank} ${esc(r.faction)} — você tem ${r.have ?? "?"}</div>`).join("")}
      ${q.requirements.map((r) => `<div class="pn-line"><span class="lbl">Requisito</span> ${r.html || esc(r.text)}</div>`).join("")}
      ${q.missing ? `<div class="pn-line muted">A wiki não detalha esta quest; abra a página para ver.</div>` : ""}
      ${q.cycle ? `<div class="pn-line muted">(já aparece mais acima)</div>` : ""}`;
  const head = `
      <button class="pn-done" data-quest="${esc(questKey(q))}" title="Marcar quest como feita">${done ? "✓" : ""}</button>
      <span class="pn-tag quest">Quest</span>
      <a href="#" data-wiki="${esc(q.slug)}" class="pn-name">${esc(q.name)}</a>`;
  if (!q.children.length || done) {
    return `<li class="pn quest ${done ? "ok" : ""}"><div class="pn-head">${head}</div>${done ? "" : reqs}</li>`;
  }
  return `<li class="pn quest"><details ${depth < 3 ? "open" : ""}><summary class="pn-head">${head}</summary>${reqs}
      <ul class="pn-kids">${q.children.map((c) => planAny(c, depth + 1)).join("")}</ul></details></li>`;
}

function planChoice(c, depth) {
  const done = planDoneSet();
  const picked = c.children.find((q) => done.has(questKey(q)));
  return `<li class="pn choice"><div class="pn-choice">${picked ? `✓ Feita: ${esc(picked.name)}` : "Complete <b>uma</b> destas quests (a lista de itens considera a primeira):"}</div>
      ${picked ? "" : `<ul class="pn-kids">${c.children.map((q) => planQuest(q, depth + 1)).join("")}</ul>`}</li>`;
}

const planAny = (n, depth) => (n.kind === "quest" ? planQuest(n, depth) : n.kind === "choice" ? planChoice(n, depth) : planItem(n, depth));

function renderPlan() {
  const r = planState.r;
  if (!r) return;
  const t = planTotals(r.root);
  const total = t.leaves.length, ready = t.leaves.filter((x) => x.missing === 0).length;
  const root = r.root;
  $("#plan-out").innerHTML = `
    <div class="card plan-card">
      <div class="plan-sum">
        <div><h3 class="plan-q">${esc(root.name)}</h3>
          <p class="muted">${root.ok ? "Você já tem este item."
            : total ? `${ready} de ${total} materiais básicos completos · ${t.quests.length} quests no caminho${t.gold ? ` · ${fmt(t.gold)} gold em compras` : ""}`
            : "A wiki não lista materiais para este item: veja onde conseguir abaixo."}
          ${state.data ? "" : " · Sem captura carregada: nada foi marcado como seu."}</p></div>
        <div class="plan-side">
          ${total && !root.ok ? `<div class="plan-meter">${bar(pct(ready, total))}<span>${pct(ready, total)}%</span></div>` : ""}
          ${total && !root.ok ? `<button class="btn btn-sm ${window.isGoal?.(root.name) ? "" : "btn-accent"}" id="plan-pin">${window.isGoal?.(root.name) ? "✓ Objetivo do farm" : "Fixar como objetivo do farm"}</button>` : ""}
        </div>
      </div>
      ${r.truncated ? `<p class="wiki-error small">A árvore é grande demais e foi cortada em algum ponto; abra os itens na wiki para ver o resto.</p>` : ""}
      ${r.options?.length ? `<p class="muted small">Também existe: ${r.options.map((o) => `<a href="#" data-wiki="${esc(o.slug)}">${esc(o.title)}</a>`).join(", ")}</p>` : ""}
      <div class="plan-tabs" role="tablist">
        <button class="chip active" data-pt="list">O que juntar (${total})</button>
        <button class="chip" data-pt="quests">Ordem das quests (${t.quests.length})</button>
        <button class="chip" data-pt="tree">Árvore completa</button>
      </div>
      <div class="plan-pane" data-pane="list">${planList(t)}</div>
      <div class="plan-pane" data-pane="quests" hidden>${planQuestOrder(t)}</div>
      <div class="plan-pane" data-pane="tree" hidden><ul class="plan-tree">${planItem(root, 0, true)}</ul></div>
    </div>`;
  window.savePlanSummary?.(r, t, ready, total);
  $("#plan-pin")?.addEventListener("click", () => { window.pinGoal?.(r, t); renderPlan(); });
  const active = planState.tab || "list";
  $$("#plan-out [data-pt]").forEach((b) => {
    b.classList.toggle("active", b.dataset.pt === active);
    b.addEventListener("click", () => { planState.tab = b.dataset.pt; showPlanTab(); });
  });
  showPlanTab();
}
function showPlanTab() {
  const active = planState.tab || "list";
  $$("#plan-out [data-pt]").forEach((b) => b.classList.toggle("active", b.dataset.pt === active));
  $$("#plan-out [data-pane]").forEach((p) => { p.hidden = p.dataset.pane !== active; });
}

function planList(t) {
  if (!t.leaves.length) return `<div class="none">Nada para juntar.</div>`;
  return `<table class="plan-list"><thead><tr><th>Item</th><th class="num">Tem</th><th class="num">Precisa</th><th>Como conseguir</th></tr></thead><tbody>
    ${t.leaves.map((x) => `<tr class="${x.missing === 0 ? "ok" : ""}">
      <td>${x.n.slug ? `<a href="#" data-wiki="${esc(x.n.slug)}">${esc(x.n.name)}</a>` : esc(x.n.name)}
        ${x.n.role === "inventory" ? `<span class="pn-tag">fica no inventário</span>` : ""}${window.bankNote?.(x) || ""}</td>
      <td class="num">${fmt(Math.min(x.n.have, x.need))}</td>
      <td class="num">${fmt(x.need)}${x.perRun ? `<div class="muted small">por entrega</div>` : x.missing && x.need > 1 ? `<div class="muted small">faltam ${fmt(x.missing)}</div>` : ""}</td>
      <td class="how">${howText(x.n)}${(x.n.altQuests || []).length ? `<div class="muted small">ou recompensa de ${x.n.altQuests.map((q) => `<a href="#" data-wiki="${esc(q.slug)}">${esc(q.name)}</a>`).join(", ")}</div>` : ""}</td>
    </tr>`).join("")}</tbody></table>
    ${t.crafted.length ? `<p class="muted small plan-crafted"><b>Itens intermediários</b> (merge ou recompensa de quest): ${t.crafted.map((x) => `${esc(x.n.name)}${x.need > 1 ? ` x${fmt(x.need)}` : ""}`).join(" · ")}</p>` : ""}`;
}

function planQuestOrder(t) {
  if (!t.quests.length) return `<div class="none">Nenhuma quest no caminho.</div>`;
  return `<ol class="plan-steps">${t.quests.map(({ q, rewards }) => `
    <li><button class="pn-done" data-quest="${esc(questKey(q))}" title="Marcar como feita"></button>
      <div><a href="#" data-wiki="${esc(q.slug)}" class="pn-name">${esc(q.name)}</a>
      <div class="muted small">${[q.level && `nível ${q.level}`, ...q.ranks.map((r) => `rank ${r.rank} ${esc(r.faction)}`),
        q.children.filter((c) => c.kind === "item").map((c) => `${esc(c.name)}${c.need > 1 ? ` x${fmt(c.need)}` : ""}`).join(", ")]
        .filter(Boolean).join(" · ")}</div>
      ${rewards.length ? `<div class="repeat">Repita até ter ${sumRewards(rewards).map((w) => `${fmt(w.need)} ${esc(w.name)}${w.have ? ` (tem ${fmt(w.have)})` : ""}`).join(" e ")}</div>` : ""}</div></li>`).join("")}</ol>`;
}

// O mesmo item pedido em vários merges vira um total só (200 + 200 = 400 Water Elf Antler).
function sumRewards(rewards) {
  const by = new Map();
  rewards.forEach((w) => {
    const cur = by.get(w.name) || { name: w.name, need: 0, have: w.have };
    cur.need += w.need;
    by.set(w.name, cur);
  });
  return [...by.values()];
}

$("#plan-out").addEventListener("click", (e) => {
  const b = e.target.closest("[data-quest]");
  if (!b) return;
  e.preventDefault();
  const set = planDoneSet();
  set.has(b.dataset.quest) ? set.delete(b.dataset.quest) : set.add(b.dataset.quest);
  savePlanDone(set);
  renderPlan();
});
$("#plan-form").addEventListener("submit", (e) => { e.preventDefault(); runPlan($("#plan-q").value); });
tabHooks.planner = () => {
  if (!planState.r) window.renderSavedPlans?.();
  setTimeout(() => $("#plan-q").focus(), 0);
};

/* ================= dailies ================= */
const dailies = { doc: { items: [], weeklyDay: 1 }, timer: null };

function nyOffsetMs(at = new Date()) {
  // Diferença entre o relógio de Nova York e UTC naquele instante (cuida do horário de verão).
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  }).formatToParts(at).map((x) => [x.type, x.value]));
  return Date.UTC(+p.year, p.month - 1, +p.day, +p.hour, +p.minute, +p.second) - at.getTime();
}
function nyMidnight(y, m, d) {
  const guess = Date.UTC(y, m, d);
  return guess - nyOffsetMs(new Date(guess));
}
function resets(now = new Date()) {
  const ny = new Date(now.getTime() + nyOffsetMs(now)); // campos UTC = relógio de NY
  const y = ny.getUTCFullYear(), m = ny.getUTCMonth(), d = ny.getUTCDate(), wd = ny.getUTCDay();
  const dayStart = nyMidnight(y, m, d);
  const back = (wd - dailies.doc.weeklyDay + 7) % 7;
  const weekStart = nyMidnight(y, m, d - back);
  const monthStart = nyMidnight(y, m, 1);
  return {
    daily: { last: dayStart, next: nyMidnight(y, m, d + 1) },
    weekly: { last: weekStart, next: nyMidnight(y, m, d - back + 7) },
    monthly: { last: monthStart, next: nyMidnight(y, m + 1, 1) },
  };
}
const isDone = (it, r) => it.doneAt && it.doneAt >= r[it.freq].last;
const FREQ = { daily: "Diárias", weekly: "Semanais", monthly: "Mensais" };

async function loadDailies() {
  dailies.doc = await api("/api/dailies").catch(() => dailies.doc);
  $("#weekly-day").value = String(dailies.doc.weeklyDay ?? 1);
  renderDailies();
}
const saveDailies = () => api("/api/dailies", {
  method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(dailies.doc),
}).catch(() => {});

window.addDaily = async ({ name, slug = null, quest = null, note = "", freq = "daily" }) => {
  if (!dailies.loaded) { dailies.doc = await api("/api/dailies").catch(() => dailies.doc); dailies.loaded = true; }
  dailies.doc.items.push({ id: Date.now().toString(36), name, slug, quest, note, freq, doneAt: null });
  await saveDailies();
  renderDailies();
};

function renderDailies() {
  const r = resets();
  const left = (t) => fmtDur(Math.max(0, Math.round((t - Date.now()) / 1000)));
  const items = dailies.doc.items;
  $("#reset-stats").innerHTML = Object.entries(FREQ).map(([k, label]) => {
    const list = items.filter((i) => i.freq === k);
    const done = list.filter((i) => isDone(i, r)).length;
    return stat(left(r[k].next), `${label}: reset em · ${done}/${list.length} feitas`);
  }).join("");
  $("#daily-list").innerHTML = Object.entries(FREQ).map(([k, label]) => {
    const list = items.filter((i) => i.freq === k);
    if (!list.length) return "";
    return `<article class="card"><header><h3>${label}</h3><span class="hint">${list.filter((i) => isDone(i, r)).length}/${list.length}</span></header>
      ${list.map((i) => `
        <div class="daily ${isDone(i, r) ? "done" : ""}" data-daily="${esc(i.id)}">
          <button class="dcheck" aria-label="Marcar">${isDone(i, r) ? "✓" : ""}</button>
          <div class="dmain"><div class="name">${i.slug ? `<a href="#" data-wiki="${esc(i.slug)}" data-quest="${i.quest ?? ""}">${esc(i.name)}</a>` : esc(i.name)}</div>
            ${i.note ? `<div class="sub">${esc(i.note)}</div>` : ""}</div>
          <button class="ddel" aria-label="Remover">×</button>
        </div>`).join("")}</article>`;
  }).join("") || `<div class="empty"><p>Nenhuma daily ainda. Adicione acima ou pela Wiki.</p></div>`;
}
$("#daily-list").addEventListener("click", async (e) => {
  const row = e.target.closest("[data-daily]");
  if (!row) return;
  const it = dailies.doc.items.find((i) => i.id === row.dataset.daily);
  if (e.target.closest(".dcheck")) {
    it.doneAt = isDone(it, resets()) ? null : Date.now();
  } else if (e.target.closest(".ddel")) {
    dailies.doc.items = dailies.doc.items.filter((i) => i !== it);
  } else return;
  renderDailies();
  saveDailies();
});
$("#daily-form").addEventListener("submit", (e) => {
  e.preventDefault();
  window.addDaily({ name: $("#daily-name").value.trim(), freq: $("#daily-freq").value, note: $("#daily-note").value.trim() });
  $("#daily-name").value = ""; $("#daily-note").value = "";
});
$("#weekly-day").addEventListener("change", (e) => { dailies.doc.weeklyDay = +e.target.value; saveDailies(); renderDailies(); });
tabHooks.dailies = async () => {
  await loadDailies();
  dailies.loaded = true;
  clearInterval(dailies.timer);
  dailies.timer = setInterval(() => $("#tab-dailies").classList.contains("active") ? renderDailies() : clearInterval(dailies.timer), 1000);
};

/* ================= equipamento ================= */
function renderGear() {
  if (needData("#gear")) return;
  const g = state.data.gear || [];
  $("#gear").innerHTML = g.map((b) => `
    <article class="card">
      <header><h3>${esc(b.label)}</h3><span class="hint">até +${b.total}% somando os espaços</span></header>
      <div class="list">${b.picks.map((p) => `
        <div class="row" data-id="${esc(p.item.id)}"><div style="min-width:0"><div class="name">${esc(p.item.name)}</div>
          <div class="sub">${esc(p.slotLabel)} · ${SECTION_LABELS[p.item.section] || esc(p.item.section)}${p.item.equipped ? " · equipado" : ""}</div></div>
          <div class="right"><span class="boost ${esc(b.key)}">+${p.pct}%</span></div></div>`).join("")}
      </div>
    </article>`).join("") || `<div class="empty"><p>Nenhum item com bônus nesta captura.</p></div>`;
}
tabHooks.gear = renderGear;

/* ================= limpeza ================= */
function renderCleanup() {
  if (needData("#dc-out")) return;
  const c = state.data.cleanup;
  $("#slots").innerHTML = c.slots.map((s) => `
    <div class="stat"><div class="v">${fmt(s.used)}${s.max ? `<span class="muted small"> / ${fmt(s.max)}</span>` : ""}</div>
      <div class="l">${s.label}${s.max ? "" : " (limite chega no login)"}${s.total != null ? ` · fora da conta: ${fmt(s.classes)} classes, ${fmt(s.misc)} Misc (consumíveis, quest, recursos)${s.free ? `, ${fmt(s.free)} AC` : ""}` : s.free ? ` · +${fmt(s.free)} AC (não ocupam espaço)` : ""}</div>${s.max ? bar(pct(s.used, s.max), s.used >= s.max) : ""}</div>`).join("");
  $("#cl-dup").innerHTML = c.duplicates.map((d) => `
    <div class="row" data-id="${esc(d.id)}"><div><div class="name">${esc(d.name)}</div><div class="sub">${esc(d.type)}</div></div>
      <div class="right"><span class="tag">${d.where.map(esc).join(" + ")}</span></div></div>`).join("") || `<div class="none">Nenhum duplicado.</div>`;
  $("#cl-bank").innerHTML = c.bankResources.map((i) => row(i, `${fmt(i.qty)}${i.stack > 1 ? `<span class="muted"> / ${fmt(i.stack)}</span>` : ""}`)).join("") || `<div class="none">Nenhum recurso parado no banco.</div>`;
  if (dcState.data[dcState.where]) drawDiscard(); else checkDiscard();
}
tabHooks.cleanup = renderCleanup;

// O que dá para descartar: cada item conferido na wiki (no servidor, em segundo plano).
const DC_GROUPS = [
  ["safe", "Pode descartar", "A wiki mostra um jeito de pegar de novo que não é raro, sazonal, temporário, AC nem só para membros.", "ok"],
  ["seasonal", "Só volta no evento", "Dá para pegar de novo, mas só quando o evento voltar.", "warn"],
  ["caution", "Pensar duas vezes", "Volta, mas custa AC, precisa ser membro ou vai sair do jogo.", "warn"],
  ["check", "Conferir antes", "Não deu para confirmar na wiki: abra a página e veja você mesmo.", "muted"],
  ["keep", "Não descarte", "Rare: não dá mais para conseguir.", "bad"],
];
// where: "discard" = inventário, "bank" = banco (só o que ocupa espaço lá: item AC não ocupa).
const dcState = { seq: 0, where: "discard", data: {}, open: { safe: true, keep: true }, mats: true };

// Pergunta ao servidor até a checagem na wiki terminar (scope: "discard" = inventário, "all" = conta toda).
let checkCache = {};
async function wikiCheck(scope, refresh, onProgress) {
  const key = `${scope}:${state.source || "live"}`;
  if (!refresh && checkCache[key]) return checkCache[key];
  const params = new URLSearchParams({ scope });
  if (state.source) params.set("path", state.source);
  if (refresh) params.set("refresh", "1");
  for (;;) {
    const r = await api(`/api/cleanup/check?${params}`);
    params.delete("refresh");
    if (!r.running) return (checkCache[key] = r);
    onProgress?.(r);
    await new Promise((ok) => setTimeout(ok, 700));
  }
}
const checkMsg = (r) => `Conferindo seus itens na wiki: ${r.n} de ${r.total || "?"}... (a primeira vez baixa as páginas que faltam; depois fica salvo)`;

async function checkDiscard(refresh = false) {
  const out = $("#dc-out");
  const seq = ++dcState.seq;
  const where = dcState.where;
  out.innerHTML = dcSwitch() + `<div class="wiki-loading" id="dc-loading">Conferindo seus itens na wiki...</div>`;
  bindSwitch();
  try {
    const r = await wikiCheck(where, refresh, (pr) => { if (seq === dcState.seq) $("#dc-loading").textContent = checkMsg(pr); });
    if (seq !== dcState.seq) return;
    dcState.data[where] = r;
    drawDiscard();
  } catch {
    if (seq === dcState.seq) out.innerHTML = `<div class="none">Não consegui conferir agora (sem captura do inventário ou sem acesso à wiki).</div>`;
  }
}

// Materiais e itens intermediários dos seus planos (Planejador) e do objetivo fixado.
function planNeeds() {
  const map = new Map();
  const add = (name, plan) => { const k = normName(name); if (!map.has(k)) map.set(k, plan); };
  (store.get(`plans:${charKey()}`, []) || []).forEach((pl) => (pl.mats || []).forEach((m) => add(m, pl.name)));
  const goal = store.get(`farmGoal:${charKey()}`, null);
  if (goal) goal.mats.forEach((m) => add(m.name, goal.name));
  return map;
}

// Escolhe o que limpar: inventário ou banco.
function dcSwitch() {
  const slots = state.data?.cleanup?.slots || [];
  const lbl = (name) => { const s = slots.find((x) => x.label === name); return s?.max ? ` <span class="muted">${fmt(s.used)}/${fmt(s.max)}</span>` : ""; };
  return `<div class="dc-switch">
    <button class="btn btn-sm ${dcState.where === "discard" ? "on" : ""}" data-where="discard">Inventário${lbl("Inventário")}</button>
    <button class="btn btn-sm ${dcState.where === "bank" ? "on" : ""}" data-where="bank">Banco${lbl("Banco")}</button></div>`;
}
function bindSwitch() {
  $$("#dc-out [data-where]").forEach((b) => b.addEventListener("click", () => {
    if (dcState.where === b.dataset.where) return;
    dcState.where = b.dataset.where;
    if (dcState.data[dcState.where]) drawDiscard(); else checkDiscard();
  }));
}

function drawDiscard() {
  const inBank = dcState.where === "bank";
  const r = dcState.data[dcState.where];
  // Itens que um plano seu usa saem de "Pode descartar" (a wiki não sabe o que você está farmando).
  const needs = planNeeds();
  const g = Object.fromEntries(Object.entries(r.groups).map(([k, v]) => [k, v.map((i) => ({ ...i }))]));
  g.safe = g.safe.filter((i) => {
    const plan = needs.get(normName(i.name));
    if (!plan) return true;
    g.caution.unshift({ ...i, status: "caution", plan, reason: `Você precisa dele para o plano “${plan}”` });
    return false;
  });
  const n = (k) => g[k].length;
  const sl = r.slots;
  const bank = (state.data?.cleanup?.slots || []).find((x) => x.label === "Banco");
  const toBank = n("seasonal") + n("caution") + n("keep");
  const acTo = state.data?.cleanup?.acToBank;
  const bankFull = bank?.max && bank.used >= bank.max;
  const hasBank = bank && (bank.used || bank.free);
  const acHint = acTo?.count ? ` Item AC não ocupa espaço no banco: <b>${acTo.count}</b> itens AC do seu inventário${acTo.classes ? ` (${acTo.classes} classes)` : ""} podem ir para lá sem gastar nada.` : "";
  const bankLine = inBank
    ? `<div class="dc-bank">Banco: <b>${fmt(bank?.used || 0)}</b>${bank?.max ? ` de ${fmt(bank.max)}` : ""} espaços usados${bank?.free ? ` · mais ${fmt(bank.free)} itens AC que não ocupam espaço (não aparecem aqui)` : ""}.
       ${bankFull ? "<b>Banco cheio:</b> descarte daqui o que pode sair para abrir espaço." : ""}</div>`
    : `<div class="dc-bank"><b>${toBank}</b> itens que não convém descartar podem ir para o <b>banco</b>.
       ${hasBank ? `Banco: ${fmt(bank.used)}${bank.max ? ` de ${fmt(bank.max)}` : ""} espaços${bankFull ? " (cheio: limpe o banco também, no botão Banco acima)" : ""}.` :
         "O banco desta captura está vazio: rode o script do Skua (veja o README) para o app ver o banco."}${acHint}</div>`;
  const what = inBank ? "do banco " : "";
  const limit = sl.max ? ` <span class="muted">· ${inBank ? "banco" : "inventário"} com ${fmt(sl.used)} itens, limite ${fmt(sl.max)}</span>` : "";
  const left = inBank
    ? `${r.skipped.classes} classes e ${fmt(r.skipped.ac || 0)} itens AC ficaram de fora`
    : `${r.skipped.classes} classes e ${r.skipped.equipped} equipados ficaram de fora`;
  const empty = inBank && !r.checked
    ? `<div class="none">${hasBank ? "Nada no banco ocupa espaço." : "O banco desta captura está vazio: rode o script do Skua (veja o README) para o app ver o banco."}</div>` : "";
  const top = dcSwitch() + `
    <div class="dc-summary">
      <div class="dc-headline"><b class="dc-big ok">${n("safe")}</b> itens ${what}podem sair sem risco${limit}</div>
      <div class="muted small">${r.checked} conferidos · ${left}${r.member ? "" : " · você não é membro agora, então item que só volta para membro conta como risco"}${needs.size ? ` · ${needs.size} materiais dos seus planos protegidos` : " · abra seus planos no Planejador para protegermos os materiais deles"}</div>
      ${bankLine}
      <div class="dc-tools">
        <label class="toggle"><input type="checkbox" id="dc-mats" ${dcState.mats ? "checked" : ""}> Mostrar materiais (itens que acumulam)</label>
        <button class="btn btn-sm" id="dc-refresh">Conferir de novo</button>
      </div>
    </div>${empty}`;
  const body = DC_GROUPS.map(([k, title, hint, tone]) => {
    const list = g[k].filter((i) => dcState.mats || !i.material);
    if (!g[k].length) return "";
    const open = dcState.open[k] ?? false;
    return `<details class="dc-group ${tone}" data-k="${k}" ${open ? "open" : ""}>
      <summary><span class="dc-dot"></span><b>${title}</b> <span class="muted">(${list.length}${list.length !== n(k) ? ` de ${n(k)}` : ""})</span><span class="hint">${hint}${k !== "safe" && !inBank ? " Prefira guardar no banco." : ""}</span></summary>
      <div class="list">${list.map(dcRow).join("") || `<div class="none">Só materiais aqui (marque "Mostrar materiais").</div>`}</div>
    </details>`;
  }).join("");
  $("#dc-out").innerHTML = top + body;
  $("#dc-refresh").addEventListener("click", () => checkDiscard(true));
  bindSwitch();
  $("#dc-mats").addEventListener("change", (e) => { dcState.mats = e.target.checked; drawDiscard(); });
  $$("#dc-out details").forEach((d) => d.addEventListener("toggle", () => { dcState.open[d.dataset.k] = d.open; }));
}

function dcRow(i) {
  const tags = [];
  if (i.material) tags.push(`<span class="tag">${fmt(i.qty)}${i.stack > 1 ? ` / ${fmt(i.stack)}` : ""}</span>`);
  if (i.plan) tags.push(`<span class="tag equip">plano</span>`);
  if (i.usedIn) tags.push(`<span class="tag" title="A wiki diz que ele é usado em merge ou quest">usado em merge/quest</span>`);
  if (i.ac) tags.push(`<span class="tag ac">AC</span>`);
  if (i.member) tags.push(`<span class="tag member">Member</span>`);
  const name = i.slug ? `<a href="#" data-wiki="${esc(i.slug)}">${esc(i.name)}</a>` : esc(i.name);
  const how = i.recover ? ` · <span class="muted">pegar de novo: ${esc(i.recover)}</span>` : "";
  return `<div class="row dc-row"><div style="min-width:0"><div class="name">${name}</div>
    <div class="sub">${esc(i.type)} · ${esc(i.reason)}${how}</div></div>
    <div class="right">${tags.join("")}</div></div>`;
}
document.addEventListener("data-loaded", () => { dcState.data = {}; checkCache = {}; });

/* ================= sazonais ================= */
let evTimer = null;
async function renderSeasonal() {
  // Itens que não voltam: conferidos na wiki (inventário, banco e casa)
  if (state.data) renderNoReturn(); else $("#ev-rares").innerHTML = `<div class="none">Carregue uma captura.</div>`;
  // Eventos do mês (calendário montado a partir da wiki)
  clearTimeout(evTimer);
  const ev = await api("/api/events").catch(() => null);
  if (!ev) return;
  if (ev.running) {
    $("#ev-hint").textContent = `Lendo a wiki: ${ev.done}/${ev.total || "?"} eventos`;
    $("#ev-list").innerHTML = `<div class="wiki-loading">Montando o calendário...</div>`;
    evTimer = setTimeout(renderSeasonal, 1500);
    return;
  }
  if (!ev.events.length) {
    $("#ev-hint").textContent = "";
    $("#ev-list").innerHTML = `<div class="none">O calendário vem das páginas de evento da wiki.
      <button class="btn btn-sm" id="ev-build">Montar calendário (lê ~70 páginas, uma vez)</button></div>`;
    $("#ev-build").addEventListener("click", async () => { await api("/api/events", { method: "POST" }); renderSeasonal(); });
    return;
  }
  const now = new Date(), m = now.getMonth() + 1, next = (m % 12) + 1;
  const names = ["", "janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
  const pick = (mm) => ev.events.filter((e) => e.months.includes(mm));
  const block = (mm) => {
    const list = pick(mm);
    const after = (mm % 12) + 1, before = ((mm + 10) % 12) + 1;
    return `<div class="grp">${names[mm]} <span class="muted">(${list.length})</span></div>` + (list.map((e) => {
      const last = !e.months.includes(after), first = !e.months.includes(before);
      const badges = (missingState.list || []).filter((b) => e.name.length > 3
        && `${b.title} ${b.desc}`.toLowerCase().includes(e.name.toLowerCase().replace(/\s*\(.*\)\s*$/, ""))).slice(0, 3);
      return `
      <div class="row"><div style="min-width:0"><a href="#" data-wiki="${esc(e.slug)}" class="name">${esc(e.name)}</a>
        <div class="sub">${esc(e.occasion || e.date)}</div>
        ${badges.length ? `<div class="sub ev-badges">Conquista que falta: ${badges.map((b) => esc(b.title)).join(", ")}</div>` : ""}</div>
        <div class="right">${mm === m && last ? `<span class="tag hot">Último mês</span>` : mm !== m && first ? `<span class="tag">Começa</span>` : ""}</div></div>`;
    }).join("") || `<div class="none">Nenhum evento listado.</div>`);
  };
  $("#ev-hint").textContent = `${ev.events.length} eventos no calendário`
    + (missingState.list.length ? "" : " · abra Conquistas → \"Ver as que faltam\" para cruzar com os eventos");
  $("#ev-list").innerHTML = block(m) + block(next);
}
tabHooks.seasonal = renderSeasonal;

const nrState = { seq: 0 };
// Próximos eventos primeiro: dezembro (agora), janeiro, fevereiro... e os sem mês no fim.
const MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
function monthOrder(label) {
  const i = MONTHS.indexOf(String(label).split("/")[0]);
  return i < 0 ? 99 : (i - new Date().getMonth() + 12) % 12;
}
async function renderNoReturn(refresh = false) {
  const box = $("#ev-rares"), seq = ++nrState.seq;
  box.innerHTML = `<div class="wiki-loading" id="nr-loading">Conferindo seus itens na wiki...</div>`;
  let r;
  try {
    r = await wikiCheck("all", refresh, (pr) => { if (seq === nrState.seq) $("#nr-loading").textContent = checkMsg(pr); });
  } catch {
    if (seq === nrState.seq) box.innerHTML = `<div class="none">Não consegui conferir na wiki agora.</div>`;
    return;
  }
  if (seq !== nrState.seq) return;
  const where = (i) => `${esc(i.type)} · ${SECTION_LABELS[i.section] || esc(i.section)}`;
  const line = (i) => `<div class="row"><div style="min-width:0">
      <div class="name">${i.slug ? `<a href="#" data-wiki="${esc(i.slug)}">${esc(i.name)}</a>` : esc(i.name)}</div>
      <div class="sub">${where(i)}</div></div>
      <div class="right">${i.ac ? `<span class="tag ac">AC</span>` : ""}${i.equipped ? `<span class="tag equip">equipado</span>` : ""}</div></div>`;
  const rare = r.groups.keep;
  const leaving = r.groups.caution.filter((i) => /sair/.test(i.reason));
  const byMonth = {};
  r.groups.seasonal.forEach((i) => (byMonth[(i.when || [])[0] || "evento sem mês fixo"] ||= []).push(i));
  const grp = (title, list) => list.length
    ? `<div class="grp">${title} <span class="muted">(${list.length})</span></div>${list.map(line).join("")}` : "";
  const groups = grp("Rare: não voltam mais", rare)
    + grp("Vão sair do jogo (Pseudo-Rare / Special Offer)", leaving)
    + Object.entries(byMonth).sort(([a], [b]) => monthOrder(a) - monthOrder(b))
      .map(([m, list]) => grp(`Sazonais · ${esc(m)}`, list)).join("");
  box.innerHTML = `<div class="nr-tools muted small">${r.checked} itens da conta conferidos na wiki
      <button class="link-btn" id="nr-refresh">Conferir de novo</button></div>`
    + (groups || `<div class="none">Nenhum item raro ou sazonal na conta.</div>`);
  $("#nr-refresh").addEventListener("click", () => renderNoReturn(true));
}

/* ================= conquistas que faltam ================= */
// Dica geral de cada categoria (a página de cada conquista tem o requisito exato).
const BADGE_CAT_HINT = {
  "Legendary": "Normalmente de membership ou eventos antigos; muitas não dá mais para conseguir.",
  "Epic Hero": "Quests longas e chefes difíceis do jogo.",
  "Battle": "Sagas, chefes e quests do jogo.",
  "Support": "Comprando membership ou pacote de AC no período indicado.",
  "Exclusive": "Eventos, pacotes e itens de tempo limitado.",
  "Artix Entertainment": "Prêmios de concursos e participação na comunidade da Artix.",
  "HeroMart": "Comprando produtos físicos na HeroMart (loja da Artix).",
};
const missingState = { list: [], howto: new Map(), open: new Set() };

function drawMissing() {
  const pt = getDescLang() === "pt";
  const groups = {};
  missingState.list.forEach((b, i) => (groups[b.category] ||= []).push([b, i]));
  $("#badges-missing").innerHTML = Object.entries(groups).map(([cat, list]) => `
    <section class="badge-cat"><h3>${esc(pt ? BADGE_CATEGORIES_PT[cat] || cat : cat)} — faltam <span>(${list.length})</span></h3>
      ${pt && BADGE_CAT_HINT[cat] ? `<p class="muted cat-hint">${esc(BADGE_CAT_HINT[cat])}</p>` : ""}
      <div class="badge-grid">${list.map(([b, i]) => `
        <div class="badge missing">
          ${b.image ? `<img src="${esc(b.image)}" alt="" loading="lazy" onerror="this.style.visibility='hidden'">` : ""}
          <div style="min-width:0"><b>${esc(b.title)}</b>
            <p>${esc(pt ? translations.get(b.desc) || b.desc : b.desc)}</p>
            ${b.slug ? `<button class="link-btn" data-howto="${i}">${pt ? "Como conseguir" : "How to get"} ▾</button>
            <div class="howto" id="howto-${i}" hidden></div>` : ""}
          </div>
        </div>`).join("")}</div></section>`).join("");
  missingState.open.forEach((i) => {  // quem estava aberto continua aberto
    const box = $(`#howto-${i}`), btn = $(`[data-howto="${i}"]`);
    if (!box) return;
    box.hidden = false;
    btn.textContent = btn.textContent.replace("▾", "▴");
    renderHowto(i);
  });
}

function renderHowto(i) {
  const box = $(`#howto-${i}`), info = missingState.howto.get(i);
  if (!box || !info) return;
  const pt = getDescLang() === "pt";
  const req = pt ? info.requirementsPt : info.requirements, notes = pt ? info.notesPt : info.notes;
  const b = missingState.list[i];
  box.innerHTML = `
    ${req ? `<div class="howto-k">${pt ? "Requisito" : "Requirements"}</div><div>${esc(req).replace(/\n/g, "<br>")}</div>` : ""}
    ${req && pt && req !== info.requirements ? `<div class="howto-orig" title="Nomes de quests e mapas aparecem assim no jogo">EN: ${esc(info.requirements)}</div>` : ""}
    ${notes ? `<div class="howto-k">${pt ? "Observações" : "Notes"}</div><div>${esc(notes).replace(/\n/g, "<br>")}</div>` : ""}
    ${!req && !notes ? `<div class="muted">A wiki não lista o requisito desta conquista.</div>` : ""}
    <a href="#" data-wiki="${esc(b.slug)}">${pt ? "Abrir na wiki do app" : "Open in app wiki"}</a>`;
}

$("#badges-missing").addEventListener("click", async (e) => {
  const btn = e.target.closest("[data-howto]");
  if (!btn) return;
  const i = Number(btn.dataset.howto), box = $(`#howto-${i}`);
  box.hidden = !box.hidden;
  missingState.open[box.hidden ? "delete" : "add"](i);
  btn.textContent = btn.textContent.replace(/[▾▴]$/, box.hidden ? "▾" : "▴");
  if (box.hidden || missingState.howto.has(i)) return renderHowto(i);
  box.innerHTML = `<div class="muted">Lendo a página da conquista na wiki...</div>`;
  try {
    missingState.howto.set(i, await api(`/api/badges/howto?slug=${encodeURIComponent(missingState.list[i].slug)}`));
    renderHowto(i);
  } catch (err) {
    box.innerHTML = `<div class="muted">Não consegui ler a wiki agora (${esc(err.message)}).</div>`;
  }
});

$("#badges-missing-btn").addEventListener("click", async () => {
  const character = state.data?.character;
  if (!character) return;
  const line = $("#badges-missing-line");
  line.textContent = "Comparando com a lista da wiki...";
  try {
    const r = await api(`/api/badges/missing?character=${encodeURIComponent(character)}`);
    const head = `Você tem ${r.have} de ${r.total} conquistas listadas na wiki · faltam ${r.missing.length}`;
    missingState.list = r.missing;
    missingState.howto = new Map();
    missingState.open = new Set();
    line.textContent = head;
    drawMissing();
    if (getDescLang() !== "pt") return;
    // Mostra em inglês na hora e troca pela tradução em lotes (só na primeira vez; depois fica no cache).
    const todo = [...new Set(r.missing.map((b) => b.desc).filter((t) => t && !translations.has(t)))];
    for (let k = 0; k < todo.length; k += 150) {
      line.textContent = `${head} · traduzindo ${Math.min(k + 150, todo.length)}/${todo.length}...`;
      const chunk = todo.slice(k, k + 150);
      const t = await api("/api/translate-many", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ texts: chunk }),
      });
      chunk.forEach((s, j) => t.texts[j] && translations.set(s, t.texts[j]));
      if (missingState.list !== r.missing) return;  // outra busca começou
      drawMissing();
    }
    line.textContent = head;
  } catch (e) {
    line.textContent = `Não consegui comparar (${e.message}).`;
  }
});
$$("#badges-lang button").forEach((b) => b.addEventListener("click", () => missingState.list.length && drawMissing()));
document.addEventListener("data-loaded", () => { $("#badges-missing-btn").hidden = !state.data?.character; });

/* ================= visual do personagem (CharPage) ================= */
// O CharPage oficial roda o SWF do personagem no Ruffle; fazemos o mesmo aqui.
const RUFFLE = "https://unpkg.com/@ruffle-rs/ruffle@0.7.1/";
const charView = { key: null, ruffle: null };

function loadRuffle() {
  if (!charView.ruffle) {
    charView.ruffle = new Promise((resolve, reject) => {
      window.RufflePlayer = window.RufflePlayer || {};
      window.RufflePlayer.config = {
        publicPath: RUFFLE, autoplay: "on", unmuteOverlay: "hidden", splashScreen: false,
        backgroundColor: "#000000", letterbox: "on", contextMenu: "off",
        // O SWF oficial usa ExternalInterface (sem isso ele não lê o personagem e mostra o "Zhoom").
        warnOnUnsupportedContent: false, showSwfDownload: false, allowScriptAccess: true,
      };
      const s = document.createElement("script");
      s.src = `${RUFFLE}ruffle.js`;
      s.onload = resolve;
      s.onerror = () => { charView.ruffle = null; reject(new Error("Ruffle indisponível")); };
      document.head.appendChild(s);
    });
  }
  return charView.ruffle;
}

// O Ruffle animando o set o tempo todo pesa (sets com muita animação travam PCs mais fracos).
// Então o personagem é desenhado UMA vez, escondido, vira uma foto JPEG salva no app e o Ruffle
// é desligado. Nas próximas aberturas só a foto aparece; o Ruffle volta só se o visual mudar.
async function renderCharView(refresh = false) {
  const character = state.data?.character;
  const card = $("#char-card");
  if (!character) { card.hidden = true; return; }
  if (!refresh && charView.key === character) return;
  charView.key = character;
  card.hidden = false;
  $("#char-name").textContent = character;
  $("#char-meta").textContent = "Buscando no CharPage...";
  $("#char-set").innerHTML = "";
  try {
    const cp = await api(`/api/charpage?character=${encodeURIComponent(character)}${refresh ? "&refresh=true" : ""}`);
    if (charView.key !== character) return;
    $("#char-meta").textContent = [cp.level && `Nível ${cp.level}`, cp.faction, cp.guild && `Guild ${cp.guild}`]
      .filter(Boolean).join(" · ");
    $("#char-set").innerHTML = cp.set.map((s) =>
      `<li><span>${esc(s.slot)}</span><a href="#" data-wiki-search="${esc(s.name)}">${esc(s.name)}</a></li>`).join("");
    const imgUrl = `/api/charpage/image?character=${encodeURIComponent(character)}&v=${cp.key}`;
    if (!refresh && cp.imageKey && cp.imageKey === cp.key) {
      showCharImage(imgUrl, character);
      return;
    }
    $("#char-view").innerHTML = `<span class="muted">Desenhando o personagem (só desta vez)...</span>`;
    const data = await snapshotChar(cp);
    if (charView.key !== character) return;
    await api(`/api/charpage/image?character=${encodeURIComponent(character)}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: cp.key, data }),
    }).catch(() => null);  // sem salvar, ainda mostra a foto desta vez
    showCharImage(data, character);
  } catch (e) {
    if (charView.key !== character) return;
    $("#char-view").innerHTML = `<span class="muted">Não consegui mostrar o visual (${esc(e.message)}).</span>`;
    if ($("#char-meta").textContent.startsWith("Buscando")) $("#char-meta").textContent = "";
  }
}

function showCharImage(src, character) {
  $("#char-view").innerHTML = `<img src="${esc(src)}" alt="Visual de ${esc(character)}">`;
  const dl = $("#char-download");
  dl.href = src;
  dl.download = `Visual-${character}.jpg`;
  dl.hidden = false;
}

async function snapshotChar(cp) {
  await loadRuffle();
  const box = document.createElement("div");
  box.className = "char-offscreen";
  document.body.appendChild(box);
  const player = window.RufflePlayer.newest().createPlayer();
  box.appendChild(player);
  try {
    try { performance.setResourceTimingBufferSize(2000); } catch { /* ok */ }
    // O canvas 2D deixa copiar a imagem (o WebGL devolve em branco).
    await player.load({ url: cp.swf, parameters: cp.flashvars, base: "https://game.aq.com/game/gamefiles/",
                        preferredRenderer: "canvas", quality: "high" });
    // Espera as peças do set (os .swf de cada item) pararem de chegar. Nem todas vêm sempre
    // (ex.: o cabelo some com elmo), então vale "2,5 s sem nada novo", com limite de 15 s.
    const files = [...new Set([...new URLSearchParams(cp.flashvars.replace(/^&/, ""))]
      .filter(([k, v]) => /^str\w*File$/.test(k) && v).map(([, v]) => v.split("/").pop()))];
    const loaded = () => {
      const got = performance.getEntriesByType("resource").map((e) => e.name);
      return files.filter((f) => got.some((u) => u.includes(f))).length;
    };
    const start = Date.now();
    let last = -1, since = Date.now();
    while (Date.now() - start < 15000) {
      const n = loaded();
      if (n !== last) { last = n; since = Date.now(); }
      if (n === files.length || (n > 0 && Date.now() - since > 2500)) break;
      await new Promise((ok) => setTimeout(ok, 300));
    }
    await new Promise((ok) => setTimeout(ok, 1500));  // tempo para montar e desenhar o quadro
    const canvas = player.shadowRoot?.querySelector("canvas");
    if (!canvas) throw new Error("o Ruffle não desenhou");
    return canvas.toDataURL("image/jpeg", 0.9);
  } finally {
    player.remove();  // desliga o Ruffle: nada fica animando
    box.remove();
  }
}
$("#char-refresh").addEventListener("click", () => renderCharView(true));
$("#char-set").addEventListener("click", (e) => {
  const a = e.target.closest("[data-wiki-search]");
  if (!a) return;
  e.preventDefault();
  showTab("wiki");
  $("#wiki-q").value = a.dataset.wikiSearch;
  wikiSearch(a.dataset.wikiSearch, true, true);
});
document.addEventListener("data-loaded", () => renderCharView());

/* ================= tradução da wiki ================= */
window.afterWikiRender = () => {
  const btn = $("#wiki-translate");
  if (!btn) return;
  btn.addEventListener("click", async () => {
    const body = $("#wiki-page .wiki-body");
    if (btn.dataset.on) {
      body.querySelectorAll("[data-orig]").forEach((n) => (n.textContent = n.dataset.orig));
      // os nós de texto foram trocados por <span data-orig>, voltar o texto basta
      btn.textContent = "Traduzir"; delete btn.dataset.on;
      return;
    }
    // Só texto corrido: nomes em links e rótulos em negrito ficam em inglês (como no jogo).
    const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => (n.textContent.trim().length > 3 && /[a-z]{3}/i.test(n.textContent)
        && n.parentElement.offsetParent !== null  // só o que está na tela (no modo quest, a quest aberta)
        && !n.parentElement.closest("a, strong, b, .wquest-title, h3, h4")
        ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT),
    });
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    const texts = [...new Set(nodes.map((n) => n.textContent.trim()))].slice(0, 500);
    btn.textContent = "Traduzindo..."; btn.disabled = true;
    try {
      const missing = texts.filter((t) => !translations.has(t));
      if (missing.length) {
        const r = await api("/api/translate-many", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ texts: missing }) });
        missing.forEach((t, i) => r.texts[i] && translations.set(t, r.texts[i]));
      }
      nodes.forEach((n) => {
        const t = n.textContent.trim();
        if (!translations.has(t)) return;
        const span = document.createElement("span");
        span.dataset.orig = n.textContent;
        span.textContent = n.textContent.replace(t, translations.get(t));
        n.replaceWith(span);
      });
      btn.textContent = "Original (EN)"; btn.dataset.on = "1";
    } catch {
      btn.textContent = "Não consegui traduzir";
    } finally { btn.disabled = false; }
  });
};

// Telas que dependem da captura se atualizam quando outra captura é carregada.
document.addEventListener("data-loaded", () => {
  const active = $(".nav-item.active")?.dataset.tab;
  if (["reputation", "gear", "cleanup", "seasonal"].includes(active)) tabHooks[active]();
});
