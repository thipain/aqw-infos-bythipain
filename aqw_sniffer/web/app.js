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
  history: ["Histórico", "O que mudou entre duas capturas"],
  farm: ["Farm ao vivo", "Kills, drops, gold e XP por hora enquanto você joga"],
  planner: ["Planejador de farm", "O que falta para você conseguir um item"],
  dailies: ["Dailies", "Checklist com o tempo até o reset do servidor"],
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
themeSel.value = document.documentElement.dataset.theme || "dage";
themeSel.addEventListener("change", () => {
  document.documentElement.dataset.theme = themeSel.value;
  try { localStorage.setItem("theme", themeSel.value); } catch { /* sem storage */ }
});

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

(async function init() {
  state.status = await api("/api/status").catch(() => null);
  renderCapture();
  await loadCaptureList();
  await loadData();
  poll();
})();
