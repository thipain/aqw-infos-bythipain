// AQW Infos — interface (JS puro, sem build)
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n) => Number(n || 0).toLocaleString("pt-BR");

const SECTION_LABELS = { inventory: "Inventário", bank: "Banco", house: "Casa" };
const state = {
  data: null,          // análise carregada
  source: "",          // "" = ao vivo, senão caminho do arquivo
  status: null,
  sort: { key: "topBoost", dir: -1 },
  filters: { q: "", section: "", type: "", boost: false, rare: false, ac: false, member: false },
  lastCounts: "",
  goal: null,          // objetivo ativo {name, materials[], progress, etc.}
  goalFilter: false,   // se true, filtra farm/planner pelo objetivo
};

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) throw new Error(`${r.status}`);
  return r.json();
}

/* ---------------- menu lateral ---------------- */
const PAGES = {
  highlights: ["Destaques", "O que vale a pena olhar no seu personagem"],
  items: ["Itens", "Inventário, banco e casa num lugar só"],
  badges: ["Conquistas", "Badges públicas do CharPage e as que faltam"],
  reputation: ["Reputação", "Rank de cada facção e quanto falta"],
  history: ["Histórico", "O que mudou entre duas capturas e a evolução no tempo"],
  characters: ["Personagens", "Todas as suas contas: busca de itens e materiais somados"],
  combat: ["Combate", "Medidor de dano, avisos dos Ultras e vida do grupo"],
  forge: ["Forge", "Enhancements da Forge: o que você já liberou e o que falta"],
  farm: ["Farm ao vivo", "Kills, drops, gold e XP por hora enquanto você joga"],
  goal: ["Objetivo Único", "Seu alvo principal: progresso, materiais e tempo estimado"],
  planner: ["Planejador de farm", "O que falta para você conseguir um item"],
  dailies: ["Dailies", "Checklist com o tempo até o reset do servidor"],
  ultras: ["Guia dos Ultras", "Classes recomendadas e como matar cada ultra boss"],
  classes: ["Guia de classes", "Qual classe sua usar para cada tarefa e o enhancement certo"],
  gear: ["Equipamento", "Melhor combinação de bônus com o que você tem"],
  cleanup: ["Limpeza", "Espaço usado e o que dá para tirar"],
  seasonal: ["Sazonais", "Eventos do mês e seus itens que não voltam"],
  wiki: ["AQW Wiki", "Quests, itens, monstros e locais sem sair do app"],
  capture: ["Captura", "Escuta passiva do tráfego do jogo"],
};
const tabHooks = {};

function showTab(name) {
  $$(".nav-item").forEach((x) => x.classList.toggle("active", x.dataset.tab === name));
  $$(".panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
  const [title, sub] = PAGES[name] || [name, ""];
  $("#page-title").textContent = title;
  $("#page-sub").textContent = sub;
  setSidebar(false);
  window.scrollTo({ top: 0 });
  tabHooks[name]?.();
}
$$(".nav-item").forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));
document.addEventListener("click", (e) => { const b = e.target.closest("[data-goto]"); if (b) showTab(b.dataset.goto); });

function setSidebar(open) {
  $("#sidebar").classList.toggle("open", open);
  $("#scrim").hidden = !open;
}
$("#menu-btn").addEventListener("click", () => setSidebar(true));
$("#scrim").addEventListener("click", () => setSidebar(false));

/* ---------------- tema ---------------- */
const themeSel = $("#theme-select");
const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");
const resolveTheme = (t) => (t === "system" ? (darkQuery.matches ? "dage" : "artix") : t || "dage");
function applyTheme(t) {
  themeSel.value = t;
  document.documentElement.dataset.theme = resolveTheme(t);
}
applyTheme((() => { try { return localStorage.getItem("theme"); } catch { return null; } })() || "dage");
themeSel.addEventListener("change", () => {
  applyTheme(themeSel.value);
  try { localStorage.setItem("theme", themeSel.value); } catch { /* sem storage */ }
});
darkQuery.addEventListener("change", () => { if (themeSel.value === "system") applyTheme("system"); });

/* ---------------- pedaços reutilizáveis ---------------- */
const boostChips = (it) =>
  it.boosts.length
    ? `<div class="boosts">${it.boosts.map((b) => `<span class="boost ${b.key}">+${b.pct}% ${esc(b.label)}</span>`).join("")}</div>`
    : "";

// Enquanto não cruzamos com a Wiki, raridades sem nome confirmado aparecem como "Raro".
const rareLabel = (it) => (it.rarityName.startsWith("Raridade") ? "Raro" : it.rarityName);

const tags = (it) => {
  const t = [];
  if (it.equipped) t.push(`<span class="tag equip">Equipado</span>`);
  if (it.isRare) t.push(`<span class="tag rare">${esc(rareLabel(it))}</span>`);
  if (it.ac) t.push(`<span class="tag ac">AC</span>`);
  if (it.member) t.push(`<span class="tag member">Member</span>`);
  return t.length ? `<div class="tags">${t.join("")}</div>` : "";
};

const row = (it, right = "", sub = "") =>
  `<div class="row" data-id="${esc(it.id)}">
     <div style="min-width:0">
       <div class="name">${esc(it.name)}</div>
       <div class="sub">${sub || `${esc(it.type)} · ${SECTION_LABELS[it.section] || esc(it.section)}`}</div>
     </div>
     <div class="right">${right}</div>
   </div>`;

const listOrEmpty = (arr, render, empty) => (arr.length ? arr.map(render).join("") : `<div class="none">${empty}</div>`);

/* ---------------- destaques ---------------- */
function renderHighlights() {
  const d = state.data;
  $("#empty-state").hidden = !!d;
  $("#highlights").hidden = !d;
  if (!d) return;
  const s = d.summary, h = d.highlights;

  $("#stats").innerHTML = [
    [fmt(s.total), "Itens capturados"],
    [`${s.classesMaxed}/${s.classes}`, "Classes rank 10"],
    [fmt(h.boosted.length), "Itens com boost"],
    [fmt(s.voucherGold), "Gold em vouchers"],
    [fmt(s.ac), "Itens AC"],
    [fmt(h.atCap.length), "Recursos no limite"],
  ].map(([v, l]) => `<div class="stat"><div class="v">${v}</div><div class="l">${l}</div></div>`).join("");

  $("#h-boosted").innerHTML = listOrEmpty(h.boosted, (it) =>
    `<div class="row" data-id="${esc(it.id)}">
       <div style="min-width:0">
         <div class="name">${esc(it.name)}</div>
         <div class="sub">${esc(it.type)} · ${SECTION_LABELS[it.section] || it.section}${it.equipped ? " · equipado" : ""}</div>
         ${boostChips(it)}
       </div>
     </div>`, "Nenhum item com boost.");

  $("#h-house").innerHTML = listOrEmpty(h.houseQuests, (it) =>
    row(it, `<span class="tag">${esc(it.type)}</span>`, esc(it.desc.slice(0, 80)) + (it.desc.length > 80 ? "…" : "")),
    "Nenhum item de casa com quest encontrado.");

  const capRows = [...h.atCap, ...h.nearCap];
  $("#h-cap").innerHTML = listOrEmpty(capRows, (it) => {
    const pct = Math.min(100, (it.qty / it.stack) * 100);
    return row(it, `<div>${fmt(it.qty)} / ${fmt(it.stack)}</div><div class="bar ${pct >= 100 ? "full" : ""}"><span style="width:${pct}%"></span></div>`);
  }, "Nenhum recurso perto do limite.");

  $("#h-classes").innerHTML = listOrEmpty(h.classesTodo, (it) =>
    row(it, `<span class="tag">Rank ${it.classRank}</span>`, `${fmt(it.qty)} pontos de classe`), "Todas as classes estão no rank 10!");

  // A raridade que o jogo manda não diz se o item volta: a lista certa sai da wiki (tela Sazonais).
  const nr = typeof checkCache !== "undefined" && checkCache[`all:${state.source || "live"}`];
  $("#h-rares").innerHTML = nr
    ? listOrEmpty([...nr.groups.keep, ...nr.groups.seasonal].slice(0, 12), (it) =>
        `<div class="row"><div style="min-width:0"><div class="name">${esc(it.name)}</div><div class="sub">${esc(it.reason)}</div></div>
         <div class="right"><span class="tag rare">${it.status === "keep" ? "Rare" : "Sazonal"}</span></div></div>`, "Nenhum item raro ou sazonal.")
      + `<button class="btn btn-sm" data-goto="seasonal">Ver todos em Sazonais</button>`
    : `<div class="none">Conferido na AQW Wiki (Rare, Seasonal, Pseudo-Rare), não pela raridade do jogo.</div>
       <button class="btn btn-sm" data-goto="seasonal">Conferir em Sazonais</button>`;
}

/* ---------------- tabela de itens ---------------- */
function setupFilters() {
  const d = state.data;
  const sections = d ? Object.keys(d.summary.bySection) : [];
  $("#f-sections").innerHTML = ["", ...sections].map((s) =>
    `<button class="chip ${state.filters.section === s ? "active" : ""}" data-s="${s}">${s ? SECTION_LABELS[s] || s : "Tudo"}${s ? ` (${d.summary.bySection[s]})` : ""}</button>`
  ).join("");
  $$("#f-sections .chip").forEach((c) => c.addEventListener("click", () => { state.filters.section = c.dataset.s; setupFilters(); renderTable(); }));

  const types = d ? Object.entries(d.summary.byType) : [];
  $("#f-type").innerHTML = `<option value="">Todos os tipos</option>` +
    types.map(([t, n]) => `<option value="${esc(t)}" ${state.filters.type === t ? "selected" : ""}>${esc(t)} (${n})</option>`).join("");
}

// Busca sem acento e sem maiúsculas ("lamina" acha "Lâmina").
const fold = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const collator = new Intl.Collator("pt-BR");
const PAGE_ROWS = 150;
// Ordenação e HTML das linhas ficam guardados: digitar na busca só filtra.
const itemsCache = { data: null, sortKey: "", sorted: [], html: new Map() };
let tableShown = PAGE_ROWS;

function sortedItems() {
  const d = state.data, sk = `${state.sort.key}:${state.sort.dir}`;
  if (itemsCache.data !== d) {
    itemsCache.data = d;
    itemsCache.sortKey = "";
    itemsCache.html = new Map();
    d.items.forEach((it) => { it._q = fold(`${it.name}\n${it.desc}`); });
  }
  if (itemsCache.sortKey !== sk) {
    const { key, dir } = state.sort;
    itemsCache.sorted = [...d.items].sort((a, b) => {
      const x = a[key] ?? "", y = b[key] ?? "";
      const r = typeof x === "number" && typeof y === "number" ? x - y : collator.compare(String(x), String(y));
      return r * dir || collator.compare(a.name, b.name);
    });
    itemsCache.sortKey = sk;
  }
  return itemsCache.sorted;
}

function filteredItems() {
  if (!state.data) return [];
  const f = state.filters;
  const words = fold(f.q).split(/\s+/).filter(Boolean);
  return sortedItems().filter((it) =>
    (!f.section || it.section === f.section) &&
    (!f.type || it.type === f.type) &&
    (!f.boost || it.boosts.length) &&
    (!f.rare || it.isRare) &&
    (!f.ac || it.ac) &&
    (!f.member || it.member) &&
    words.every((w) => it._q.includes(w))
  );
}

function itemRow(it) {
  let html = itemsCache.html.get(it);
  if (!html) {
    html = `<tr data-id="${esc(it.id)}">
       <td><div class="name">${esc(it.name)}</div>${tags(it)}</td>
       <td>${esc(it.type)}${it.classRank ? ` <span class="tag">Rank ${it.classRank}</span>` : ""}</td>
       <td>${SECTION_LABELS[it.section] || esc(it.section)}</td>
       <td>${esc(it.rarityName)}</td>
       <td>${boostChips(it) || '<span class="muted">—</span>'}</td>
       <td class="num">${it.stack > 1 ? `${fmt(it.qty)}<span class="muted"> / ${fmt(it.stack)}</span>` : fmt(it.qty)}</td>
     </tr>`;
    itemsCache.html.set(it, html);
  }
  return html;
}

let tableItems = [];
function renderTable(keepPage = false) {
  tableItems = filteredItems();
  if (!keepPage) tableShown = PAGE_ROWS;
  $$("#items-table th").forEach((th) => th.classList.toggle("sorted", th.dataset.sort === state.sort.key));
  $("#items-table tbody").innerHTML = tableItems.slice(0, tableShown).map(itemRow).join("");
  const rest = tableItems.length - tableShown;
  $("#items-more").hidden = rest <= 0;
  $("#items-more").textContent = `Mostrar mais ${fmt(Math.min(rest, PAGE_ROWS * 2))} de ${fmt(rest)}`;
  $("#items-count").textContent = state.data ? `${fmt(tableItems.length)} de ${fmt(state.data.items.length)} itens` : "";
}

// Mais linhas aparecem sozinhas ao rolar até o fim da tabela.
function showMoreRows() {
  if (tableShown >= tableItems.length) return;
  const from = tableShown;
  tableShown += PAGE_ROWS * 2;
  $("#items-table tbody").insertAdjacentHTML("beforeend", tableItems.slice(from, tableShown).map(itemRow).join(""));
  const rest = tableItems.length - tableShown;
  $("#items-more").hidden = rest <= 0;
  $("#items-more").textContent = `Mostrar mais ${fmt(Math.min(rest, PAGE_ROWS * 2))} de ${fmt(rest)}`;
}
$("#items-more").addEventListener("click", showMoreRows);
new IntersectionObserver((es) => es.some((e) => e.isIntersecting) && showMoreRows(), { rootMargin: "400px" })
  .observe($("#items-more"));

let searchTimer = null;
$("#f-search").addEventListener("input", (e) => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => { state.filters.q = e.target.value; renderTable(); }, 90);
});
$("#f-type").addEventListener("change", (e) => { state.filters.type = e.target.value; renderTable(); });
["boost", "rare", "ac", "member"].forEach((k) =>
  $(`#f-${k}`).addEventListener("change", (e) => { state.filters[k] = e.target.checked; renderTable(); }));
$$("#items-table th").forEach((th) =>
  th.addEventListener("click", () => {
    const k = th.dataset.sort;
    state.sort = { key: k, dir: state.sort.key === k ? -state.sort.dir : (["name", "type", "section"].includes(k) ? 1 : -1) };
    renderTable();
  }));

/* ---------------- detalhe do item ---------------- */
function openItem(id) {
  const it = state.data?.items.find((x) => String(x.id) === String(id));
  if (!it) return;
  $("#drawer-body").innerHTML = `
    <h2>${esc(it.name)}</h2>
    ${tags(it)}
    ${boostChips(it)}
    ${it.desc ? `
      <div class="desc-head">
        <span class="muted" id="desc-status"></span>
        <div class="lang-toggle" role="group" aria-label="Idioma da descrição">
          <button data-lang="pt">PT</button><button data-lang="en">EN</button>
        </div>
      </div>
      <p class="desc" id="desc-text"></p>` : '<p class="desc"><span class="muted">Sem descrição.</span></p>'}
    <dl>
      <dt>Tipo</dt><dd>${esc(it.type)}</dd>
      <dt>Onde está</dt><dd>${SECTION_LABELS[it.section] || esc(it.section)}</dd>
      <dt>Raridade</dt><dd>${esc(it.rarityName)}</dd>
      <dt>Nível</dt><dd>${it.level ?? "—"}</dd>
      <dt>Quantidade</dt><dd>${fmt(it.qty)}${it.stack > 1 ? ` / ${fmt(it.stack)}` : ""}</dd>
      ${it.classRank ? `<dt>Rank</dt><dd>${it.classRank} (${fmt(it.qty)} pts)</dd>` : ""}
      ${it.enhLevel ? `<dt>Encantamento</dt><dd>Nível ${it.enhLevel}</dd>` : ""}
      ${it.hasQuest ? `<dt>Quest</dt><dd>Clique nele dentro da sua casa</dd>` : ""}
    </dl>
    <div class="drawer-actions">
      <button class="btn btn-accent" id="drawer-wiki">Abrir na Wiki do app</button>
      <a class="btn" href="${esc(it.wiki)}" target="_blank" rel="noopener">Site da wiki ↗</a>
    </div>`;
  $("#drawer").hidden = false;
  $("#backdrop").hidden = false;
  $("#drawer-wiki").addEventListener("click", () => {
    closeDrawer();
    showTab("wiki");
    $("#wiki-q").value = it.name;
    wikiSearch(it.name, true, true);
  });
  if (it.desc) {
    $$(".lang-toggle button").forEach((b) =>
      b.addEventListener("click", () => { setDescLang(b.dataset.lang); showDesc(it); }));
    showDesc(it);
  }
}

/* ---------------- tradução da descrição (só a descrição) ---------------- */
const translations = new Map();
const getDescLang = () => { try { return localStorage.getItem("descLang") || "pt"; } catch { return "pt"; } };
const setDescLang = (l) => { try { localStorage.setItem("descLang", l); } catch { /* sem storage */ } };

async function showDesc(it) {
  const lang = getDescLang();
  const textEl = $("#desc-text"), status = $("#desc-status");
  $$(".lang-toggle button").forEach((b) => b.classList.toggle("active", b.dataset.lang === lang));
  if (lang === "en") { textEl.textContent = it.desc; status.textContent = "Original em inglês"; return; }
  if (translations.has(it.desc)) { textEl.textContent = translations.get(it.desc); status.textContent = "Tradução automática"; return; }
  textEl.textContent = it.desc;
  status.textContent = "Traduzindo...";
  try {
    const r = await api("/api/translate", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: it.desc }),
    });
    translations.set(it.desc, r.text);
    if ($("#desc-text") === textEl && getDescLang() === "pt") {
      textEl.textContent = r.text;
      status.textContent = "Tradução automática";
    }
  } catch {
    if ($("#desc-text") === textEl) status.textContent = "Não consegui traduzir agora — mostrando o original.";
  }
}
const closeDrawer = () => { $("#drawer").hidden = true; $("#backdrop").hidden = true; };
$("#drawer-close").addEventListener("click", closeDrawer);
$("#backdrop").addEventListener("click", closeDrawer);
document.addEventListener("keydown", (e) => e.key === "Escape" && closeDrawer());
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-id]");
  if (el && !e.target.closest(".drawer")) openItem(el.dataset.id);
});

/* ---------------- conquistas (badges do CharPage) ---------------- */
const badgeState = { character: null, data: null, loading: false };

async function loadBadges(refresh = false) {
  const character = state.data?.character;
  const line = $("#badges-line");
  $("#badges-refresh").hidden = !character;
  if (!character) {
    line.textContent = "Carregue uma captura para ver as conquistas do personagem.";
    $("#badges").innerHTML = "";
    return;
  }
  if (!refresh && badgeState.character === character && badgeState.data) return renderBadges();
  if (badgeState.loading) return;
  badgeState.loading = true;
  line.textContent = `Buscando as conquistas de ${character} no CharPage...`;
  try {
    badgeState.data = await api(`/api/badges?character=${encodeURIComponent(character)}${refresh ? "&refresh=true" : ""}`);
    badgeState.character = character;
    renderBadges();
  } catch (e) {
    line.textContent = `Não consegui buscar as conquistas (${e.message}). Confira a internet e tente de novo.`;
  } finally {
    badgeState.loading = false;
  }
}

const BADGE_CATEGORIES_PT = {
  "Legendary": "Lendárias", "Epic Hero": "Herói Épico", "Battle": "Batalha", "Support": "Apoio",
  "Exclusive": "Exclusivas", "HeroMart": "HeroMart", "Hidden": "Ocultas", "Artix Entertainment": "Artix Entertainment",
};

async function renderBadges() {
  const d = badgeState.data;
  const pt = getDescLang() === "pt";
  $$("#badges-lang button").forEach((b) => b.classList.toggle("active", b.dataset.lang === (pt ? "pt" : "en")));
  const when = new Date(d.fetchedAt).toLocaleString("pt-BR");
  const line = `${d.total} conquistas de ${d.character} · atualizado em ${when}`;
  $("#badges-line").textContent = line;

  drawBadges(d, pt);
  if (!pt) return;
  const missing = [...new Set(d.badges.map((b) => b.desc).filter((t) => t && !translations.has(t)))];
  if (!missing.length) {
    $("#badges-line").textContent = `${line} · descrições com tradução automática`;
    return;
  }
  // Mostra o original na hora e troca pela tradução quando ela chegar.
  $("#badges-line").textContent = `${line} · traduzindo ${missing.length} descrições (só na primeira vez)...`;
  try {
    const r = await api("/api/translate-many", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ texts: missing }),
    });
    missing.forEach((t, i) => r.texts[i] && translations.set(t, r.texts[i]));
    if (getDescLang() === "pt" && badgeState.data === d) {
      drawBadges(d, true);
      $("#badges-line").textContent = `${line} · descrições com tradução automática`;
    }
  } catch {
    $("#badges-line").textContent = `${line} · não consegui traduzir agora, mostrando o original`;
  }
}

function drawBadges(d, pt) {
  const groups = {};
  d.badges.forEach((b) => (groups[b.category] ||= []).push(b));
  $("#badges").innerHTML = Object.entries(groups).map(([cat, list]) => `
    <section class="badge-cat">
      <h3>${esc(pt ? BADGE_CATEGORIES_PT[cat] || cat : cat)} <span>(${list.length})</span></h3>
      <div class="badge-grid">${list.map((b) => `
        <div class="badge">
          <img src="${esc(b.image)}" alt="" loading="lazy" onerror="this.style.visibility='hidden'">
          <div><b>${esc(b.title)}</b><p>${esc(pt ? translations.get(b.desc) || b.desc : b.desc)}</p></div>
        </div>`).join("")}
      </div>
    </section>`).join("");
}

$("#badges-refresh").addEventListener("click", () => loadBadges(true));
$$("#badges-lang button").forEach((b) => b.addEventListener("click", () => {
  setDescLang(b.dataset.lang);
  if (badgeState.data) renderBadges();
}));
tabHooks.badges = () => loadBadges();

/* ---------------- AQW Wiki ---------------- */
const wiki = { results: [], history: [], current: null, timer: null, seq: 0, indexTimer: null };
const KIND_LABEL = { Quest: "Quest", Quests: "Quem dá quests", Local: "Local", Página: "Página" };

async function wikiSearch(q, exact = false, openFirst = false) {
  q = q.trim();
  const seq = ++wiki.seq;
  if (!q) { renderWikiResults([]); return; }
  if (exact) $("#wiki-results").innerHTML = `<div class="wiki-loading">Procurando na wiki...</div>`;
  try {
    const r = await api(`/api/wiki/search?q=${encodeURIComponent(q)}${exact ? "&exact=true" : ""}`);
    if (seq !== wiki.seq) return;
    renderWikiIndex(r.index);
    renderWikiResults(r.results, q);
    if (openFirst && r.results.length) openWikiResult(r.results[0]);
  } catch (e) {
    if (seq === wiki.seq) $("#wiki-results").innerHTML = `<div class="wiki-tip wiki-error">Não consegui buscar (${esc(e.message)}). Confira a internet.</div>`;
  }
}

function renderWikiResults(list, q = "") {
  wiki.results = list;
  if (!list.length) {
    $("#wiki-results").innerHTML = q
      ? `<div class="wiki-tip"><b>Nada encontrado para “${esc(q)}”.</b><ul><li>Aperte <b>Enter</b> para tentar o nome exato.</li><li>Quests só aparecem pelo nome depois de montar o índice de quests (botão acima).</li></ul></div>`
      : "";
    return;
  }
  $("#wiki-results").innerHTML = list.map((r, i) => `
    <button class="wres" data-i="${i}">
      <span class="kind ${esc(r.kind)}">${esc(KIND_LABEL[r.kind] || r.kind)}</span>
      <b>${esc(r.title)}</b>
      ${r.from ? `<small>em ${esc(r.from)}</small>` : ""}
    </button>`).join("");
  markActiveResult();
}

function markActiveResult() {
  const c = wiki.current;
  $$(".wres").forEach((b) => {
    const r = wiki.results[b.dataset.i];
    b.classList.toggle("active", !!c && r.slug === c.slug && (r.quest ?? null) === (c.quest ?? null));
  });
}

$("#wiki-results").addEventListener("click", (e) => {
  const b = e.target.closest(".wres");
  if (b) openWikiResult(wiki.results[b.dataset.i]);
});

function openWikiResult(r) {
  wiki.history = [];
  openWikiPage(r.slug, { quest: r.quest ?? null });
}

async function openWikiPage(slug, { quest = null, frag = "", push = false } = {}) {
  if (push && wiki.current) wiki.history.push({ ...wiki.current });
  wiki.current = { slug, quest, frag, title: slug.replace(/-/g, " ") };
  markActiveResult();
  const box = $("#wiki-page");
  box.innerHTML = `<div class="wiki-loading">Abrindo ${esc(slug.replace(/-/g, " "))}...</div>`;
  try {
    const p = await api(`/api/wiki/page?slug=${encodeURIComponent(slug)}`);
    if (wiki.current?.slug !== slug) return;
    wiki.current.title = p.title;
    renderWikiPage(p, quest, frag);
    // Registra no histórico do servidor (Fase 5)
    addWikiHistory(slug, p.title);
  } catch (e) {
    box.innerHTML = `${wikiBar(null)}<p class="wiki-error">${e.message === "404" ? "Essa página não existe na wiki." : `Não consegui abrir a página (${esc(e.message)}).`}</p>`;
    bindWikiBar();
  }
}

const wikiBar = (p) => `
  <div class="wiki-bar">
    <button class="btn btn-sm" id="wiki-back" ${wiki.history.length ? "" : "disabled"}>← Voltar</button>
    <span class="crumbs">${wiki.history.map((h) => esc(h.title)).concat(p ? [esc(p.title)] : []).join(" › ")}</span>
    ${p ? `<button class="btn btn-sm" id="wiki-translate">Traduzir</button>
           <a class="btn btn-sm" href="${esc(p.url)}" target="_blank" rel="noopener">Abrir no site ↗</a>` : ""}
  </div>`;

function bindWikiBar() {
  $("#wiki-back")?.addEventListener("click", () => {
    const prev = wiki.history.pop();
    if (prev) openWikiPage(prev.slug, { quest: prev.quest, frag: prev.frag });
  });
}

function renderWikiPage(p, quest, frag) {
  const hasQuest = quest != null && !!p.quests[quest];
  $("#wiki-page").innerHTML = `
    ${wikiBar(p)}
    <h2 class="wiki-title">${esc(hasQuest ? p.quests[quest].title : p.title)}</h2>
    ${hasQuest ? `<div class="wiki-sub">Quest de <a href="#" data-show-all>${esc(p.title)}</a> · ${p.quests.length} quests nesta página
      <button class="btn btn-sm" id="wiki-add-daily">+ Adicionar às dailies</button></div>` : ""}
    ${p.quests.length > 1 ? `<div class="qchips">${p.quests.map((q) =>
      `<button data-q="${q.index}" class="${q.index === quest ? "active" : ""}">${esc(q.title)}</button>`).join("")}</div>` : ""}
    <div class="wiki-body ${hasQuest ? "quest-mode" : ""}">${p.html}</div>`;
  bindWikiBar();
  const body = $("#wiki-page .wiki-body");
  $("#wiki-add-daily")?.addEventListener("click", (e) => {
    window.addDaily?.({ name: p.quests[quest].title, slug: p.slug, quest, note: `Quest de ${p.title}` });
    e.target.textContent = "✓ Adicionada";
    e.target.disabled = true;
  });
  window.afterWikiRender?.(p);
  if (hasQuest) {
    // Mostra o cabeçalho da página (locais, NPC) e só a quest escolhida; o resto some.
    const focus = body.querySelector(`.wquest[data-q="${quest}"]`);
    focus?.classList.add("focus");
    let afterFirst = false;
    [...body.children].forEach((el) => {
      if (el.classList.contains("wquest")) afterFirst = true;
      else if (afterFirst) el.classList.add("q-hide");
    });
  }
  $$("#wiki-page .qchips button").forEach((b) => b.addEventListener("click", () => {
    wiki.current.quest = Number(b.dataset.q);
    renderWikiPage(p, wiki.current.quest, "");
    markActiveResult();
  }));
  $("#wiki-page [data-show-all]")?.addEventListener("click", (e) => {
    e.preventDefault();
    wiki.current.quest = null;
    renderWikiPage(p, null, "");
    markActiveResult();
  });
  if (frag) {
    // Âncora numérica/nomeada da wiki (ex.: artix-s-quests#33): mostra a página toda e rola até ela.
    body.classList.remove("quest-mode");
    const target = body.querySelector(`#w-${CSS.escape(frag)}`);
    if (target) setTimeout(() => target.scrollIntoView({ block: "start" }), 30);
  } else {
    $("#wiki-page").scrollIntoView({ block: "start" });
  }
}

// Links dentro da página da wiki abrem no próprio app.
$("#wiki-page").addEventListener("click", (e) => {
  const a = e.target.closest("a[data-wiki], a[data-anchor]");
  if (!a) return;
  e.preventDefault();
  const body = $("#wiki-page .wiki-body");
  if (a.dataset.anchor != null) {
    body.classList.remove("quest-mode");
    body.querySelector(`#w-${CSS.escape(a.dataset.anchor)}`)?.scrollIntoView({ block: "start", behavior: "smooth" });
    return;
  }
  openWikiPage(a.dataset.wiki, { frag: a.dataset.frag, push: true });
});

$("#wiki-q").addEventListener("input", (e) => {
  clearTimeout(wiki.timer);
  wiki.timer = setTimeout(() => wikiSearch(e.target.value), 220);
});
$("#wiki-form").addEventListener("submit", (e) => {
  e.preventDefault();
  clearTimeout(wiki.timer);
  wikiSearch($("#wiki-q").value, true, true);
});

function renderWikiIndex(ix) {
  if (!ix) return;
  const el = $("#wiki-index");
  const j = ix.job;
  clearTimeout(wiki.indexTimer);
  if (j.running) {
    const pct = j.total ? Math.round((j.done / j.total) * 100) : 0;
    el.innerHTML = `<span>Montando o índice de quests: ${fmt(j.done)}/${j.total ? fmt(j.total) : "?"} páginas</span><div class="progress"><span style="width:${pct}%"></span></div>`;
    wiki.indexTimer = setTimeout(async () => renderWikiIndex(await api("/api/wiki/index").catch(() => null)), 1500);
    return;
  }
  const missing = ix.questPages - ix.questPagesIndexed;
  const base = ix.titles ? `${fmt(ix.titles)} páginas de quests e locais no índice` : "Índice baixa na primeira busca";
  const quests = ix.quests ? ` · ${fmt(ix.quests)} quests pelo nome` : "";
  const btn = ix.questPages && missing > 0
    ? `<button class="btn btn-sm" id="wiki-build">${ix.questPagesIndexed
        ? `Completar índice de quests (${fmt(missing)} páginas)`
        : `Buscar quests pelo nome (lê ${fmt(missing)} páginas da wiki, uma vez)`}</button>`
    : "";
  el.innerHTML = `<span>${base}${quests}</span>${btn}${j.error ? ` <span class="wiki-error">Erro: ${esc(j.error)}</span>` : ""}`;
  $("#wiki-build")?.addEventListener("click", async () => renderWikiIndex(await api("/api/wiki/index", { method: "POST" })));
}

tabHooks.wiki = async () => {
  setTimeout(() => $("#wiki-q").focus(), 0);
  renderWikiIndex(await api("/api/wiki/index").catch(() => null));
};

/* ---------------- dados ---------------- */
async function loadCaptureList() {
  const list = await api("/api/captures").catch(() => []);
  const live = state.status?.running;
  const opts = [];
  if (live) opts.push(`<option value="">● Ao vivo</option>`);
  list.forEach((c) => {
    const when = c.capturedAt ? new Date(c.capturedAt).toLocaleString("pt-BR") : "";
    const total = Object.values(c.counts || {}).reduce((a, b) => a + b, 0);
    opts.push(`<option value="${esc(c.path)}">${esc(c.character || "?")} — ${when} (${total} itens)</option>`);
  });
  if (!opts.length) opts.push(`<option value="">Nenhuma captura salva</option>`);
  $("#capture-select").innerHTML = opts.join("");
  if (!live && state.source === "" && list.length) state.source = list[0].path;
  $("#capture-select").value = state.source;
}

async function loadData() {
  const url = state.source ? `/api/capture?path=${encodeURIComponent(state.source)}` : "/api/capture";
  try {
    state.data = await api(url);
  } catch {
    if (!state.source) state.data = null;
  }
  const d = state.data;
  $("#char-line").textContent = d
    ? `${d.character || "Personagem desconhecido"} · ${d.capturedAt === "ao vivo" ? "ao vivo" : new Date(d.capturedAt).toLocaleString("pt-BR")}`
    : "Nenhuma captura carregada";
  renderHud();
  renderHighlights();
  setupFilters();
  renderTable();
  document.dispatchEvent(new Event("data-loaded"));
}

$("#capture-select").addEventListener("change", (e) => { state.source = e.target.value; loadData(); });

// Placa do personagem no topo: nível, XP, gold, AC e espaço da mochila.
const short = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(n >= 1e7 ? 0 : 1)}M` : n >= 1e4 ? `${Math.round(n / 1e3)}k` : fmt(n));
function renderHud() {
  const d = state.data, p = d?.player || {};
  $("#hud-name").textContent = d ? d.character || "Personagem desconhecido" : "Nenhum herói";
  $("#hud-level").firstChild.textContent = p.level ?? "?";
  const xp = p.expToLevel ? Math.min(100, (p.exp / p.expToLevel) * 100) : 0;
  $("#hud-xp").style.width = `${xp}%`;
  $("#hud-xp").parentElement.title = p.expToLevel ? `XP: ${fmt(p.exp)} / ${fmt(p.expToLevel)}` : "XP";
  if (!d) { $("#hud-res").innerHTML = ""; return; }
  const bag = (d.cleanup?.slots || []).find((s) => s.label === "Inventário");
  const res = [];
  if (p.gold != null) res.push(`<span class="res gold" title="Gold: ${fmt(p.gold)}"><i>G</i>${short(p.gold)}</span>`);
  if (p.coins != null) res.push(`<span class="res ac" title="AdventureCoins: ${fmt(p.coins)}"><i>AC</i>${fmt(p.coins)}</span>`);
  if (bag) {
    const full = bag.max && bag.used >= bag.max;
    res.push(`<span class="res bag ${full ? "full" : ""}" data-goto="cleanup" style="cursor:pointer"
      title="Itens no inventário (${fmt(bag.classes || 0)} classes, ${fmt(bag.ac || 0)} AC). Clique para abrir a Limpeza.">
      <i>⚔</i>${fmt(bag.used)}${bag.max ? `<small>/${fmt(bag.max)}</small>` : ""}</span>`);
  }
  $("#hud-res").innerHTML = res.join("");
}

/* ---------------- captura ---------------- */
const STEPS = [
  ["inventory", "Entre no jogo com o personagem", "O inventário e os itens da casa chegam sozinhos no login."],
  ["house", "Itens da casa", "Vêm junto com o login; não precisa abrir nada."],
  ["bank", "Banco: rode o script no Skua", "No Skua, carregue e rode o script AQWInfos_ExportarBanco.cs (fica em Documentos\\AQW Infos). O app importa sozinho. Desde o cliente 5.0 o banco vem por HTTPS e não dá para escutar."],
];

function renderCapture() {
  const st = state.status;
  if (!st) return;
  const btn = $("#capture-btn");
  btn.textContent = st.running ? "Parar e salvar" : "Iniciar captura";
  btn.className = `btn ${st.running ? "btn-red" : "btn-accent"}`;
  $("#live-dot").classList.toggle("on", st.running);

  // Fora de uma captura, a etapa do banco reflete a captura carregada na tela.
  const counts = { ...(st.counts || {}) };
  if (!st.running && state.data) counts.bank = state.data.summary.bySection.bank || 0;
  $("#steps").innerHTML = STEPS.map(([k, title, help]) => {
    const n = counts[k] || 0;
    return `<li class="${n ? "done" : ""}">
      <div class="check">${n ? "✓" : ""}</div>
      <div><b>${title}${n ? ` — ${fmt(n)} itens` : ""}</b><span>${help}</span></div></li>`;
  }).join("");

  $("#clients-line").title = st.exportsDir ? `Pasta do banco: ${st.exportsDir}` : "";
  const warn = [];
  if (st.error) warn.push(st.error);
  if (st.adminNeeded) warn.push("O Npcap está restrito a administradores: reinstale o Npcap desmarcando essa opção (ou abra o app como administrador).");
  $("#cap-warning").hidden = !warn.length;
  $("#cap-warning").innerHTML = warn.map(esc).join("<br>");

  $("#clients-line").textContent = st.clients.length ? `Detectado: ${st.clients.join(" · ")}` : "Nenhum cliente detectado";
  $("#log").innerHTML = st.events.slice().reverse().map((e) => `<li><span class="t">${e.t}</span>${esc(e.text)}</li>`).join("");
}

$("#capture-btn").addEventListener("click", async () => {
  const running = state.status?.running;
  const st = await api(running ? "/api/capture/stop" : "/api/capture/start", { method: "POST" });
  state.status = st;
  if (!running && st.running) {
    state.source = "";
    showTab("capture");
  }
  if (running && st.saved) state.source = "";
  renderCapture();
  await loadCaptureList();
  if (running) {
    const first = $("#capture-select option");
    if (first) state.source = first.value;
    $("#capture-select").value = state.source;
  }
  loadData();
});

async function poll() {
  try {
    const prevImports = state.status?.imports;
    state.status = await api("/api/status");
    renderCapture();
    if (prevImports != null && state.status.imports !== prevImports) {
      // Banco do Skua chegou: atualiza a lista e mostra a captura do personagem.
      await loadCaptureList();
      if (!state.status.running) {
        const first = $("#capture-select option");
        if (first) { state.source = first.value; $("#capture-select").value = state.source; }
      }
      loadData();
    }
    const key = JSON.stringify(state.status.counts) + state.status.character;
    if (state.status.running && state.source === "" && key !== state.lastCounts) {
      state.lastCounts = key;
      loadData();
    }
  } catch { /* servidor fechado */ }
  setTimeout(poll, 1500);
}

// ============================================================
// Fase 1: Tooltips, Legenda, Onboarding, Busca aprimorada
// ============================================================

/* ---------------- Tooltips ---------------- */
let tooltipsCache = null;

async function loadTooltips() {
  if (tooltipsCache) return tooltipsCache;
  try {
    const r = await api("/api/tooltips");
    tooltipsCache = r;
    applyTooltips();
    return r;
  } catch {
    return {};
  }
}

function applyTooltips() {
  if (!tooltipsCache) return;
  document.querySelectorAll("[data-tooltip-key]").forEach((el) => {
    const key = el.dataset.tooltipKey;
    const text = tooltipsCache[key];
    if (text) {
      el.dataset.tooltip = text;
      el.classList.add("tooltip-trigger");
      if (!el.querySelector(".tooltip-icon") && !["SELECT", "INPUT", "TEXTAREA"].includes(el.tagName)) {
        const icon = document.createElement("span");
        icon.className = "tooltip-icon";
        icon.textContent = "?";
        icon.setAttribute("aria-hidden", "true");
        el.appendChild(icon);
      }
    }
  });
}

/* ---------------- Legenda ---------------- */
let legendCache = null;

async function loadLegend() {
  if (legendCache) return legendCache;
  try {
    const r = await api("/api/legend");
    legendCache = r;
    return r;
  } catch {
    return { items: [] };
  }
}

function renderLegend(container) {
  if (!legendCache) return "";
  return legendCache.items.map((item) => `
    <span class="legend-item" title="${esc(item.desc)}">
      <span class="legend-swatch" style="background: ${item.color};"></span>
      <span class="legend-icon">${esc(item.icon)}</span>
      ${esc(item.label)}
    </span>`).join("");
}

/* ---------------- Onboarding Wizard ---------------- */
let onboardingCache = null;
let onboardingStep = 0;
let onboardingGoal = "";

async function loadOnboarding() {
  if (onboardingCache) return onboardingCache;
  try {
    const r = await api("/api/onboarding");
    onboardingCache = r;
    return r;
  } catch {
    return { steps: [] };
  }
}

function showOnboarding() {
  if (localStorage.getItem("onboardingDone") === "true") return;
  const steps = onboardingCache?.steps || [];
  if (!steps.length) return;
  onboardingStep = 0;
  renderOnboardingStep(steps[0]);
  $("#onboarding").hidden = false;
}

let onboardingTimer = null;
function renderOnboardingStep(step) {
  clearInterval(onboardingTimer);
  if (step.id === "capture") {
    // Atualiza os botões quando o inventário chegar (o jogador está no jogo, não no app)
    let last = JSON.stringify([state.status?.running, state.status?.counts?.inventory || 0]);
    onboardingTimer = setInterval(async () => {
      if ($("#onboarding").hidden) return clearInterval(onboardingTimer);
      state.status = await api("/api/status").catch(() => state.status);
      const now = JSON.stringify([state.status?.running, state.status?.counts?.inventory || 0]);
      if (now !== last) { last = now; renderOnboardingStep(step); }
    }, 2000);
  }
  const card = $("#onboarding-card");
  const progress = step.id !== "welcome" && step.id !== "done"
    ? `<div class="onboarding-progress">${onboardingCache.steps.map((s, i) => `<span class="onboarding-dot ${i < onboardingStep ? "done" : i === onboardingStep ? "active" : ""}"></span>`).join("")}</div>`
    : "";

  const actions = [];
  if (step.id === "welcome") {
    actions.push(`<button class="btn btn-accent onboarding-btn" data-ob-next>Começar configuração</button>`);
    actions.push(`<button class="btn onboarding-btn" data-ob-skip-all>Pular e fazer depois</button>`);
  } else if (step.id === "npcap") {
    actions.push(`<button class="btn onboarding-btn" data-ob-skip>Pular esta etapa</button>`);
    actions.push(`<button class="btn btn-accent onboarding-btn" data-ob-next>Continuar</button>`);
  } else if (step.id === "aqw-open") {
    actions.push(`<button class="btn onboarding-btn" data-ob-back>Voltar</button>`);
    actions.push(`<button class="btn btn-accent onboarding-btn" data-ob-next>Continuar</button>`);
  } else if (step.id === "capture") {
    actions.push(`<button class="btn onboarding-btn" data-ob-back>Voltar</button>`);
    actions.push(`<button class="btn btn-accent onboarding-btn" id="ob-start-capture" ${state.status?.running ? "hidden" : ""}>Iniciar captura</button>`);
    actions.push(`<button class="btn btn-red onboarding-btn" id="ob-stop-capture" ${!state.status?.running ? "hidden" : ""}>Parar e salvar</button>`);
    actions.push(`<button class="btn btn-accent onboarding-btn" data-ob-next ${!state.status?.counts?.inventory ? "disabled" : ""}>Próximo</button>`);
    actions.push(`<button class="btn onboarding-btn" data-ob-skip-all>Pular captura (faço depois)</button>`);
  } else if (step.id === "skua") {
    actions.push(`<button class="btn onboarding-btn" data-ob-back>Voltar</button>`);
    actions.push(`<button class="btn btn-accent onboarding-btn" data-ob-next>Continuar</button>`);
    actions.push(`<button class="btn onboarding-btn" data-ob-skip-all>Pular (faço depois)</button>`);
  } else if (step.id === "goal") {
    actions.push(`<button class="btn onboarding-btn" data-ob-back>Voltar</button>`);
    actions.push(`<button class="btn onboarding-btn" data-ob-skip>Pular objetivo (faço depois)</button>`);
    actions.push(`<button class="btn btn-accent onboarding-btn" data-ob-goal>Salvar objetivo</button>`);
  } else if (step.id === "done") {
    actions.push(`<button class="btn btn-accent onboarding-btn" data-ob-finish>Entendi, vamos lá!</button>`);
  }

  card.innerHTML = `
    <div class="onboarding-head">
      <span class="onboarding-step-num">${onboardingStep + 1}</span>
      <h2 class="onboarding-title">${esc(step.title)}</h2>
    </div>
    <div class="onboarding-body">
      ${esc(step.text).replace(/&lt;(\/?)(b|i)&gt;/g, "<$1$2>").replace(/\n/g, "<br>")}
      ${step.input === "goal" ? `
        <div style="margin-top: 16px;">
          <label class="field" style="width:100%">
            <span>Objetivo</span>
            <input type="text" id="ob-goal-input" placeholder="Ex.: Legion Revenant, Vampire Lord, Rank 10 Evil..." style="width:100%" value="${esc(onboardingGoal)}">
          </label>
        </div>` : ""}
      ${progress}
    </div>
    <div class="onboarding-foot">
      ${actions.join("")}
    </div>`;

  // Event listeners
  card.querySelectorAll("[data-ob-next]").forEach((b) => b.addEventListener("click", nextStep));
  card.querySelectorAll("[data-ob-back]").forEach((b) => b.addEventListener("click", prevStep));
  card.querySelectorAll("[data-ob-skip]").forEach((b) => b.addEventListener("click", skipStep));
  card.querySelectorAll("[data-ob-skip-all]").forEach((b) => b.addEventListener("click", skipAllOnboarding));
  card.querySelectorAll("[data-ob-finish]").forEach((b) => b.addEventListener("click", finishOnboarding));
  card.querySelectorAll("[data-ob-goal]").forEach((b) => b.addEventListener("click", saveGoal));
  const startBtn = card.querySelector("#ob-start-capture");
  if (startBtn) startBtn.addEventListener("click", startOnboardingCapture);
  const stopBtn = card.querySelector("#ob-stop-capture");
  if (stopBtn) stopBtn.addEventListener("click", stopOnboardingCapture);
  const goalInput = card.querySelector("#ob-goal-input");
  if (goalInput) goalInput.addEventListener("input", (e) => onboardingGoal = e.target.value);
}

function nextStep() {
  const steps = onboardingCache?.steps || [];
  if (onboardingStep < steps.length - 1) {
    onboardingStep++;
    renderOnboardingStep(steps[onboardingStep]);
  }
}

function prevStep() {
  if (onboardingStep > 0) {
    onboardingStep--;
    renderOnboardingStep(onboardingCache.steps[onboardingStep]);
  }
}

function skipStep() {
  nextStep();
}

function skipAllOnboarding() {
  if (confirm("Pular toda a configuração inicial?\n\nVocê poderá fazer a captura e definir objetivos depois nas abas correspondentes.")) {
    finishOnboarding();
  }
}

async function startOnboardingCapture() {
  try {
    await api("/api/onboarding/start-capture", { method: "POST" });
    state.status = await api("/api/status");
    renderOnboardingStep(onboardingCache.steps[onboardingStep]);
  } catch (e) {
    alert("Falha ao iniciar captura: " + e.message);
  }
}

async function stopOnboardingCapture() {
  try {
    await api("/api/onboarding/stop-capture", { method: "POST" });
    state.status = await api("/api/status");
    renderOnboardingStep(onboardingCache.steps[onboardingStep]);
  } catch (e) {
    alert("Falha ao parar captura: " + e.message);
  }
}

function saveGoal() {
  if (onboardingGoal.trim()) {
    localStorage.setItem("onboardingGoal", onboardingGoal.trim());
    // Aplica o objetivo no planejador
    nextStep();
  }
}

async function finishOnboarding() {
  clearInterval(onboardingTimer);
  localStorage.setItem("onboardingDone", "true");
  $("#onboarding").hidden = true;
  // Se tem objetivo salvo, cria no backend
  const goal = localStorage.getItem("onboardingGoal");
  localStorage.removeItem("onboardingGoal");
  if (goal) {
    try {
      await createGoal({ name: goal, targetItem: goal, source: "onboarding" });
      showTab("goal");
    } catch (e) {
      console.error("Erro ao criar objetivo do onboarding:", e);
      // Fallback: abre planejador
      setTimeout(() => {
        showTab("planner");
        $("#plan-q").value = goal;
        $("#plan-form").dispatchEvent(new Event("submit"));
      }, 300);
    }
  }
}

/* ---------------- Busca aprimorada (!comandos) ---------------- */
let searchCommandsCache = null;

async function loadSearchCommands() {
  if (searchCommandsCache) return searchCommandsCache;
  try {
    const r = await api("/api/search-commands");
    searchCommandsCache = r;
    return r;
  } catch {
    return { commands: [] };
  }
}

function parsePaletteQuery(q) {
  q = q.trim();
  if (!q) return { type: "normal", query: "" };
  if (q.startsWith("!")) {
    const parts = q.split(/\s+/, 2);
    const cmd = parts[0].toLowerCase();
    const rest = parts[1] || "";
    return { type: "command", cmd, query: rest };
  }
  return { type: "normal", query: q };
}

function executePaletteCommand(cmd, query) {
  if (!searchCommandsCache) return false;
  const found = searchCommandsCache.commands.find((c) =>
    c.trigger === cmd || c.aliases?.includes(cmd));
  if (!found) return false;

  if (found.action === "help") {
    showCommandHelp();
    return true;
  }
  if (!found.action.startsWith("tab:")) return false;

  if (typeof closePalette === "function") closePalette();
  const tab = found.action.slice(4);
  showTab(tab);
  if (found.needs_query && query) {
    if (tab === "planner") { $("#plan-q").value = query; runPlan(query); }
    else if (tab === "wiki") { $("#wiki-q").value = query; wikiSearch(query); }
    else if (tab === "items") {
      const f = $("#f-search");
      f.value = query;
      f.dispatchEvent(new Event("input"));
    } else if (tab === "goal" && !state.goal) openGoalCreateModal(query);
  }
  return true;
}

function showCommandHelp() {
  if (!searchCommandsCache) return;
  const html = `
    <div class="wiki-tip" style="max-height: 60vh; overflow: auto;">
      <b>Comandos rápidos (digite ! na busca Ctrl+K)</b>
      <table class="plan-list" style="margin-top: 12px; font-size: 13px;">
        <thead><tr><th>Comando</th><th>Ação</th><th>Descrição</th></tr></thead>
        <tbody>
          ${searchCommandsCache.commands.map((c) => `
            <tr>
              <td><code>${esc(c.trigger)}</code>${c.aliases ? `<br><small>${c.aliases.map(esc).join(", ")}</small>` : ""}</td>
              <td>${esc(c.label)}</td>
              <td>${esc(c.desc)}</td>
            </tr>`).join("")}
        </tbody>
      </table>
    </div>`;
  $("#palette").hidden = false;
  $("#palette-list").innerHTML = html;
}

/* ---------------- Inicialização Fase 1 ---------------- */
async function initPhase1() {
  // Carrega dados necessários
  await Promise.all([
    loadTooltips(),
    loadLegend(),
    loadOnboarding(),
    loadSearchCommands(),
  ]);

  // Injeta tooltip keys nos elementos existentes
  injectTooltipKeys();

  // Verifica onboarding
  if (localStorage.getItem("onboardingDone") !== "true") {
    setTimeout(showOnboarding, 500);
  }
}

/* Injeta data-tooltip-key nos elementos da UI */
function injectTooltipKeys() {
  // HUD
  const hudMap = [
    ["#hud-level", "hud-level"],
    ["#hud-xp", "hud-xp"],
    [".res.gold", "hud-gold"],
    [".res.ac", "hud-ac"],
    [".res.bag", "hud-bag"],
    [".res.bank", "hud-bank"],
    [".res.house", "hud-house"],
  ];
  hudMap.forEach(([sel, key]) => {
    const el = document.querySelector(sel);
    if (el) el.dataset.tooltipKey = key;
  });

  // Botões do HUD
  const hudBtnMap = [
    ["#quick-btn", "global-search"],
    ["#capture-btn", "capture-start"],
    ["#overlay-toggle", "overlay"],
  ];
  hudBtnMap.forEach(([sel, key]) => {
    const el = document.querySelector(sel);
    if (el) el.dataset.tooltipKey = key;
  });

  // Sidebar nav items
  const navMap = {
    "items": "nav-items",
    "reputation": "nav-reputation",
    "badges": "nav-badges",
    "history": "nav-history",
    "farm": "farm-elapsed",
    "goal": "plan-target",
    "planner": "plan-target",
    "dailies": "daily-freq",
    "classes": "nav-classes",
    "ultras": "nav-ultras",
    "gear": "gear-best",
    "cleanup": "cleanup-group",
    "seasonal": "seasonal-event",
    "wiki": "wiki-search",
    "capture": "capture-start",
  };
  Object.entries(navMap).forEach(([tab, key]) => {
    const el = document.querySelector(`.nav-item[data-tab="${tab}"]`);
    if (el) el.dataset.tooltipKey = key;
  });

  // Seletor de tema
  const themeSel = document.querySelector("#theme-select");
  if (themeSel) themeSel.dataset.tooltipKey = "theme-select";

  // Cards: adiciona botão de ajuda no header
  document.querySelectorAll(".card header, .card > header").forEach((header) => {
    const h3 = header.querySelector("h3");
    if (h3 && !header.querySelector(".card-help")) {
      const helpBtn = document.createElement("button");
      helpBtn.className = "card-help tooltip-trigger";
      // Tenta inferir a key pelo título do card
      const title = h3.textContent.toLowerCase();
      let key = null;
      if (title.includes("farm")) key = "farm-elapsed";
      else if (title.includes("equip")) key = "gear-slot";
      else if (title.includes("limpeza") || title.includes("descartar")) key = "cleanup-group";
      else if (title.includes("sazonal") || title.includes("evento")) key = "seasonal-event";
      else if (title.includes("conquista") || title.includes("badge")) key = "nav-badges";
      else if (title.includes("reputa")) key = "farm-rep-name";
      else if (title.includes("planejar") || title.includes("planner")) key = "plan-target";
      else if (title.includes("daily")) key = "daily-name";
      else if (title.includes("wiki")) key = "wiki-search";
      else if (title.includes("captura")) key = "capture-start";
      else if (title.includes("histórico") || title.includes("historia")) key = "nav-history";
      if (!key) return; // sem dica que combine: não põe um "?" genérico
      helpBtn.dataset.tooltipKey = key;
      helpBtn.innerHTML = `<span class="tooltip-icon">?</span>`;
      helpBtn.setAttribute("aria-label", "Ajuda sobre esta seção");
      header.appendChild(helpBtn);
    }
  });
}

/* Mostra legenda em um container */
function showLegendIn(container) {
  if (!legendCache) return "";
  container.innerHTML = `<div class="legend">${renderLegend(container)}</div>`;
}

/* ============================================================
   Fase 2: Gerenciamento de Objetivo Único
   ============================================================ */

let goalPollTimer = null;

/* Carrega objetivo do servidor */
async function loadGoal() {
  try {
    const goal = await api("/api/goal");
    state.goal = goal.active ? goal : null;
    renderGoalHUD();
    renderGoalTab();
    applyGoalFilter();
  } catch (e) {
    state.goal = null;
    renderGoalHUD();
    renderGoalTab();
  }
}

/* Renderiza HUD do objetivo no topo */
function renderGoalHUD() {
  const hud = $("#hud-goal");
  const nameEl = $("#hud-goal-name");
  const barEl = $("#hud-goal-bar");
  const pctEl = $("#hud-goal-pct");

  if (!state.goal) {
    hud.hidden = true;
    return;
  }

  const progress = calcGoalProgress(state.goal);
  nameEl.textContent = state.goal.name;
  barEl.querySelector("span").style.width = `${progress.pct}%`;
  pctEl.textContent = `${progress.pct}%`;
  hud.hidden = false;
}

/* Calcula progresso do objetivo */
function calcGoalProgress(goal) {
  const materials = goal.materials || [];
  if (!materials.length) return { pct: 0, done: 0, total: 0 };

  let totalNeed = 0, totalHave = 0;
  materials.forEach((m) => {
    const need = Number(m.need) || 1;
    const have = Math.min(Number(m.have) || 0, need);
    totalNeed += need;
    totalHave += have;
  });

  const pct = totalNeed > 0 ? Math.round((totalHave / totalNeed) * 100) : 0;
  const done = materials.filter((m) => (Number(m.have) || 0) >= (Number(m.need) || 1)).length;

  return { pct, done, total: materials.length, totalNeed, totalHave };
}

/* Renderiza aba do objetivo */
function renderGoalTab() {
  const empty = $("#goal-empty");
  const active = $("#goal-active");
  const nameEl = $("#goal-name");
  const metaEl = $("#goal-meta");
  const barEl = $("#goal-progress-bar");
  const textEl = $("#goal-progress-text");
  const statsEl = $("#goal-stats");
  const alertsEl = $("#goal-alerts");
  const materialsEl = $("#goal-materials");

  if (!state.goal) {
    empty.hidden = false;
    active.hidden = true;
    return;
  }

  empty.hidden = true;
  active.hidden = false;

  const progress = calcGoalProgress(state.goal);
  const sourceLabels = { manual: "Criado manualmente", wiki: "Importado da Wiki", aqwdb: "Importado do AQWDB", json: "Importado via JSON", onboarding: "Definido no onboarding" };

  nameEl.textContent = state.goal.name;
  metaEl.textContent = `Origem: ${sourceLabels[state.goal.source] || state.goal.source} · ${progress.done}/${progress.total} materiais completos`;

  barEl.querySelector("span").style.width = `${progress.pct}%`;
  textEl.textContent = `${progress.totalHave}/${progress.totalNeed} itens (${progress.pct}%)`;

  // Stats rápidas
  statsEl.innerHTML = `
    <div class="stat"><b>${progress.pct}%</b><span>Concluído</span></div>
    <div class="stat"><b>${progress.done}/${progress.total}</b><span>Materiais prontos</span></div>
    <div class="stat"><b>${fmt(progress.totalHave)}/${fmt(progress.totalNeed)}</b><span>Itens totais</span></div>
  `;

  // Alertas
  const alerts = [];
  if (progress.pct === 100) {
    alerts.push({ type: "success", text: "🎉 Objetivo completo! Todos os materiais foram reunidos." });
  } else {
    const nearlyDone = state.goal.materials.filter((m) => {
      const have = Number(m.have) || 0;
      const need = Number(m.need) || 1;
      return have > 0 && have < need && (have / need) >= 0.8;
    });
    if (nearlyDone.length) {
      alerts.push({ type: "info", text: `⚡ ${nearlyDone.length} material(is) quase lá (80%+): ${nearlyDone.map(m => m.name).join(", ")}` });
    }
    const notStarted = state.goal.materials.filter((m) => (Number(m.have) || 0) === 0);
    if (notStarted.length === state.goal.materials.length && state.goal.materials.length > 0) {
      alerts.push({ type: "warn", text: "📋 Nenhum material coletado ainda. Abra o Farm ao vivo para começar!" });
    }
  }
  if (alerts.length) {
    alertsEl.hidden = false;
    alertsEl.innerHTML = alerts.map((a) => `<div class="${a.type === "success" ? "up" : a.type === "warn" ? "down" : ""}">${esc(a.text)}</div>`).join("");
  } else {
    alertsEl.hidden = true;
  }

  // Materiais
  materialsEl.innerHTML = (state.goal.materials || []).map((m, i) => {
    const need = Number(m.need) || 1;
    const have = Math.min(Number(m.have) || 0, need);
    const pct = need > 0 ? Math.round((have / need) * 100) : 0;
    const done = have >= need;
    const source = m.source || "—";
    const location = m.location || "";
    return `
      <div class="goal-row ${done ? "done" : ""}" data-mi="${i}">
        <div>
          <div class="name">${esc(m.name)}</div>
          <div class="sub">${esc(location)} · ${esc(source)}</div>
        </div>
        <div class="goal-row-bar"><span style="width:${pct}%"></span></div>
        <div class="goal-row-qty ${done ? "done" : ""}">${fmt(have)}/${fmt(need)}</div>
        <div class="goal-row-source">${done ? "✓ Pronto" : `<a href="#" data-mi="${i}" class="goal-find-source">Onde conseguir</a>`}</div>
      </div>`;
  }).join("") || `<div class="none">Nenhum material definido. Edite o objetivo ou use o Planejador.</div>`;

  // Event listeners nos links "Onde conseguir"
  materialsEl.querySelectorAll(".goal-find-source").forEach((a) => {
    a.addEventListener("click", (e) => {
      e.preventDefault();
      const idx = Number(a.dataset.mi);
      const mat = state.goal.materials[idx];
      if (mat) {
        showTab("wiki");
        $("#wiki-q").value = mat.name;
        wikiSearch(mat.name, true, true);
      }
    });
  });
}

/* Aplica filtro de objetivo no Farm e Planner */
function applyGoalFilter() {
  const active = state.goalFilter && state.goal;
  // Atualiza UI do farm/planner se estiverem visíveis
  if (active) {
    // Marca itens do objetivo no farm/planner
    document.body.classList.add("goal-filter-active");
  } else {
    document.body.classList.remove("goal-filter-active");
  }
}

/* Cria novo objetivo */
async function createGoal(data) {
  try {
    const goal = await api("/api/goal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    state.goal = goal;
    renderGoalHUD();
    renderGoalTab();
    applyGoalFilter();
    showTab("goal");
    return goal;
  } catch (e) {
    alert("Erro ao criar objetivo: " + e.message);
  }
}

/* Atualiza objetivo */
async function updateGoal(data) {
  if (!state.goal) return;
  try {
    const goal = await api("/api/goal", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    state.goal = goal;
    renderGoalHUD();
    renderGoalTab();
    applyGoalFilter();
    return goal;
  } catch (e) {
    alert("Erro ao atualizar objetivo: " + e.message);
  }
}

/* Remove objetivo */
async function clearGoal() {
  try {
    await api("/api/goal", { method: "DELETE" });
    state.goal = null;
    renderGoalHUD();
    renderGoalTab();
    applyGoalFilter();
  } catch (e) {
    alert("Erro ao remover objetivo: " + e.message);
  }
}

/* Importa wishlist JSON */
async function importWishlist(jsonData) {
  try {
    const goal = await api("/api/goal/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ json: jsonData }),
    });
    state.goal = goal;
    renderGoalHUD();
    renderGoalTab();
    applyGoalFilter();
    showTab("goal");
    return goal;
  } catch (e) {
    alert("Erro ao importar: " + e.message);
  }
}

/* "Nome | quantidade" por linha -> materiais */
function parseMaterials(text) {
  return (text || "").split("\n").map((line) => {
    const parts = line.split("|").map((s) => s.trim());
    return { name: parts[0], need: parseInt(parts[1], 10) || 1, source: "manual" };
  }).filter((m) => m.name);
}

/* Lista de wishlist (JSON) -> materiais */
function wishlistMaterials(json) {
  const items = Array.isArray(json) ? json : (json?.items || json?.goals || []);
  return items.map((it) => (typeof it === "string" ? { name: it } : { name: it?.name || it?.item, need: it?.need || it?.qty }))
    .filter((m) => m.name).map((m) => ({ name: String(m.name).trim(), need: parseInt(m.need, 10) || 1, source: "wishlist" }));
}

/* Abre modal de criar objetivo */
function openGoalCreateModal(prefill = "") {
  if (typeof prefill !== "string") prefill = "";
  const html = `
    <div class="wiki-tip" style="max-height: 70vh; overflow: auto;">
      <b>Criar novo objetivo</b>
      <form id="goal-create-form" style="margin-top: 16px; display: grid; gap: 12px;">
        <label class="field" style="width:100%">
          <span>Nome do objetivo</span>
          <input type="text" name="name" value="${esc(prefill)}" placeholder="Ex.: Legion Revenant, Vampire Lord, Rank 10 Evil" required style="width:100%">
        </label>
        <label class="field" style="width:100%">
          <span>Item alvo (opcional)</span>
          <input type="text" name="targetItem" placeholder="Nome exato do item na wiki" style="width:100%">
        </label>
        <label class="field" style="width:100%">
          <span>Materiais (um por linha: nome | quantidade)</span>
          <textarea name="materials" rows="6" placeholder="Gold Voucher | 28
Void Crystal | 50
Diamond of Nulgath | 1" style="width:100%;font-family:monospace;font-size:12px"></textarea>
        </label>
        <div style="display:flex;gap:8px;justify-content:flex-end">
          <button type="button" class="btn" data-close-modal>Cancelar</button>
          <button type="submit" class="btn btn-accent">Criar objetivo</button>
        </div>
      </form>
    </div>`;
  openModal(html);

  $("#goal-create-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const name = fd.get("name").trim();
    const targetItem = fd.get("targetItem").trim();
    const materialsText = fd.get("materials").trim();
    const materials = parseMaterials(materialsText);

    closeModal();
    createGoal({ name, targetItem, materials, source: "manual" });
  });
}

/* Abre modal de importar JSON */
function openGoalImportModal() {
  const html = `
    <div class="wiki-tip" style="max-height: 70vh; overflow: auto;">
      <b>Importar wishlist (JSON)</b>
      <p class="muted small">Formatos aceitos:</p>
      <ul class="muted small" style="margin: 8px 0 12px 20px;">
        <li><code>{"items": ["Item A", "Item B"]}</code></li>
        <li><code>{"items": [{"name": "Item A", "need": 10}, {"name": "Item B"}]}</code></li>
        <li><code>["Item A", "Item B"]</code> (array simples)</li>
      </ul>
      <textarea id="goal-import-json-modal" placeholder='Cole o JSON aqui...' rows="8" style="width:100%;font-family:monospace;font-size:12px"></textarea>
      <div style="margin-top:12px;display:flex;gap:8px;justify-content:flex-end">
        <button type="button" class="btn" data-close-modal>Cancelar</button>
        <button type="button" class="btn btn-accent" id="goal-import-apply-modal">Importar</button>
      </div>
    </div>`;
  openModal(html);

  $("#goal-import-apply-modal").addEventListener("click", () => {
    const text = $("#goal-import-json-modal").value.trim();
    if (!text) return alert("Cole o JSON primeiro");
    try {
      const json = JSON.parse(text);
      closeModal();
      importWishlist(json);
    } catch (e) {
      alert("JSON inválido: " + e.message);
    }
  });
}

/* Abre modal de editar objetivo */
function openGoalEditModal() {
  if (!state.goal) return;
  const goal = state.goal;
  const materialsText = (goal.materials || []).map((m) => `${m.name} | ${m.need}`).join("\n");

  const html = `
    <div class="wiki-tip" style="max-height: 70vh; overflow: auto;">
      <b>Editar objetivo: ${esc(goal.name)}</b>
      <form id="goal-edit-form" style="margin-top: 16px; display: grid; gap: 12px;">
        <label class="field" style="width:100%">
          <span>Nome do objetivo</span>
          <input type="text" name="name" value="${esc(goal.name)}" required style="width:100%">
        </label>
        <label class="field" style="width:100%">
          <span>Item alvo</span>
          <input type="text" name="targetItem" value="${esc(goal.targetItem || "")}" style="width:100%">
        </label>
        <label class="field" style="width:100%">
          <span>Materiais (um por linha: nome | quantidade)</span>
          <textarea name="materials" rows="6" style="width:100%;font-family:monospace;font-size:12px">${esc(materialsText)}</textarea>
        </label>
        <label class="toggle" style="margin-top:4px">
          <input type="checkbox" name="pinned" ${goal.pinned ? "checked" : ""}> Fixado no HUD
        </label>
        <div style="display:flex;gap:8px;justify-content:flex-end">
          <button type="button" class="btn" data-close-modal>Cancelar</button>
          <button type="submit" class="btn btn-accent">Salvar</button>
        </div>
      </form>
    </div>`;
  openModal(html);

  $("#goal-edit-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const name = fd.get("name").trim();
    const targetItem = fd.get("targetItem").trim();
    const materialsText = fd.get("materials").trim();
    const pinned = fd.get("pinned") === "on";
    const old = new Map((goal.materials || []).map((m) => [m.name.toLowerCase(), m]));
    const materials = parseMaterials(materialsText).map((m) => ({ ...old.get(m.name.toLowerCase()), ...m,
      source: old.get(m.name.toLowerCase())?.source || m.source }));

    closeModal();
    updateGoal({ name, targetItem, materials, pinned });
  });
}

/* Modal genérico: um por vez, Esc ou clique fora fecha */
let closeModal = () => {};
function openModal(html) {
  closeModal();
  const wrap = document.createElement("div");
  wrap.className = "modal-wrap";
  wrap.innerHTML = `<div class="palette-box modal-box" role="dialog" aria-modal="true">${html}</div>`;
  document.body.appendChild(wrap);
  const onKey = (e) => { if (e.key === "Escape") closeModal(); };
  closeModal = () => {
    wrap.remove();
    document.removeEventListener("keydown", onKey);
    closeModal = () => {};
  };
  wrap.addEventListener("click", (e) => { if (e.target === wrap) closeModal(); });
  wrap.querySelectorAll("[data-close-modal]").forEach((b) => b.addEventListener("click", () => closeModal()));
  document.addEventListener("keydown", onKey);
  setTimeout(() => wrap.querySelector("input, textarea")?.focus(), 0);
  return wrap;
}

/* Inicialização da aba Goal */
tabHooks.goal = () => renderGoalTab();

/* Inicialização dos botões do goal (depois do DOM pronto) */
function initGoalButtons() {
  // Botões do estado vazio
  $("#goal-create-btn")?.addEventListener("click", openGoalCreateModal);
  $("#goal-import-btn")?.addEventListener("click", openGoalImportModal);

  // Botões do objetivo ativo
  $("#goal-edit-btn")?.addEventListener("click", openGoalEditModal);
  $("#goal-clear-btn")?.addEventListener("click", () => { if (confirm("Remover objetivo ativo?")) clearGoal(); });
  $("#goal-export")?.addEventListener("click", () => {
    if (!state.goal) return;
    const json = JSON.stringify({ items: state.goal.materials.map(m => ({ name: m.name, need: m.need })) }, null, 2);
    navigator.clipboard.writeText(json).then(() => alert("JSON copiado para a área de transferência!"),
      () => alert("Não consegui copiar. JSON:\n\n" + json));
  });
  $("#hud-goal-clear")?.addEventListener("click", () => { if (confirm("Remover objetivo ativo?")) clearGoal(); });

  // Import section inline
  // Ir para Farm/Planejador/Limpeza: os botões usam data-goto
  $("#goal-import-more")?.addEventListener("click", () => {
    $("#goal-import-section").hidden = false;
    $("#goal-import-json").focus();
  });
  $("#goal-import-apply")?.addEventListener("click", async () => {
    const text = $("#goal-import-json").value.trim();
    if (!text) return alert("Cole o JSON primeiro");
    let extra;
    try { extra = wishlistMaterials(JSON.parse(text)); } catch (e) { return alert("JSON inválido: " + e.message); }
    if (!extra.length) return alert("Nenhum item encontrado no JSON");
    const merged = new Map((state.goal?.materials || []).map((m) => [m.name.toLowerCase(), { ...m }]));
    extra.forEach((m) => {
      const cur = merged.get(m.name.toLowerCase());
      if (cur) cur.need = Math.max(Number(cur.need) || 1, m.need);
      else merged.set(m.name.toLowerCase(), m);
    });
    if (await updateGoal({ materials: [...merged.values()] })) {
      $("#goal-import-json").value = "";
      $("#goal-import-section").hidden = true;
    }
  });
  $("#goal-import-cancel")?.addEventListener("click", () => { $("#goal-import-json").value = ""; $("#goal-import-section").hidden = true; });
}

/* Inicialização Fase 2 */
async function initPhase2() {
  await loadGoal();
  initGoalButtons();

  // Poll do objetivo a cada 5s (para pegar mudanças de outros clientes)
  goalPollTimer = setInterval(() => { if (!document.hidden) loadGoal(); }, 15000);
}

/* ============================================================
   Fase 3: Overlay In-Game
   ============================================================ */

let overlayPollTimer = null;

/* Carrega config do overlay */
async function loadOverlayConfig() {
  try {
    const cfg = await api("/api/overlay/config");
    applyOverlayConfig(cfg);
    return cfg;
  } catch (e) {
    console.warn("Overlay config failed:", e);
    return null;
  }
}

function applyOverlayConfig(cfg) {
  if (!cfg) return;
  const els = {
    enabled: $("#ov-enabled"),
    showFarm: $("#ov-show-farm"),
    showGoal: $("#ov-show-goal"),
    showProgress: $("#ov-show-progress"),
    showQuests: $("#ov-show-quests"),
    showCombat: $("#ov-show-combat"),
    alertSound: $("#ov-alert-sound"),
    opacity: $("#ov-opacity"),
    width: $("#ov-width"),
    clickthrough: $("#ov-clickthrough"),
  };
  if (els.enabled) els.enabled.checked = !!cfg.enabled;
  $("#overlay-toggle")?.classList.toggle("on", !!cfg.enabled);
  if (els.showFarm) els.showFarm.checked = cfg.show_farm !== false;
  if (els.showGoal) els.showGoal.checked = cfg.show_goal !== false;
  if (els.showProgress) els.showProgress.checked = cfg.show_progress !== false;
  if (els.showQuests) els.showQuests.checked = cfg.show_quests !== false;
  if (els.showCombat) els.showCombat.checked = cfg.show_combat !== false;
  if (els.alertSound) els.alertSound.checked = cfg.alert_sound !== false;
  if (els.opacity) els.opacity.value = cfg.opacity ?? 0.9;
  if (els.width) els.width.value = cfg.width ?? 320;
  if (els.clickthrough) els.clickthrough.checked = cfg.click_through !== false;
}

/* Salva config do overlay */
async function saveOverlayConfig(partial) {
  try {
    await api("/api/overlay/config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(partial),
    });
  } catch (e) {
    console.warn("Save overlay config failed:", e);
  }
}

/* Liga/desliga o overlay. O app desktop olha a config a cada 2s e mostra/esconde a janela. */
async function setOverlay(enabled) {
  const box = $("#ov-enabled");
  if (box) box.checked = enabled;
  $("#overlay-toggle")?.classList.toggle("on", enabled);
  await saveOverlayConfig({ enabled });
}
const toggleOverlay = () => setOverlay(!$("#ov-enabled")?.checked);

/* Testa overlay (abre por 5s) */
async function testOverlay() {
  await setOverlay(true);
  setTimeout(() => setOverlay(false), 5000);
}

/* Inicializa controles do overlay */
function initOverlayControls() {
  const els = {
    enabled: $("#ov-enabled"),
    showFarm: $("#ov-show-farm"),
    showGoal: $("#ov-show-goal"),
    showProgress: $("#ov-show-progress"),
    showQuests: $("#ov-show-quests"),
    showCombat: $("#ov-show-combat"),
    alertSound: $("#ov-alert-sound"),
    opacity: $("#ov-opacity"),
    width: $("#ov-width"),
    clickthrough: $("#ov-clickthrough"),
    test: $("#ov-test"),
  };

  if (!els.enabled) return; // não estamos na aba captura

  // Checkboxes
  ["enabled", "showFarm", "showGoal", "showProgress", "showQuests", "showCombat", "alertSound", "clickthrough"].forEach(key => {
    const el = els[key];
    if (el) el.addEventListener("change", async () => {
      const map = {
        enabled: "enabled",
        showFarm: "show_farm",
        showGoal: "show_goal",
        showProgress: "show_progress",
        showQuests: "show_quests",
        showCombat: "show_combat",
        alertSound: "alert_sound",
        clickthrough: "click_through",
      };
      if (key === "enabled") {
        setOverlay(el.checked);
      } else {
        await saveOverlayConfig({ [map[key]]: el.checked });
      }
    });
  });

  // Ranges
  ["opacity", "width"].forEach(key => {
    const el = els[key];
    if (el) {
      let debounce = null;
      el.addEventListener("input", () => {
        clearTimeout(debounce);
        debounce = setTimeout(async () => {
          const map = { opacity: "opacity", width: "width" };
          await saveOverlayConfig({ [map[key]]: key === "opacity" ? parseFloat(el.value) : parseInt(el.value) });
        }, 300);
      });
    }
  });

  // Test button
  if (els.test) els.test.addEventListener("click", testOverlay);
  $("#overlay-toggle")?.addEventListener("click", toggleOverlay);

  // Atalho Alt+O
  document.addEventListener("keydown", (e) => {
    if (e.altKey && e.key.toLowerCase() === "o") {
      e.preventDefault();
      toggleOverlay();
    }
  });
}

/* Inicialização Fase 3 */
async function initPhase3() {
  await loadOverlayConfig();
  initOverlayControls();
}

/* ============================================================
   Fase 4: Alertas + Resumo Diário
   Fase 5: Qualidade de Vida
   ============================================================ */

/* --- Resumo Diário --- */
let dailySummaryPollTimer = null;

async function loadDailySummary() {
  try {
    const data = await api("/api/daily-summary");
    renderDailySummary(data.today);
    return data;
  } catch (e) {
    console.warn("Daily summary failed:", e);
    return null;
  }
}

function renderDailySummary(today) {
  const container = $("#daily-summary-container");
  if (!container) return;
  
  if (!today || !today.sessions?.length) {
    container.innerHTML = `<div class="none">Nenhuma sessão de farm hoje ainda.</div>`;
    return;
  }

  const totalTime = today.sessions.reduce((a, s) => a + (s.elapsed || 0), 0);
  const avgGoldHr = today.sessions.length ? Math.round(today.sessions.reduce((a, s) => a + (s.goldPerHour || 0), 0) / today.sessions.length) : 0;
  const avgExpHr = today.sessions.length ? Math.round(today.sessions.reduce((a, s) => a + (s.expPerHour || 0), 0) / today.sessions.length) : 0;
  const drops = today.total_drops ?? today.sessions.reduce((a, s) => a + (Number(s.drops) || 0), 0);

  container.innerHTML = `
    <div class="stats" style="margin-bottom:12px">
      <div class="stat"><b>${today.sessions.length}</b><span>Sessões</span></div>
      <div class="stat"><b>${Math.round(totalTime/60)} min</b><span>Tempo total</span></div>
      <div class="stat"><b>${fmt(today.total_kills)}</b><span>Kills</span></div>
      <div class="stat"><b>${fmt(today.total_gold)}</b><span>Gold (${fmt(avgGoldHr)}/hr médio)</span></div>
      <div class="stat"><b>${fmt(today.total_exp)}</b><span>XP (${fmt(avgExpHr)}/hr médio)</span></div>
      <div class="stat"><b>${fmt(today.total_cp)}</b><span>CP</span></div>
      <div class="stat"><b>${fmt(today.total_rep)}</b><span>Rep</span></div>
      <div class="stat"><b>${today.quests_done}</b><span>Quests</span></div>
      <div class="stat"><b>${fmt(drops)}</b><span>Drops</span></div>
    </div>
    ${today.goal_progress?.length ? `
      <div class="goal-mini" style="margin-bottom:12px">
        <div class="goal-mini-name">${esc(today.goal_progress[0].name)}</div>
        <div class="goal-mini-bar"><span style="width:${today.goal_progress[0].pct}%"></span></div>
        <div class="goal-mini-pct">${today.goal_progress[0].pct}% (${today.goal_progress[0].done}/${today.goal_progress[0].total} mats)</div>
      </div>` : ""}
    <div style="display:flex;gap:8px;flex-wrap:wrap">
      <button class="btn btn-sm" id="ds-report">Ver relatório completo</button>
      <button class="btn btn-sm" id="ds-export">Exportar histórico (CSV)</button>
    </div>
  `;

  $("#ds-report")?.addEventListener("click", async () => {
    try {
      const r = await api("/api/daily-summary/report");
      openModal(`<div class="wiki-tip"><pre style="white-space:pre-wrap;margin:0">${esc(r.report)}</pre>
        <div style="margin-top:12px;text-align:right"><button class="btn" data-close-modal>Fechar</button></div></div>`);
    } catch (e) { alert("Falha: " + e.message); }
  });
  $("#ds-export")?.addEventListener("click", () => {
    window.open("/api/export/farm-csv", "_blank");
  });
}

/* --- Export CSV --- */
function initExportButtons() {
  // Botões de export nas abas relevantes
  const goalExport = $("#goal-export-csv");
  if (goalExport) goalExport.addEventListener("click", () => window.open("/api/export/goal-csv", "_blank"));
}

/* --- Cleanup Simulator --- */
async function runCleanupSimulation(scope = "discard") {
  const btn = $("#cleanup-simulate-btn");
  const out = $("#cleanup-sim-result");
  if (!btn || !out) return;
  
  btn.disabled = true;
  btn.textContent = "Simulando...";
  out.innerHTML = "";
  
  try {
    const path = state.source || "";
    let result;
    for (;;) {
      result = await api("/api/cleanup/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: path || null, scope }),
      });
      if (!result.running) break;
      btn.textContent = result.total ? `Conferindo na wiki... ${result.n}/${result.total}` : "Conferindo na wiki...";
      await new Promise((r) => setTimeout(r, 1500));
    }
    renderCleanupSimulation(result);
  } catch (e) {
    out.innerHTML = `<div class="warning">Erro: ${esc(e.message)}</div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = "Simular limpeza";
  }
}

function renderCleanupSimulation(result) {
  const out = $("#cleanup-sim-result");
  if (!out) return;
  
  const g = result.groups;
  out.innerHTML = `
    <div class="stats" style="margin-bottom:12px">
      <div class="stat"><b>${result.total_items}</b><span>Itens analisados</span></div>
      <div class="stat up"><b>${g["Pode descartar"]}</b><span>Podem descartar</span></div>
      <div class="stat"><b>${g["Pensar duas vezes"]}</b><span>Pensar 2x</span></div>
      <div class="stat"><b>${g["Só volta no evento"]}</b><span>Sazonal</span></div>
      <div class="stat down"><b>${g["Não descarte (Rare)"]}</b><span>Rare</span></div>
      <div class="stat"><b>${g["Conferir antes"]}</b><span>Conferir</span></div>
    </div>
    <div class="dc-bank" style="margin-bottom:12px">
      <b>Espaço liberado: ${result.simulated_freed_slots} espaço(s)</b> (de ${result.total_slots_analyzed} itens conferidos${result.slots?.max ? ` · ocupados agora ${result.slots.used}/${result.slots.max}` : ""})
    </div>
    <details open>
      <summary><b>Itens que podem ser descartados (${result.details.can_discard.length})</b></summary>
      <div class="list">${result.details.can_discard.map(r => `<div class="row"><div class="name">${esc(r.name)}</div><div class="right">x${fmt(r.qty)}</div></div>`).join("") || "<div class='none'>Nenhum</div>"}</div>
    </details>
    <details>
      <summary><b>Pensar duas vezes (${result.details.think_twice.length})</b></summary>
      <div class="list">${result.details.think_twice.map(r => `<div class="row"><div class="name">${esc(r.name)}</div><div class="sub muted">${esc(r.reason)}</div></div>`).join("") || "<div class='none'>Nenhum</div>"}</div>
    </details>
  `;
}

function initCleanupSimulator() {
  const btn = $("#cleanup-simulate-btn");
  const scopeSel = $("#cleanup-sim-scope");
  if (btn) btn.addEventListener("click", () => runCleanupSimulation(scopeSel?.value || "discard"));
}

/* --- Seasonal Calendar --- */
async function loadSeasonalCalendar() {
  const container = $("#seasonal-calendar");
  if (!container) return;
  
  container.innerHTML = `<div class="wiki-loading">Carregando calendário...</div>`;
  
  try {
    const data = await api("/api/seasonal/calendar");
    if (!data.loaded) {
      container.innerHTML = `<div class="none">${data.running ? "Lendo os eventos na wiki..." : "Carregue a lista de eventos acima para ver o calendário."}</div>`;
      if (data.running && $("#tab-seasonal")?.classList.contains("active")) setTimeout(loadSeasonalCalendar, 3000);
      return;
    }
    renderSeasonalCalendar(data.calendar);
  } catch (e) {
    container.innerHTML = `<div class="warning">Erro: ${esc(e.message)}</div>`;
  }
}

function renderSeasonalCalendar(calendar) {
  const container = $("#seasonal-calendar");
  if (!container) return;
  
  container.innerHTML = calendar.map(m => `
    <article class="card" style="margin-bottom:12px">
      <header style="display:flex;justify-content:space-between;align-items:center">
        <h3>${esc(m.label)}${m.is_current ? ' <span class="tag" style="background:var(--accent);color:var(--accent-ink);font-size:10px">Atual</span>' : ''}</h3>
        <span class="muted small">${m.events.length} evento(s)</span>
      </header>
      <div class="list">
        ${m.events.length ? m.events.map(ev => `
          <div class="row">
            <div class="name">${esc(ev.name)}</div>
            <div class="right">
              <span class="tag ${ev.confidence === 'high' ? 'green' : 'orange'}">${ev.confidence === 'high' ? 'Provável' : 'Possível'}</span>
              ${ev.date ? `<small class="muted">${esc(ev.date)}</small>` : ''}
            </div>
          </div>`).join("") : `<div class="none">Nenhum evento previsto para este mês</div>`}
      </div>
    </article>
  `).join("");
}

/* --- Wiki History --- */
async function loadWikiHistory() {
  const container = $("#wiki-history");
  if (!container) return;
  
  try {
    const data = await api("/api/wiki/history");
    renderWikiHistory(data.history);
  } catch (e) {
    container.innerHTML = `<div class="warning">Erro: ${esc(e.message)}</div>`;
  }
}

function renderWikiHistory(history) {
  const container = $("#wiki-history");
  if (!container) return;
  
  if (!history.length) {
    container.innerHTML = `<div class="none">Nenhuma página visitada ainda.</div>`;
    return;
  }
  
  container.innerHTML = history.slice(0, 50).map(h => `
    <button class="wres" data-slug="${esc(h.slug)}">
      <span class="kind">Histórico</span>
      <b>${esc(h.title)}</b>
      <small>${new Date(h.time).toLocaleString('pt-BR')}</small>
    </button>
  `).join("");
  
  container.querySelectorAll(".wres").forEach(btn => {
    btn.addEventListener("click", () => {
      showTab("wiki");
      openWikiPage(btn.dataset.slug);
    });
  });
}

function addWikiHistory(slug, title) {
  fetch("/api/wiki/history", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ slug, title }),
  }).catch(() => {});
}

/* --- Shortcuts Help (F1) --- */
function showShortcutsHelp() {
  const html = `
    <div class="wiki-tip" style="max-height:70vh;overflow:auto">
      <b>Atalhos de Teclado</b>
      <table class="plan-list" style="margin-top:12px;font-size:13px">
        <thead><tr><th>Tecla(s)</th><th>Ação</th></tr></thead>
        <tbody>
          ${SHORTCUTS_DATA.map(s => `<tr><td><kbd>${esc(s.keys)}</kbd></td><td>${esc(s.action)}</td></tr>`).join("")}
        </tbody>
      </table>
    </div>
  `;
  openModal(html);
}

let SHORTCUTS_DATA = [];

async function loadShortcuts() {
  try {
    const data = await api("/api/shortcuts");
    SHORTCUTS_DATA = data.shortcuts;
  } catch (e) {
    console.warn("Shortcuts failed:", e);
  }
}

document.addEventListener("keydown", (e) => {
  if (e.key === "F1") {
    e.preventDefault();
    showShortcutsHelp();
  }
});

/* --- Auto-update Check --- */
// manual=true: botão "Procurar atualização" (mostra o resultado mesmo sem versão nova e ignora o "pular").
async function checkForUpdates(manual = false) {
  try {
    const data = await api(`/api/update/check${manual ? "?force=true" : ""}`);
    const skipped = (() => { try { return localStorage.getItem("skipVersion"); } catch { return null; } })();
    if (data.has_update && (manual || skipped !== data.latest)) {
      const size = data.installer?.size ? ` (${(data.installer.size / 1048576).toFixed(0)} MB)` : "";
      const html = `
        <div class="wiki-tip" style="max-height:70vh;overflow:auto">
          <b>Atualização disponível</b>
          <p>Versão atual: <b>${esc(data.current)}</b> → nova: <b>${esc(data.latest)}</b></p>
          <pre class="update-notes">${esc(data.notes)}</pre>
          <p class="muted small">O instalador novo instala por cima: suas capturas, dailies e objetivo ficam em Documentos e não são apagados.</p>
          <div style="margin-top:12px;display:flex;gap:8px;flex-wrap:wrap">
            ${data.installer?.url ? `<button class="btn btn-accent" id="update-dl">Baixar instalador${size}</button>` : ""}
            <button class="btn" id="update-open">Ver no GitHub</button>
            <button class="btn" id="update-skip">Pular esta versão</button>
            <button class="btn" data-close-modal>Depois</button>
          </div>
        </div>
      `;
      const box = openModal(html);
      const open = (url) => api("/api/open-url", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }) })
        .catch(() => window.open(url, "_blank"));
      box.querySelector("#update-dl")?.addEventListener("click", () => { open(data.installer.url); closeModal(); });
      box.querySelector("#update-open")?.addEventListener("click", () => open(data.url));
      box.querySelector("#update-skip")?.addEventListener("click", () => {
        try { localStorage.setItem("skipVersion", data.latest); } catch { /* sem storage */ }
        closeModal();
      });
    }
    return data;
  } catch (e) {
    console.warn("Update check failed:", e);
    return null;
  }
}

/* Inicialização Fase 4+5 */
async function initPhase45() {
  await loadDailySummary();
  // Poll resumo diário a cada 30s
  dailySummaryPollTimer = setInterval(loadDailySummary, 30000);
  
  initExportButtons();
  initCleanupSimulator();
  
  // Carrega sazonais original (features.js) + calendário novo
  tabHooks.seasonal = async () => {
    // Chama o renderSeasonal original do features.js
    if (typeof renderSeasonal === "function") {
      await renderSeasonal();
    }
    // Também carrega o calendário de 12 meses (Phase 5)
    await loadSeasonalCalendar();
  };
  
  // Carrega histórico wiki se aba aberta
  tabHooks.wiki = async () => {
    await loadWikiHistory();
    // Hook original da wiki
    setTimeout(() => $("#wiki-q").focus(), 0);
    renderWikiIndex(await api("/api/wiki/index").catch(() => null));
  };
  
  await loadShortcuts();
  
  // Verifica atualização na inicialização (uma vez por sessão)
  if (!sessionStorage.getItem("updateChecked")) {
    sessionStorage.setItem("updateChecked", "true");
    setTimeout(checkForUpdates, 5000);
  }
}

/* ============================================================
   Guia de classes: o que usar para cada tarefa com o que você tem
   ============================================================ */
const cg = { data: null, seq: 0 };
const ENH_TIP = {
  Lucky: "Crítico e sorte: serve bem para quase toda classe",
  Wizard: "Magia e intelecto: classes que batem com magia",
  Fighter: "Força e dano físico",
  Thief: "Crítico e esquiva",
  Hybrid: "Metade força, metade magia",
  Healer: "Cura e mana",
  Spellbreaker: "Mana e resistência",
  Armsman: "Defesa física",
};

async function loadClassGuide() {
  const seq = ++cg.seq;
  $("#cg-best").innerHTML = `<div class="none">Carregando...</div>`;
  try {
    const url = state.source ? `/api/classes?path=${encodeURIComponent(state.source)}` : "/api/classes";
    const data = await api(url);
    if (seq !== cg.seq) return;
    cg.data = data;
    renderClassGuide();
  } catch (e) {
    if (seq !== cg.seq) return;
    cg.data = null;
    $("#cg-stats").innerHTML = "";
    $("#cg-alerts").innerHTML = "";
    $("#cg-list").innerHTML = $("#cg-path").innerHTML = "";
    $("#cg-best").innerHTML = `<div class="none">${e.message === "404"
      ? "Sem captura: inicie a captura e entre no personagem (as classes chegam no login) ou escolha uma captura salva."
      : `Não consegui montar o guia (${esc(e.message)}).`}</div>`;
  }
}

const cgPlan = (name) => `<button class="btn btn-sm" data-cg-plan="${esc(name)}">Como conseguir</button>`;
const cgRank = (c) => (c.maxed ? `<span class="tag equip">Rank 10</span>`
  : `<span class="tag">Rank ${c.rank}</span>`);

function cgEnhStatus(c) {
  if (c.noEnh) return `<span class="tag" style="color:var(--red)" title="Sem enhancement: a classe fica bem mais fraca">Sem enhancement</span>`;
  const rec = c.recommended?.length ? c.recommended.join(" ou ") : null;
  const lvl = c.enhLevel ? ` ${c.enhLevel}` : "";
  const base = `<span class="tag" title="${esc(ENH_TIP[c.enh] || "")}">${esc(c.enh)}${lvl}</span>`;
  if (c.enhOutdated) return `${base} <span class="tag" style="color:var(--orange)" title="O enhancement está abaixo do seu level">Nível baixo</span>`;
  if (c.enhMatch === "ok") return `${base} <span class="tag" style="color:var(--green)">✓ recomendado</span>`;
  if (c.enhMatch === "lucky") return `${base} <span class="tag" title="Lucky funciona bem; o jogo sugere ${esc(rec)}">jogo sugere ${esc(rec)}</span>`;
  if (c.enhMatch === "other") return `${base} <span class="tag" style="color:var(--orange)" title="O jogo sugere ${esc(rec)} para esta classe">jogo sugere ${esc(rec)}</span>`;
  return base;
}

const cgTodo = (c) => !c.maxed || c.noEnh || c.enhOutdated || c.enhMatch === "other";

function renderClassGuide() {
  const d = cg.data;
  if (!d) return;
  const s = d.summary;
  if (!s.total) {
    $("#cg-stats").innerHTML = $("#cg-alerts").innerHTML = $("#cg-list").innerHTML = $("#cg-path").innerHTML = "";
    $("#cg-best").innerHTML = `<div class="none">Esta captura não tem classes (o inventário só chega no login). Escolha outra captura no topo ou faça relog com a captura ligada.</div>`;
    return;
  }
  $("#cg-stats").innerHTML = `
    <div class="stat"><b>${s.total}</b><span>Classes suas</span></div>
    <div class="stat"><b>${s.maxed}</b><span>No Rank 10</span></div>
    <div class="stat"><b>${s.noEnh}</b><span>Sem enhancement</span></div>
    <div class="stat"><b>${s.outdated}</b><span>Enhancement abaixo do level ${d.level}</span></div>`;

  const alerts = [];
  if (d.gearOutdated.length) {
    alerts.push(`Equipamento com enhancement abaixo do seu level ${d.level}: ${d.gearOutdated
      .map((g) => `<b>${esc(g.name)}</b> (${esc(g.enh || "?")} ${g.enhLevel})`).join(", ")}. Reenhanciar dá mais dano e defesa.`);
  }
  const eq = d.classes.find((c) => c.equipped);
  if (eq && (eq.noEnh || eq.enhOutdated)) {
    alerts.push(`A classe equipada (<b>${esc(eq.name)}</b>) está ${eq.noEnh ? "sem enhancement" : `com enhancement nível ${eq.enhLevel}`}.`);
  }
  $("#cg-alerts").innerHTML = alerts.length ? `<div class="warning" style="margin-bottom:16px">${alerts.map((a) => `<div>${a}</div>`).join("")}</div>` : "";

  $("#cg-best").innerHTML = Object.entries(d.best).map(([role, b]) => `
    <div class="cg-role">
      <div class="cg-role-head"><b>${esc(b.label)}</b><small>${esc(b.desc)}</small></div>
      ${b.use.length ? b.use.map((c, i) => `
        <div class="row cg-pick${i === 0 ? " first" : ""}" data-cg-class="${esc(c.name)}">
          <div style="min-width:0"><div class="name">${i === 0 ? "★ " : ""}${esc(c.name)}</div>
            <div class="sub">${c.maxed ? "Rank 10" : `Rank ${c.rank}`}${c.enh ? ` · ${esc(c.enh)}` : " · sem enhancement"}</div></div>
        </div>`).join("") : `<div class="none">Nenhuma classe sua da lista para isso.</div>`}
      ${b.next.length ? `<div class="cg-next"><small class="muted">${b.use.length ? "Também vale ter:" : "Para isso, vale conseguir:"}</small>
        ${b.next.map((n) => `<div class="cg-next-row" title="${esc(n.note)}"><span>${esc(n.name)}</span>${cgPlan(n.name)}</div>`).join("")}</div>` : ""}
    </div>`).join("");

  renderClassList();

  $("#cg-path").innerHTML = d.path.map((step, i) => `
    <div class="cg-step">
      <div class="cg-step-head"><span class="cg-step-num">${i + 1}</span>
        <div><b>${esc(step.title)}</b> <small class="muted">${step.done}/${step.classes.length}</small><div class="muted small">${esc(step.desc)}</div></div></div>
      <div class="cg-step-list">${step.classes.map((c) => c.owned
        ? `<span class="tag equip" title="Você tem (rank ${c.rank})">✓ ${esc(c.name)}${c.rank < 10 ? ` · R${c.rank}` : ""}</span>`
        : `<button class="tag cg-missing" data-cg-plan="${esc(c.name)}" title="Ver como conseguir">${esc(c.name)}</button>`).join("")}</div>
    </div>`).join("");
}

function renderClassList() {
  const d = cg.data;
  if (!d) return;
  const q = fold($("#cg-q").value.trim());
  const onlyGuide = $("#cg-only-guide").checked, onlyTodo = $("#cg-only-todo").checked;
  const rows = d.classes.filter((c) => (!q || fold(c.name).includes(q)) && (!onlyGuide || c.inGuide) && (!onlyTodo || cgTodo(c)));
  $("#cg-list").innerHTML = rows.map((c) => `
    <div class="row cg-row" data-cg-class="${esc(c.name)}">
      <div style="min-width:0">
        <div class="name">${c.equipped ? `<span class="tag equip">Equipada</span> ` : ""}${esc(c.name)}</div>
        <div class="sub">${c.roles.map((r) => esc(d.roles[r]?.label || r)).join(" · ") || "—"}${c.note ? ` · ${esc(c.note)}` : ""}</div>
        <div class="tags" style="margin-top:4px">${cgEnhStatus(c)}</div>
      </div>
      <div class="right">${cgRank(c)}${c.maxed ? "" : `<div class="sub">faltam ${fmt(c.nextLeft)} CP</div>`}</div>
    </div>`).join("") || `<div class="none">Nenhuma classe com esse filtro.</div>`;
}

function initClassGuide() {
  ["#cg-q", "#cg-only-guide", "#cg-only-todo"].forEach((sel) => $(sel)?.addEventListener("input", renderClassList));
  $("#tab-classes")?.addEventListener("click", (e) => {
    const plan = e.target.closest("[data-cg-plan]");
    if (plan) {
      const name = plan.dataset.cgPlan;
      showTab("planner");
      $("#plan-q").value = name;
      runPlan(name);
      return;
    }
    const row = e.target.closest("[data-cg-class]");
    if (row) {
      const name = row.dataset.cgClass;
      const it = (state.data?.items || []).find((i) => i.type === "Class" && i.name === name);
      if (it) openItem(it.id);
    }
  });
  $("#capture-select")?.addEventListener("change", () => {
    if ($("#tab-classes")?.classList.contains("active")) loadClassGuide();
  });
}
tabHooks.classes = loadClassGuide;

/* ============================================================
   Guia dos Ultras: comps, quais classes você tem e o passo a passo
   ============================================================ */
const ul = { data: null, seq: 0, sel: null };
const UL_STATUS_CLS = { weekly: "equip", available: "", seasonal: "warn", legacy: "", unknown: "" };
const UL_CONF = {
  comunidade: "Comp e passo a passo de guia da comunidade; mecânicas da AQW Wiki.",
  parcial: "Guia da comunidade ainda incompleto; mecânicas da AQW Wiki.",
  wiki: "Só mecânicas da AQW Wiki: ainda sem comp confirmada pela comunidade.",
  estimativa: "Desafio antigo: estimativa a partir dos dados da AQW Wiki.",
};

async function loadUltraGuide() {
  const seq = ++ul.seq;
  if (!ul.data) $("#ul-list").innerHTML = `<div class="none">Carregando...</div>`;
  try {
    const url = state.source ? `/api/ultras?path=${encodeURIComponent(state.source)}` : "/api/ultras";
    const data = await api(url);
    if (seq !== ul.seq) return;
    ul.data = data;
    if (!ul.sel || !data.bosses.some((b) => b.id === ul.sel)) ul.sel = data.bosses[0]?.id || null;
    $("#ul-about").textContent = `${data.about || ""} Atualizado em ${data.updated || "?"}.`;
    renderUltraList();
    renderUltraDetail();
  } catch (e) {
    if (seq !== ul.seq) return;
    $("#ul-list").innerHTML = `<div class="none">Não consegui carregar o guia (${esc(e.message)}).</div>`;
  }
}

const ulStatus = (b) => {
  const st = ul.data.status[b.status] || { label: b.status };
  return `<span class="tag ${UL_STATUS_CLS[b.status] || ""}" title="${esc(st.desc || "")}">${esc(b.season ? `${st.label} · ${b.season}` : st.label)}</span>`;
};
const ulStars = (n) => (n ? `<span class="ul-stars" title="Dificuldade ${n}/5">${"★".repeat(n)}${"☆".repeat(5 - n)}</span>` : "");

function renderUltraList() {
  const d = ul.data;
  if (!d) return;
  const q = fold($("#ul-q").value.trim());
  const st = $("#ul-status").value;
  const rows = d.bosses.filter((b) => (!q || fold(`${b.name} ${b.boss || ""}`).includes(q)) && (!st || b.status === st));
  $("#ul-list").innerHTML = rows.map((b) => {
    const best = b.comps.reduce((m, c) => Math.max(m, c.filled / (c.slots.length || 1)), 0);
    const mine = d.hasCapture && b.comps.length ? `<span class="tag ${best ? "equip" : ""}" title="Classes suas que entram em alguma comp">${b.youCan.length} sua${b.youCan.length === 1 ? "" : "s"}</span>` : "";
    return `
    <div class="row ul-row${b.id === ul.sel ? " sel" : ""}${b.status === "unknown" ? " dim" : ""}" data-ul="${esc(b.id)}">
      <div style="min-width:0"><div class="name">${esc(b.name)}</div>
        <div class="sub">${b.join ? `/join ${esc(b.join)}` : "—"}${b.minLevel > 1 ? ` · nível ${b.minLevel}+` : ""}</div></div>
      <div class="right">${ulStatus(b)}${mine}</div>
    </div>`;
  }).join("") || `<div class="none">Nenhum ultra com esse filtro.</div>`;
}

function ulSlot(s) {
  const scroll = s.scroll ? ` <span class="tag" title="Usa Scroll of Enrage para tauntar">+ Scroll of Enrage</span>` : "";
  const alts = s.classes.length > 1 ? `<div class="sub">ou ${s.classes.slice(1).map(esc).join(", ")}</div>` : "";
  const right = s.have
    ? `<span class="tag equip" title="Você tem ${esc(s.have.name)}">✓ você tem${s.have.rank < 10 ? ` · R${s.have.rank}` : ""}</span>`
    : s.dupe ? `<span class="tag" title="Você já tem essa classe, mas ela está em outra vaga: esta é de outro jogador">outro jogador</span>`
    : ul.data.hasCapture ? `<button class="btn btn-sm" data-cg-plan="${esc(s.classes[0])}">Como conseguir</button>` : "";
  return `<div class="row ul-slot${s.have ? " have" : ""}">
    <div style="min-width:0"><div class="name">${esc(s.have && s.have.class !== s.classes[0] ? s.have.class : s.classes[0])}${scroll}</div>
      <div class="sub">${esc(s.role)}</div>${s.have && s.have.class !== s.classes[0] ? `<div class="sub">preferida: ${esc(s.classes[0])}</div>` : alts}</div>
    <div class="right">${right}</div></div>`;
}

function renderUltraDetail() {
  const d = ul.data, el = $("#ul-detail");
  const b = d?.bosses.find((x) => x.id === ul.sel);
  if (!b) { el.innerHTML = `<div class="none">Escolha um ultra na lista.</div>`; return; }
  const facts = [
    b.join && `<div><small class="muted">Entrar</small><b><code>/join ${esc(b.join)}</code> <button class="btn btn-sm" data-ul-copy="/join ${esc(b.join)}">Copiar</button></b></div>`,
    b.minLevel > 1 && `<div><small class="muted">Nível mínimo</small><b>${b.minLevel}</b></div>`,
    b.hp && `<div><small class="muted">HP</small><b>${esc(b.hp)}</b></div>`,
    b.req && `<div><small class="muted">Requisito</small><b>${esc(b.req)}</b></div>`,
    b.reward && `<div><small class="muted">Recompensa</small><b>${esc(b.reward)}</b></div>`,
  ].filter(Boolean).join("");
  const youCan = d.hasCapture && b.comps.length
    ? (b.youCan.length
      ? `<div class="ul-you">Você pode entrar com: ${b.youCan.map((c) => `<b>${esc(c.name)}</b>${c.rank < 10 ? ` (rank ${c.rank})` : ""} <span class="muted">— ${esc(c.role)}</span>`).join(" · ")}</div>`
      : `<div class="ul-you warn">Nenhuma classe sua aparece nas comps deste ultra ainda.</div>`)
    : "";
  const scrollNote = b.usesScroll && d.hasCapture
    ? `<div class="muted small">Scroll of Enrage na sua conta: <b>${fmt(d.enrage)}</b>${d.enrage ? "" : " (faça no SpellCrafting)"}.</div>` : "";
  const comps = b.comps.map((c, i) => `
    <details class="ul-comp" ${i === 0 ? "open" : ""}>
      <summary><b>${esc(c.name)}</b>${d.hasCapture ? ` <span class="tag ${c.filled === c.slots.length ? "equip" : ""}">${c.filled}/${c.slots.length} suas</span>` : ""}${c.generic ? ` <span class="tag warn">genérica</span>` : ""}</summary>
      ${c.note ? `<div class="muted small" style="margin:6px 0">${esc(c.note)}</div>` : ""}
      <div class="list">${c.slots.map(ulSlot).join("")}</div>
    </details>`).join("");
  const steps = b.steps.length ? `<h4>Como matar</h4><ol class="ul-steps">${b.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol>` : "";
  const avoid = b.avoid.length ? `<h4>Não faça</h4><ul class="ul-avoid">${b.avoid.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : "";
  const mech = b.mechanics.length ? `<details class="ul-mech"><summary><b>Mecânicas (AQW Wiki)</b></summary>
      ${b.mechanics.map((m) => `<div class="ul-mech-row"><b>${esc(m.name)}</b><span>${esc(m.text)}</span></div>`).join("")}</details>` : "";
  el.innerHTML = `
    <header><h3>${esc(b.name)}</h3><span class="hint">${b.boss && b.boss !== b.name ? `${esc(b.boss)} · ` : ""}${ulStatus(b)} ${ulStars(b.difficulty)}</span></header>
    ${b.statusNote ? `<div class="muted small" style="margin-bottom:8px">${esc(b.statusNote)}</div>` : ""}
    <p class="ul-summary">${esc(b.summary || "")}</p>
    ${facts ? `<div class="ul-facts">${facts}</div>` : ""}
    ${b.comps.length ? `<h4>Classes recomendadas</h4>${youCan}${scrollNote}${comps}` : ""}
    ${steps}${avoid}${mech}
    <div class="ul-foot"><span class="muted small">${esc(UL_CONF[b.confidence] || "")}</span>
      <button class="btn btn-sm" data-ul-wiki="${esc(b.name)}">Abrir na wiki</button></div>`;
}

function initUltraGuide() {
  $("#ul-q")?.addEventListener("input", renderUltraList);
  $("#ul-status")?.addEventListener("change", renderUltraList);
  $("#tab-ultras")?.addEventListener("click", (e) => {
    const row = e.target.closest("[data-ul]");
    if (row) { ul.sel = row.dataset.ul; renderUltraList(); renderUltraDetail(); $("#ul-detail").scrollIntoView({ block: "nearest" }); return; }
    const plan = e.target.closest("[data-cg-plan]");
    if (plan) { showTab("planner"); $("#plan-q").value = plan.dataset.cgPlan; runPlan(plan.dataset.cgPlan); return; }
    const copy = e.target.closest("[data-ul-copy]");
    if (copy) {
      navigator.clipboard?.writeText(copy.dataset.ulCopy).then(() => { copy.textContent = "Copiado"; setTimeout(() => (copy.textContent = "Copiar"), 1500); });
      return;
    }
    const wiki = e.target.closest("[data-ul-wiki]");
    if (wiki) { showTab("wiki"); $("#wiki-q").value = wiki.dataset.ulWiki; wikiSearch(wiki.dataset.ulWiki, false, true); }
  });
}
tabHooks.ultras = loadUltraGuide;

/* Inicialização principal (substitui a original) */
(async function init() {
  await initPhase1(); // Fase 1 primeiro
  await initPhase2(); // Fase 2
  await initPhase3(); // Fase 3
  await initPhase45(); // Fases 4+5
  initClassGuide();
  initUltraGuide();

  state.status = await api("/api/status").catch(() => null);
  renderCapture();
  await loadCaptureList();
  await loadData();
  poll();
})();
