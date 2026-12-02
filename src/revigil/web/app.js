"use strict";
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// The server makes a new token each time it starts; after a restart, pick the new one up and retry once.
const refreshToken = async () => {
  const html = await (await fetch("/", { cache: "no-store" })).text();
  const m = html.match(/REVIGIL_TOKEN = "([^"]+)"/);
  if (m) window.REVIGIL_TOKEN = m[1];
  return !!m;
};
const api = async (path, body, retried = false) => {
  const r = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Revigil-Token": window.REVIGIL_TOKEN },
    body: JSON.stringify(body)
  });
  if (r.status === 403 && body !== undefined && !retried && await refreshToken()) return api(path, body, true);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
};
const toast = msg => { const t = $("#toast"); t.textContent = msg; t.classList.add("on"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("on"), 4200); };
const COLORS = ["var(--c1)", "var(--c2)", "var(--c3)", "var(--c4)", "var(--c5)"];

function bars(obj, opts = {}) {
  const ent = Object.entries(obj || {}).sort((a, b) => opts.keep ? 0 : b[1] - a[1]);
  if (!ent.length) return `<p class="muted">Nothing yet.</p>`;
  const max = Math.max(...ent.map(e => e[1]), 1);
  return `<div class="bars">${ent.map(([k, v]) => `<div class="row"><span class="lab" title="${esc(k)}">${esc(k)}</span>
    <div class="track"><div class="fill" style="width:${100 * v / max}%;background:${opts.color || "var(--c1)"}"></div></div>
    <span class="val">${v}</span></div>`).join("")}</div>`;
}
function stack(obj, order, labels) {
  const tot = order.reduce((s, k) => s + (obj[k] || 0), 0);
  if (!tot) return `<p class="muted">No compliance tables yet (made on revision rounds).</p>`;
  return `<div class="stack">${order.map((k, i) => obj[k] ? `<div style="width:${100 * obj[k] / tot}%;background:${COLORS[i]}" title="${labels[i]}: ${obj[k]}"></div>` : "").join("")}</div>
    <div class="legend">${order.map((k, i) => `<span><i style="background:${COLORS[i]}"></i>${labels[i]} ${obj[k] || 0}</span>`).join("")}</div>`;
}
const recPill = r => !r ? `<span class="pill">pending</span>` :
  `<span class="pill ${/reject/.test(r) ? "bad" : /major/.test(r) ? "warn" : /minor|accept/.test(r) ? "good" : ""}">${esc(r)}</span>`;

// ---------------- tabs ----------------
document.querySelectorAll("#tabs button").forEach(b => b.onclick = () => show(b.dataset.tab));
function show(tab, arg) {
  document.querySelectorAll("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === tab));
  document.querySelectorAll(".tab").forEach(s => s.classList.toggle("on", s.id === tab));
  ({ overview: renderOverview, articles: () => arg ? renderArticle(arg) : renderArticles(), mail: renderMail, skill: renderSkill, settings: renderSettings, help: () => renderHelp(arg) })[tab]();
  try { localStorage.setItem("revigil-tab", tab); } catch (e) { }
}

// ---------------- overview ----------------
let OV = null;
async function renderOverview() {
  const el = $("#overview");
  OV = await api("/api/overview");
  const k = OV.kpi;
  const kp = (v, l) => `<div class="kpi"><b>${v}</b><span>${l}</span></div>`;
  el.innerHTML = `<h2>Overview</h2>
  <div class="kpis">${kp(k.articles, "articles reviewed")}${kp(k.rounds, "review rounds")}${kp(k.reviews_written, "reviews written")}
    ${kp(k.reviews_submitted, "submitted to journals")}${kp(k.wos_sent, "sent to Web of Science")}${kp(k.points_raised, "points raised")}
    ${kp(k.mean_points, "points per review")}${kp(k.authors_reviewed, "authors reviewed")}${kp(k.journals, "journals")}
    ${kp(OV.skill.entries.length, "skill updates")}</div>
  ${OV.overdue.length ? `<div class="note">Overdue: ${OV.overdue.map(o => `${esc(o.id)} (round ${o.round}, due ${o.due})`).join("; ")}</div>` : ""}
  <div class="grid">
    <div class="card"><h3>Recommendations</h3>${bars(OV.recommendations, { color: "var(--c3)" })}</div>
    <div class="card"><h3>Journals</h3>${bars(OV.journals, { color: "var(--c2)" })}</div>
    <div class="card"><h3>Articles per month</h3>${bars(OV.by_month, { keep: true })}</div>
    <div class="card"><h3>Where your points go</h3>${bars(OV.sections, { keep: true, color: "var(--c4)" })}</div>
    <div class="card"><h3>Did authors follow earlier comments?</h3>${stack(OV.compliance, ["done", "partly", "not_done", "na"], ["done", "partly", "not done", "n/a"])}</div>
    <div class="card"><h3>Due soon</h3>${OV.upcoming.length ? `<table>${OV.upcoming.map(u => `<tr><td>${esc(u.id)}</td><td>round ${u.round}</td><td>${u.due}</td></tr>`).join("")}</table>` : `<p class="muted">Nothing due.</p>`}</div>
  </div>`;
}

// ---------------- articles ----------------
async function renderArticles() {
  const el = $("#articles");
  OV = OV || await api("/api/overview");
  el.innerHTML = `<h2>Articles</h2><div class="card scroll"><table><tr><th>Article</th><th>Journal</th><th>Round</th><th>Authors</th>
    <th>Points</th><th>Recommendation</th><th>Lessons</th><th>Status</th></tr>
    ${OV.articles.map(a => `<tr class="click" data-id="${esc(a.id)}"><td><b>${esc(a.id)}</b><br><span class="small muted">${esc((a.title || "").slice(0, 110))}</span></td>
      <td>${esc(a.journal || "-")}<br><span class="small muted">${esc(a.manuscript_id || "")}</span></td><td>${a.current_round}</td><td>${a.n_authors || "-"}</td>
      <td>${a.points}</td><td>${recPill(a.recommendation)}</td><td>${a.lessons}</td>
      <td><span class="pill ${a.submitted ? "good" : ""}">${esc(a.status)}</span></td></tr>`).join("")}</table></div>`;
  el.querySelectorAll("tr.click").forEach(tr => tr.onclick = () => renderArticle(tr.dataset.id));
}

const CHECKS = {
  integrity: { title: "Data-integrity screen", desc: "Recomputes P values, OR/CI, percentages, GRIM, digit patterns and image duplication. Signals, not proof." },
  references: { title: "Reference check", desc: "Looks up every reference in Crossref: exists, year/author/journal agree, retracted, where it is cited." },
  authors: { title: "Author background", desc: "OpenAlex profiles: works, citations, h-index, retractions, self-citation share, co-authorship with you." },
  ai: { title: "AI reading", desc: "An AI reads the manuscript: abstract vs. results, claims without support, citations that do not fit. By default a local model on this computer: nothing leaves it. Signals to check, not findings." },
};

async function renderArticle(id) {
  const el = $("#articles");
  const a = await api(`/api/article/${encodeURIComponent(id)}`);
  const cur = a.rounds.find(r => r.round === a.current_round) || a.rounds[a.rounds.length - 1] || {};
  el.innerHTML = `<button class="b ghost back">&larr; All articles</button>
  <h2>${esc(a.title || a.id)}</h2>
  <p class="muted">${esc(a.journal || "journal unknown")} ${a.manuscript_id ? "· " + esc(a.manuscript_id) : ""} · ${a.n_authors || "?"} authors · ${esc(a.field || "")}</p>
  <div class="card"><h3>Rounds and improvement</h3><div class="scroll"><table><tr><th>Round</th><th>Version</th><th>Due</th><th>Points (W/R/D)</th><th>Change</th>
    <th>Earlier comments followed</th><th>Recommendation</th><th>Submitted</th><th>WoS</th></tr>
    ${a.rounds.map(r => {
      const c = r.review ? r.review.counts : null; const cp = r.compliance || {};
      const ctot = (cp.done || 0) + (cp.partly || 0) + (cp.not_done || 0);
      return `<tr><td>${r.round}</td><td>${esc(r.manuscript_version || "")}</td><td>${r.due_date || "-"}</td>
      <td>${r.review ? `${r.review.total} (${c.Writing}/${c.Results}/${c.Discussion})` : "-"}</td>
      <td>${r.delta_points == null ? "-" : (r.delta_points <= 0 ? `<span class="pill good">${r.delta_points}</span>` : `<span class="pill warn">+${r.delta_points}</span>`)}</td>
      <td>${ctot ? `${cp.done || 0} done, ${cp.partly || 0} partly, ${cp.not_done || 0} not (${Math.round(100 * (cp.done || 0) / ctot)}%)` : "-"}</td>
      <td>${recPill(r.recommendation)}</td>
      <td>${r.review_submitted || `<button class="b ghost small" data-sub="${r.round}">Mark submitted</button>`}</td>
      <td>${r.wos_sent ? `<span class="pill good">${r.wos_sent}</span>` : "-"}</td></tr>`;
    }).join("")}</table></div>
    ${a.lessons_added.length ? `<p class="small"><b>What this article taught the reviewer skill:</b></p><ul class="small">${a.lessons_added.map(l => `<li>${esc(l)}</li>`).join("")}</ul>` : ""}
  </div>
  <div class="checks">${Object.entries(CHECKS).map(([k, c]) => `<div class="card" id="chk-${k}"><h3>${c.title}</h3>
    <p class="small muted">${c.desc}</p><button class="b" data-run="${k}">Run</button> <span class="small muted" data-state="${k}"></span>
    <div data-res="${k}"></div></div>`).join("")}</div>
  ${a.mail.length ? `<div class="card"><h3>E-mails about this article</h3><table>${a.mail.map(e => `<tr><td>${e.date.slice(0, 10)}</td><td><span class="pill acc">${esc(e.kind)}</span></td><td>${esc(e.subject)}</td></tr>`).join("")}</table></div>` : ""}
  ${a.authors.length ? `<div class="card"><h3>Authors</h3><p class="small">${a.authors.map(esc).join(", ")}</p></div>` : ""}`;
  $(".back", el).onclick = renderArticles;
  el.querySelectorAll("[data-sub]").forEach(b => b.onclick = async () => {
    const d = prompt("Date the review was submitted (YYYY-MM-DD):", new Date().toISOString().slice(0, 10));
    if (!d || !/^\d{4}-\d{2}-\d{2}$/.test(d)) return;
    await api(`/api/article/${encodeURIComponent(id)}/round`, { round: +b.dataset.sub, review_submitted: d });
    OV = null; renderArticle(id);
  });
  for (const k of Object.keys(CHECKS)) loadCheck(id, k, cur.round);
  // the AI card: local by default; a cloud provider only when set up, and then with a per-article confirmation
  let cloudSt = {};
  try { cloudSt = (await api("/api/cloud/status")).providers; } catch (e) { }
  if (Object.values(cloudSt).some(p => p.agent_ready)) {      // 🤖 open the article in Claude Code / Codex / your tool
    $(".back", el).insertAdjacentHTML("afterend", ` <button class="b ghost" id="open-app" title="Sends the manuscript to that company: asks you to confirm the journal allows it">🤖 Open in an AI app…</button>`);
    $("#open-app").onclick = async () => {
      const c = await appConsent(a.journal || "");
      if (!c) return;
      try { toast((await api(`/api/article/${encodeURIComponent(id)}/agent`, { provider: c.agent, confirm: c.confirm, round: cur.round })).message); }
      catch (e) { toast(e.message); }
    };
  }
  const ready = Object.entries(cloudSt).filter(([, p]) => p.ready);
  if (ready.length) {
    $('[data-run="ai"]').insertAdjacentHTML("beforebegin", `<select data-engine class="small" title="Where the manuscript is read">
      <option value="local" selected>🔒 Local AI (stays on this computer)</option>
      ${ready.map(([k, p]) => `<option value="${k}">☁️ ${esc(p.name)} · ${esc(p.model)} (sends the manuscript)</option>`).join("")}</select> `);
  }
  el.querySelectorAll("[data-run]").forEach(b => b.onclick = async () => {
    const body = { check: b.dataset.run, round: cur.round };
    if (b.dataset.run === "ai" && $("[data-engine]") && $("[data-engine]").value !== "local") {
      const eng = $("[data-engine]").value;
      const c = await cloudConfirm(cloudSt[eng], a.journal || "");
      if (!c) return;
      Object.assign(body, { engine: eng, confirm: c });
    }
    try {
      await api(`/api/article/${encodeURIComponent(id)}/run`, body);
      pollJob(id, b.dataset.run, cur.round);
    } catch (e) { toast(e.message); }
  });
}

async function pollJob(id, check, round) {
  const st = $(`[data-state="${check}"]`), btn = $(`[data-run="${check}"]`);
  if (!st) return;
  btn.disabled = true;
  const jobs = await api("/api/jobs");
  const j = jobs[`${id}:${check}`] || { state: "running" };
  if (j.state === "running") { st.textContent = `running ${j.progress || ""}`; return setTimeout(() => pollJob(id, check, round), 1500); }
  btn.disabled = false;
  st.textContent = j.state === "error" ? `error: ${j.error}` : "done";
  loadCheck(id, check, round);
}

async function loadCheck(id, k, round) {
  const box = $(`[data-res="${k}"]`); if (!box) return;
  let r;
  try { r = await api(`/api/article/${encodeURIComponent(id)}/checks/${k}?round=${round}`); } catch (e) { box.innerHTML = `<p class="small muted">Not run yet.</p>`; return; }
  $(`[data-run="${k}"]`).textContent = "Run again";
  box.innerHTML = `<p class="small muted">Last run ${esc(r.generated)}</p>` + ({ integrity: showIntegrity, references: showRefs, authors: showAuthors, ai: showAI })[k](r);
}

const list = (arr, fn, n = 8) => !arr || !arr.length ? "" : `<ul class="small">${arr.slice(0, n).map(fn).join("")}</ul>${arr.length > n ? `<p class="small muted">+${arr.length - n} more</p>` : ""}`;

function showIntegrity(r) {
  const s = r.summary;
  const flag = (n, t) => `<span class="pill ${n ? "warn" : "good"}">${t}: ${n}</span> `;
  const td = r.terminal_digits || {};
  return `<p>${flag(s.p_mismatch, "P mismatches")}${flag(s.decision_errors, "decision errors")}${flag(s.or_p_mismatch, "OR/CI vs P")}
    ${flag(s.ci_asymmetric, "odd CIs")}${flag(s.percent_errors, "% errors")}${flag(s.grim, "GRIM")}${flag(s.repeated, "repeated values")}
    ${flag(s.image_findings, "image findings")}${td.n >= 100 ? `<span class="pill ${td.flag ? "bad" : "good"}">last digits P=${td.p}</span>` : ""}</p>
    ${list(r.stat_recompute, x => `<li>${esc(x.text)}: recomputed ${x.recomputed}${x.decision_error ? " <b>(changes significance)</b>" : ""}</li>`)}
    ${list(r.or_ci_p, x => `<li>${esc(x.text)}: P from CI ≈ ${x.from_ci}</li>`)}
    ${list(r.ci_symmetry, x => `<li>${esc(x.text)}: ${esc(x.issue)}${x.expected_estimate ? ` (centre ≈ ${x.expected_estimate})` : ""}</li>`)}
    ${list(r.percent, x => `<li>${esc(x.text)}: should be ${x.expected}</li>`)}
    ${list(r.grim, x => `<li>${esc(x.text)}: ${esc(x.issue)}</li>`)}
    ${list(r.repeated_values, x => `<li>${esc(x.value)} appears ${x.times} times</li>`)}
    ${r.images ? `<details><summary class="small">Images</summary><pre class="small">${esc(JSON.stringify(r.images, null, 1))}</pre>${r.images.opencv === false ? `<p class="small muted">OpenCV not installed: only exact and near-duplicate checks ran (pip install opencv-python-headless for crop/clone detection).</p>` : ""}</details>` : ""}`;
}

function showRefs(r) {
  const s = r.summary;
  const bad = r.references.filter(x => x.status !== "ok");
  return `<p><span class="pill good">ok ${s.ok}</span> <span class="pill warn">mismatch ${s.mismatch}</span> <span class="pill warn">not found ${s.not_found}</span>
    <span class="pill ${s.retracted ? "bad" : "good"}">retracted ${s.retracted}</span> ${s.concern ? `<span class="pill bad">expression of concern ${s.concern}</span>` : ""} <span class="pill">uncited ${s.uncited}</span>
    <span class="pill">${s.references} refs · median year ${s.median_year ?? "-"} · ${s.recent_5y_pct ?? "-"}% last 5 y</span>
    ${s.future_dated ? `<span class="pill bad">future-dated ${s.future_dated}</span>` : ""}</p>
    ${!s.references ? `<p class="note">No reference list found in the prepared text (looks for a "References" heading).</p>` : ""}
    ${list(bad, x => `<li><span class="pill ${x.status === "retracted" || x.status === "concern" ? "bad" : "warn"}">${x.status}</span> [${x.n}] ${esc(x.entry.slice(0, 160))}
      ${x.issues && x.issues.length ? `<br><b>${esc(x.issues.join("; "))}</b>` : ""}${x.retraction ? `<br><b>${esc(x.retraction)}</b>` : ""}
      ${x.found_title && x.status !== "ok" ? `<br><span class="muted">Crossref: ${esc(x.found_title.slice(0, 140))} (${x.found_year})</span>` : ""}</li>`, 25)}
    <details><summary class="small">Where each reference is cited (judge whether it supports the claim)</summary>
    ${r.references.map(x => `<p class="small"><b>[${x.n}]</b> ${esc(x.entry.slice(0, 140))}</p>${x.cited_in.map(c => `<div class="ctx">${esc(c)}</div>`).join("") || `<div class="ctx">not found in the text</div>`}`).join("")}</details>`;
}

function showAuthors(r) {
  const s = r.summary;
  return `<p><span class="pill">${s.found}/${s.authors} found</span> <span class="pill ${s.with_retractions ? "bad" : "good"}">with retractions ${s.with_retractions}</span>
    <span class="pill ${s.self_citation_pct > 25 ? "warn" : ""}">self-citation ${s.self_citations}/${s.references} (${s.self_citation_pct ?? "-"}%)</span>
    <span class="pill ${s.coi ? "bad" : ""}">co-authored with you ${s.coi}</span> ${s.ambiguous ? `<span class="pill warn">ambiguous names ${s.ambiguous}</span>` : ""}</p>
    ${s.note ? `<p class="note">${esc(s.note)}</p>` : ""}
    <div class="scroll"><table class="small"><tr><th>Author</th><th>Works</th><th>Cites</th><th>h</th><th>Institution</th><th>Retr.</th></tr>
    ${r.authors.map(a => `<tr><td>${a.openalex ? `<a href="${esc(a.openalex)}" target="_blank" rel="noopener">${esc(a.name)}</a>` : esc(a.name)}
      ${a.candidates > 1 ? ` <span class="pill warn" title="other profiles share this name">${a.candidates}</span>` : ""}${a.orcid ? " <span class='pill'>ORCID</span>" : ""}
      ${a.topics && a.topics.length ? `<br><span class="muted">${esc(a.topics.join(", "))}</span>` : ""}</td>
      <td>${a.works ?? "-"}</td><td>${a.citations ?? "-"}</td><td>${a.h_index ?? "-"}</td><td>${esc(a.institution || "-")}</td>
      <td>${a.retracted ? `<span class="pill bad">${a.retracted}</span>` : (a.found ? "0" : "-")}</td></tr>`).join("")}</table></div>`;
}

function showAI(r) {
  const s = r.summary, o = r.overview || {};
  const SUP = { supported: "good", weak: "warn", not_found: "warn", contradicted: "bad" };
  return `<p><span class="pill">model ${esc(r.model)}</span> <span class="pill ${s.mismatches ? "warn" : "good"}">abstract vs. text ${s.mismatches}</span>
    <span class="pill ${s.claims_contradicted ? "bad" : "good"}">claims contradicted ${s.claims_contradicted}</span>
    <span class="pill ${s.claims_weak ? "warn" : "good"}">claims weak or unsupported ${s.claims_weak}</span>
    <span class="pill ${s.citations_unrelated ? "warn" : "good"}">citations that may not fit ${s.citations_unrelated}</span></p>
    <p class="small muted">${esc(r.note || "")}</p>
    ${o.aim ? `<p class="small"><b>Aim:</b> ${esc(o.aim)}<br><b>Design:</b> ${esc(o.design)}${(o.sample_sizes || []).length ? `<br><b>Samples:</b> ${esc(o.sample_sizes.join("; "))}` : ""}</p>` : ""}
    ${list(r.mismatches, x => `<li><b>Abstract:</b> ${esc(x.abstract_says)}<br><b>Text:</b> ${esc(x.text_says)}<br><span class="muted">${esc(x.issue)}</span></li>`, 12)}
    ${(r.claims || []).length ? `<details open><summary class="small">Main claims and their support</summary><ul class="small">${r.claims.map(c =>
      `<li><span class="pill ${SUP[c.support] || ""}">${esc(c.support.replace("_", " "))}</span> ${esc(c.claim)}${c.evidence ? `<div class="ctx">${esc(c.evidence)}</div>` : ""}</li>`).join("")}</ul></details>` : ""}
    ${list((r.citations || []).filter(c => c.verdict !== "supports"), c => `<li><span class="pill ${c.verdict === "unrelated" ? "warn" : ""}">${esc(c.verdict)}</span> [${c.n}] ${esc(c.title)}<div class="ctx">${esc(c.sentence)}</div><span class="muted">${esc(c.reason)}</span></li>`, 15)}
    ${!(r.citations || []).length ? `<p class="small muted">Run the reference check first to have the citations judged too.</p>` : ""}`;
}

// ---------------- mail ----------------
async function renderMail() {
  const el = $("#mail");
  const [all, st] = await Promise.all([api("/api/mail/threads"), api("/api/settings")]);
  OV = OV || await api("/api/overview");
  const th = all.filter(g => g.status !== "declined" && !g.closed), declined = all.filter(g => g.status === "declined");
  const cancelled = all.filter(g => g.closed);
  const ready = th.filter(g => g.wos === "ready");
  // oldest request first: the day this round was asked for, then the exact time of its first e-mail
  const asked = g => (g.rounds[g.rounds.length - 1] || {}).invited || (g.last || "").slice(0, 10);
  const firstMail = g => g.events.map(e => e.date || "").filter(d => d.slice(0, 10) === asked(g)).sort()[0] || "";
  const todo = th.filter(g => g.todo).sort((a, b) => asked(a).localeCompare(asked(b)) || firstMail(a).localeCompare(firstMail(b)));
  const waiting = g => Math.max(0, Math.round((new Date(new Date().toDateString()) - new Date(asked(g) + "T00:00")) / 864e5));
  const age = g => { const n = waiting(g); return `<span class="pill ${n > 14 ? "bad" : n > 7 ? "warn" : ""}" title="asked on ${esc(asked(g))}">${n === 0 ? "today" : n === 1 ? "1 day" : n + " days"}</span>`; };
  const ORD = n => ["1st", "2nd", "3rd"][n] || `${n + 1}th`;
  const STATUS = { accepted: "good", rejected: "bad", invited: "acc" };
  const WOS = {
    ready: `<span class="pill warn">ready to send</span>`, sent: `<span class="pill good">sent</span>`, skipped: `<span class="pill">skipped</span>`,
    waiting: `<span class="pill" title="Sent to Web of Science after the editor's final decision">after final decision</span>`,
  };
  const REPLY = {
    added: ["good", "added to WoS", "Web of Science added the review to your profile"],
    processing: ["", "received by WoS", "Web of Science received the e-mail; not added yet"],
    escalated: ["warn", "escalated", "Web of Science staff check this one by hand; it can take longer"],
    invalid: ["bad", "not accepted", "Web of Science did not accept this e-mail as a review receipt"],
  };
  const msId = g => !g.manuscript_id ? "no ID" : /^[0-9a-f]{8}-/i.test(g.manuscript_id) ? `submission ${g.manuscript_id.slice(0, 8)}…` : g.manuscript_id;
  const name = g => `<b>${esc(g.title || g.subject)}</b><br><span class="small muted">${esc(g.journal || g.from)} · ${esc(msId(g))}</span>`;
  const roundCell = r => `<div class="small"><b>R${r.round}</b> ${r.invited ? `invited ${r.invited.slice(5)}` : ""}
    ${r.reminders.map((d, i) => `<span class="pill warn" title="${d}">${ORD(i)} reminder</span>`).join(" ")}
    ${r.submitted ? `<span class="pill good" title="review receipt">review sent ${r.submitted.slice(5)}</span>` : ""}
    ${r.cancelled && !r.submitted ? `<span class="pill bad" title="The journal cancelled the invitation">cancelled ${r.cancelled.slice(5)}</span>` : ""}</div>`;
  el.innerHTML = `<h2>Mail &amp; Web of Science</h2>
  ${!st.accounts.length ? `<div class="note">No mailbox yet. Add one in Settings, and Revigil starts watching it.</div>` : ""}
  <div class="card"><h3>Ready for Web of Science (${ready.length})</h3>
    <p class="small muted">A manuscript is ready when the editor's <b>final decision</b> (accept or reject) has arrived. Then the journal's last
    "thank you for your review" e-mail is forwarded to reviews@webofscience.com from ${esc(st.wos_from || "your first mailbox")}
    (that address must be on your Web of Science profile). Reviews of earlier rounds wait until then.
    Mode: <b>${st.wos_mode === "auto" ? "automatic" : "ask first"}</b> (Settings).</p>
    ${ready.length ? `<table>${ready.map(g => `<tr><td>${name(g)}</td>
      <td><span class="pill ${STATUS[g.status] || ""}">${esc(g.status)}</span></td>
      <td><button class="b" data-wos="${esc(g.key)}">Send to WoS</button> <button class="b ghost" data-skip="${esc(g.key)}">Skip</button></td></tr>`).join("")}</table>`
      : `<p class="muted">Nothing ready.</p>`}
  </div>
  ${todo.length ? `<div class="card"><h3>To review now (${todo.length})</h3>
    <p class="small muted">Invitations and revised versions that have no review sent yet. Oldest first, with the days since the journal asked. <b>Process now</b> opens the steps: the e-mail, the folder for the files, and the review.</p>
    <table>${todo.map(g => `<tr><td>${name(g)}</td><td class="small" style="white-space:nowrap">${esc(asked(g))}<br>${age(g)}</td><td><span class="pill acc">${esc(g.status)}</span></td>
      <td><button class="b" data-steps="${esc(g.key)}">Process now</button> <button class="b ghost" data-decline="${esc(g.key)}" title="You turned this invitation down">I declined</button></td></tr>`).join("")}</table></div>` : ""}
  <div class="card"><h3>Manuscripts (${th.length})</h3>
    <p class="small muted">One row per manuscript, built from its e-mails. Last check: ${st.last_poll ? esc(st.last_poll.at) + (Object.keys(st.last_poll.errors || {}).length ? " · errors: " + esc(Object.entries(st.last_poll.errors).map(x => x.join(": ")).join("; ")) : "") : "not yet"} ·
    every ${st.poll_minutes} min <button class="b ghost" id="pollnow">Check now</button></p>
    <div class="scroll"><table><tr><th>Manuscript</th><th>Rounds</th><th>Status</th><th>Article</th><th>WoS</th><th></th></tr>
    ${th.map(g => `<tr><td style="max-width:420px">${name(g)}
        <details><summary class="small">${g.events.length} e-mail${g.events.length > 1 ? "s" : ""}</summary>${g.events.map(e =>
          `<div class="ctx">${esc((e.date || "").slice(0, 10))} <span class="pill acc">${esc(e.kind)}${e.decision ? ": " + esc(e.decision) : ""}</span> ${esc(e.subject)}
          <button class="b ghost small" data-hide="${esc(e.key)}" title="Not about this review: hide">×</button></div>`).join("")}</details></td>
      <td>${g.rounds.map(roundCell).join("")}${g.decisions.map(d => `<div class="small">decision ${d.date.slice(5)}: <b>${esc(d.type || "?")}</b></div>`).join("")}</td>
      <td><span class="pill ${STATUS[g.status] || ""}">${esc(g.status)}</span></td>
      <td><select data-link="${esc(g.key)}"><option value="">-</option>${OV.articles.map(a => `<option ${a.id === g.article ? "selected" : ""}>${esc(a.id)}</option>`).join("")}</select></td>
      <td>${g.wos === "sent" && REPLY[g.wos_state] ? `<span class="pill ${REPLY[g.wos_state][0]}" title="${REPLY[g.wos_state][2]} (${esc(g.wos_replied)})">${REPLY[g.wos_state][1]}</span>` : WOS[g.wos] || ""}${g.wos === "waiting" || g.wos === "skipped" || (g.wos === "sent" && g.wos_state === "invalid") ? `<br><button class="b ghost small" data-wos="${esc(g.key)}" title="Forward the last review receipt now, without waiting">send now</button>` : ""}</td>
      <td>${g.todo ? `<button class="b small" data-steps="${esc(g.key)}">Process now</button>` : ""}</td></tr>`).join("") || `<tr><td colspan="6" class="muted">None yet.</td></tr>`}</table></div>
  </div>
  ${declined.length ? `<div class="card"><details><summary><b>Declined (${declined.length})</b> <span class="small muted">invitations you turned down: not counted as reviews</span></summary>
    <table>${declined.map(g => `<tr><td>${name(g)}</td><td class="small">declined ${esc((g.rounds[g.rounds.length - 1] || {}).declined || "")}</td>
      <td><button class="b ghost small" data-undecline="${esc(g.key)}">Undo</button></td></tr>`).join("")}</table></details></div>` : ""}
  ${cancelled.length ? `<div class="card"><details><summary><b>Cancelled by the journal (${cancelled.length})</b> <span class="small muted">not counted as reviews; a new invitation brings the manuscript back</span></summary>
    <table>${cancelled.map(g => `<tr><td>${name(g)}</td><td class="small">cancelled ${esc((g.rounds[g.rounds.length - 1] || {}).cancelled || "")}</td></tr>`).join("")}</table></details></div>` : ""}`;
  $("#pollnow").onclick = async () => { await api("/api/mail/poll", {}); toast("Checking mailboxes..."); setTimeout(renderMail, 8000); };
  el.querySelectorAll("[data-wos]").forEach(b => b.onclick = async () => {
    if (!confirm("Forward this manuscript's last review receipt to reviews@webofscience.com now?")) return;
    b.disabled = true;
    try { toast((await api("/api/mail/wos", { key: b.dataset.wos })).message); } catch (e) { toast(e.message); }
    renderMail();
  });
  el.querySelectorAll("[data-steps]").forEach(b => b.onclick = () => openSteps(b.dataset.steps));
  el.querySelectorAll("[data-decline]").forEach(b => b.onclick = () => markDeclined(b.dataset.decline, true));
  el.querySelectorAll("[data-undecline]").forEach(b => b.onclick = () => markDeclined(b.dataset.undecline, false));
  el.querySelectorAll("[data-skip]").forEach(b => b.onclick = async () => { await api("/api/mail/update", { key: b.dataset.skip, wos: "skipped" }); renderMail(); });
  el.querySelectorAll("[data-hide]").forEach(b => b.onclick = async () => { await api("/api/mail/update", { key: b.dataset.hide, hide: true }); renderMail(); });
  el.querySelectorAll("[data-link]").forEach(s => s.onchange = async () => { await api("/api/mail/update", { key: s.dataset.link, article: s.value }); toast("Linked"); });
}

// ---------------- skill ----------------
async function renderSkill() {
  OV = OV || await api("/api/overview");
  const e = OV.skill.entries;
  $("#skill").innerHTML = `<h2>How the reviewer skill improved</h2>
  <div class="kpis"><div class="kpi"><b>${e.length}</b><span>skill updates</span></div><div class="kpi"><b>${OV.skill.lesson_lines}</b><span>check lines in lessons.md</span></div>
    <div class="kpi"><b>${OV.kpi.lessons_from_articles}</b><span>lessons from articles</span></div></div>
  <div class="card"><div class="tl">${e.slice().reverse().map(x => `<div class="it"><b>${x.date}</b><br>${esc(x.text)}</div>`).join("") || "<p class='muted'>No changelog yet.</p>"}</div></div>`;
}

// ---------------- settings ----------------
function accessPill(a) {
  if (!a.has_password) return `<span class="pill bad">no password</span>`;
  const x = a.access;
  if (!x) return `<span class="pill">not checked</span>`;
  const pill = x.ok ? `<span class="pill good">verified</span>` : x.imap ? `<span class="pill warn">read only</span>` : `<span class="pill bad">failed</span>`;
  return `${pill} <span class="muted">${esc(x.at)}</span>${x.ok ? "" : `<br>${esc(x.message)}`}`;
}

async function renderSettings() {
  const el = $("#settings");
  const s = await api("/api/settings");
  el.innerHTML = `<h2>Settings</h2>
  <div class="card"><h3>Mailboxes</h3>
    <p class="small muted">Passwords are kept in Windows Credential Manager (service "Revigil"), never in a file. Gmail, Yahoo and iCloud need an <b>app password</b>
    (Google account → Security → App passwords) and IMAP turned on. Microsoft 365 work accounts often block IMAP passwords.
    <a href="#help/gmail">How do I get an app password?</a> · <a href="#help/m365">Work (Microsoft 365) mailbox?</a></p>
    <table><tr><th>E-mail</th><th>Servers</th><th>Access</th><th>Last scan</th><th></th></tr>
    ${s.accounts.map(a => `<tr><td>${esc(a.email)}</td><td class="small">${esc(a.imap_host)}:${a.imap_port}<br>${esc(a.smtp_host)}:${a.smtp_port}</td>
      <td class="small">${accessPill(a)}</td>
      <td class="small">${a.last_error ? `<span class="pill bad">error</span> ${esc(a.last_error)}` : a.last_ok ? `ok ${esc(a.last_ok)}` : "not checked"}</td>
      <td><button class="b ghost" data-test="${esc(a.email)}">Test</button> <button class="b danger" data-del="${esc(a.email)}">Remove</button></td></tr>`).join("") || `<tr><td colspan="5" class="muted">None yet.</td></tr>`}</table>
    <h3 style="margin-top:16px">Add or update a mailbox</h3>
    <div class="form"><label>E-mail<input id="a-email" type="email" autocomplete="off"></label>
      <label>Password / app password<input id="a-pass" type="password" autocomplete="new-password"></label>
      <label>IMAP host (optional)<input id="a-imap" placeholder="auto"></label><label>SMTP host (optional)<input id="a-smtp" placeholder="auto"></label>
      <label>SMTP port<input id="a-sport" placeholder="465 or 587"></label><label>Folder<input id="a-folder" placeholder="INBOX"></label>
      <button class="b" id="a-save">Check access and save</button></div>
    <p class="small" id="a-detect"></p>
    <div id="a-result"></div>
  </div>
  <div class="card"><h3>Web of Science and alerts</h3><div class="form">
    <label>Forward review receipts<select id="s-wos"><option value="ask">Ask me first (button)</option><option value="auto">Automatically</option></select></label>
    <label>Forward from<select id="s-from">${s.accounts.map(a => `<option ${a.email === s.wos_from ? "selected" : ""}>${esc(a.email)}</option>`).join("")}</select></label>
    <label>Check every (minutes)<input id="s-poll" type="number" min="2" value="${s.poll_minutes}"></label>
    <label>Look back (days)<input id="s-back" type="number" min="1" value="${s.lookback_days}"></label>
    <label>Also alert these e-mails (comma separated)<input id="s-notify" value="${esc((s.notify_emails || []).join(", "))}"></label>
    <label>Your OpenAlex author ID (for conflict-of-interest check)<input id="s-oa" placeholder="A5012345678" value="${esc(s.my_openalex_id || "")}"></label>
    <button class="b" id="s-save">Save</button></div>
    <p class="small muted">The forward goes from the selected mailbox, so that address must be listed on your Web of Science profile. Alerts appear as a balloon from the tray icon; the extra addresses get a short copy.</p>
  </div>
  <div class="card" id="ai-card"><h3>Local AI</h3><p class="muted">Checking...</p></div>
  <div class="card"><h3>Workspace</h3>
    <p class="small muted">The folder that holds <code>articles/</code>: your manuscripts and reviews. Keep it on this computer and out of any public repository.</p>
    <div class="form"><label>Workspace folder<input id="s-ws" value="${esc(s.workspace || "")}" placeholder="${esc(s.workspace_now)}"></label>
      <button class="b ghost" id="s-ws-save">Save (takes effect after a restart)</button></div>
    <p class="small muted">Now: ${esc(s.articles_dir)}</p></div>
  <div class="card" id="cloud-card"><h3>Cloud AI (off by default)</h3><p class="muted">Checking...</p></div>
  <p class="small"><a href="#" id="s-agreement">Read the reviewer agreement again</a></p>`;
  renderAICard();
  renderCloudCard();
  $("#s-agreement").onclick = e => { e.preventDefault(); showAgreement(true); };
  $("#s-ws-save").onclick = async () => { try { await api("/api/settings", { workspace: $("#s-ws").value.trim() }); toast("Saved: restart Revigil (tray → Quit, then start it) to use the new folder"); } catch (e) { toast(e.message); } };
  $("#s-wos").value = s.wos_mode;
  // recognise the provider from the address (DNS: MX / SPF / SRV) and fill the servers in
  const NAMES = { google: "Google (Gmail / Workspace)", microsoft365: "Microsoft 365", outlook: "Outlook.com", yahoo: "Yahoo", icloud: "iCloud", zoho: "Zoho", srv: "found in DNS", unknown: "not recognised" };
  let shown365 = "";
  $("#a-email").addEventListener("change", async () => {
    const em = $("#a-email").value.trim(), out = $("#a-detect");
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(em)) { out.textContent = ""; return; }
    out.innerHTML = `<span class="muted">Looking up the mail servers of ${esc(em.split("@")[1])}...</span>`;
    try {
      const d = await api(`/api/accounts/detect?email=${encodeURIComponent(em)}`);
      $("#a-imap").value = d.imap_host; $("#a-smtp").value = d.smtp_host; $("#a-sport").value = d.smtp_port;
      out.innerHTML = `<span class="pill ${d.provider === "unknown" ? "warn" : d.provider === "microsoft365" ? "bad" : "good"}">${esc(NAMES[d.provider] || d.provider)}</span>
        IMAP ${esc(d.imap_host)}:${d.imap_port} · SMTP ${esc(d.smtp_host)}:${d.smtp_port} ${d.note ? "· " + esc(d.note) : ""}`;
      if (d.provider === "google") $("#a-pass").placeholder = "16-letter app password";
      if (d.provider === "microsoft365" && shown365 !== d.domain) { shown365 = d.domain; show365(d.domain); }
    } catch (e) { out.textContent = e.message; }
  });
  // every new or changed mailbox is logged into (IMAP + SMTP) before anything is stored
  const saveAccount = async (force = false) => {
    const body = { email: $("#a-email").value.trim(), password: $("#a-pass").value, imap_host: $("#a-imap").value.trim(), smtp_host: $("#a-smtp").value.trim(), smtp_port: $("#a-sport").value.trim(), folder: $("#a-folder").value.trim(), force };
    const btn = $("#a-save"), out = $("#a-result");
    btn.disabled = true; btn.textContent = "Checking access...";
    out.innerHTML = `<p class="small muted">Logging in to ${esc(body.email)} (reading and sending). Nothing is sent or changed.</p>`;
    try {
      const r = await api("/api/accounts/save", body);
      if (r.saved) { toast(r.ok ? "Access confirmed, mailbox saved." : "Saved for reading only."); renderSettings(); return; }
      out.innerHTML = `<div class="note"><b>Not saved.</b> ${esc(r.message)}</div>` +
        (r.imap ? `<p class="small">Reading works, so Revigil can still watch this mailbox. <button class="b ghost" id="a-force">Save for reading only</button></p>` : "");
      if (r.imap) $("#a-force").onclick = () => saveAccount(true);
    } catch (e) { out.innerHTML = `<div class="note">${esc(e.message)}</div>`; }
    finally { btn.disabled = false; btn.textContent = "Check access and save"; }
  };
  $("#a-save").onclick = () => saveAccount(false);
  el.querySelectorAll("[data-test]").forEach(b => b.onclick = async () => { b.disabled = true; b.textContent = "Checking..."; const t = await api("/api/accounts/test", { email: b.dataset.test }); toast(t.message); renderSettings(); });
  el.querySelectorAll("[data-del]").forEach(b => b.onclick = async () => { if (confirm(`Remove ${b.dataset.del} and its saved password?`)) { await api("/api/accounts/delete", { email: b.dataset.del }); renderSettings(); } });
  $("#s-save").onclick = async () => {
    await api("/api/settings", { wos_mode: $("#s-wos").value, wos_from: $("#s-from").value || "", poll_minutes: +$("#s-poll").value, lookback_days: +$("#s-back").value,
      notify_emails: $("#s-notify").value.split(",").map(x => x.trim()).filter(Boolean), my_openalex_id: $("#s-oa").value });
    toast("Settings saved");
  };
}

// ---------------- local AI (Settings) ----------------
async function renderAICard() {
  const box = $("#ai-card"); if (!box) return;
  let st, jobs;
  try { [st, jobs] = await Promise.all([api("/api/ai/status"), api("/api/jobs")]); } catch (e) { box.innerHTML = `<h3>Local AI</h3><p class="note">${esc(e.message)}</p>`; return; }
  const job = jobs["ai:pull"] || {}, inst = jobs["ai:install"] || {};
  const busy = job.state === "running" || inst.state === "running";
  const pct = job.state === "running" ? +(job.progress || "0/100").split("/")[0] : null;
  box.innerHTML = `<h3>Local AI</h3>
    <p class="small muted">Revigil's AI runs on this computer with open models through Ollama: the manuscript never leaves it.
    The models below were benchmarked on Revigil's own tasks (invented manuscripts with planted errors). Score 0-100, higher is better.</p>
    <p>${st.ollama_installed ? `<span class="pill good">Ollama installed</span>` : `<span class="pill warn">Ollama not installed</span>`}
      ${st.running ? `<span class="pill good">running</span>` : st.ollama_installed ? `<span class="pill">not running</span>` : ""}
      ${st.model ? `<span class="pill acc">using ${esc(st.model)}</span>` : `<span class="pill warn">no model yet</span>`}
      <label class="small" style="margin-left:12px"><input type="checkbox" id="ai-on" ${st.backend === "local" ? "checked" : ""}> use local AI</label></p>
    ${!st.ollama_installed ? `<p><button class="b" id="ai-install" ${busy ? "disabled" : ""}>${inst.state === "running" ? "Installing Ollama..." : "Install Ollama (free, open source)"}</button>
      ${inst.state === "error" ? `<span class="note">${esc(inst.error)}</span>` : ""}</p>` : ""}
    ${pct !== null ? `<p class="small">Downloading... <span class="meter" style="display:inline-block;width:220px;vertical-align:middle"><div style="width:${pct}%"></div></span> ${pct}%</p>` : ""}
    ${job.state === "error" ? `<p class="note">${esc(job.error)}</p>` : ""}
    <div class="scroll"><table class="small"><tr><th>Model</th><th>Download</th><th>Score</th><th>Speed*</th><th>License</th><th></th></tr>
    ${st.catalog.map(m => `<tr><td><b>${esc(m.name)}</b> <span class="muted">${esc(m.tag)} · ${esc(m.maker)}</span>${m.recommended ? ` <span class="pill good">recommended</span>` : ""}</td>
      <td>${m.size_gb || "?"} GB</td><td>${m.score ?? "-"}</td><td>${m.tokens_per_s ? m.tokens_per_s + " tok/s" : "-"}</td><td>${esc(m.license)}</td>
      <td>${m.installed ? (st.model === m.tag ? `<span class="pill acc">in use</span>` : `<button class="b ghost small" data-use="${esc(m.tag)}">Use</button>`)
        : `<button class="b ghost small" data-pull="${esc(m.tag)}" ${busy || !st.ollama_installed ? "disabled" : ""}>Download</button>`}</td></tr>`).join("")}</table></div>
    <p class="small muted">* speed measured on the benchmark computer (a 20 GB GPU); a laptop without a GPU is several times slower. Models need about their download size in free memory.</p>`;
  if ($("#ai-install")) $("#ai-install").onclick = async () => { await api("/api/ai/install", {}); setTimeout(renderAICard, 1000); };
  $("#ai-on").onchange = async e => { await api("/api/settings", { ai_backend: e.target.checked ? "local" : "off" }); toast(e.target.checked ? "Local AI on" : "Local AI off"); };
  box.querySelectorAll("[data-pull]").forEach(b => b.onclick = async () => { await api("/api/ai/pull", { model: b.dataset.pull }); renderAICard(); });
  box.querySelectorAll("[data-use]").forEach(b => b.onclick = async () => { await api("/api/settings", { ai_model: b.dataset.use }); renderAICard(); });
  if (busy && $("#settings").classList.contains("on")) setTimeout(renderAICard, 1500);
}

// ---------------- cloud AI (Settings): off by default, provider by provider ----------------
const RISK = { high: ["warn", "high risk"], "very high": ["bad", "very high risk"] };
async function renderCloudCard() {
  const box = $("#cloud-card"); if (!box) return;
  let cs;
  try { cs = await api("/api/cloud/status"); } catch (e) { box.innerHTML = `<h3>Cloud AI</h3><p class="note">${esc(e.message)}</p>`; return; }
  const P = cs.providers;
  for (const [k, p] of Object.entries(P)) p.provider_app = appName(k, p);
  const appCell = p => !p.agent ? "" : p.agent.found
    ? `<span class="pill good">✓ ${esc(p.provider_app)}</span> <span class="muted">found</span>`
    : `<span class="pill">${esc(p.provider_app)}</span> <span class="muted">not installed</span>`;
  box.innerHTML = `<h3>Cloud AI <span class="pill">off by default</span></h3>
    <div class="danger-box"><b>⚠️ Read this first.</b> A cloud AI reads the manuscript on the company's servers, not on your computer.
      <b>Most journals and funders forbid this</b> for unpublished manuscripts (Elsevier, ICMJE, NIH, the <i>Science</i> journals and many more).
      Use a cloud AI only for journals whose reviewer guidelines explicitly allow it. <b>You alone are responsible.</b>
      Each provider needs its own agreement, and Revigil asks you again for every article and records each use.</div>
    <p class="small"><b>Two ways to use a provider, both optional:</b> 🤖 <b>its app</b> (Claude Code, Codex, or another AI tool you name) with
      your normal account, <b>no API key needed</b>: Revigil opens the app on the article with a review prompt, as ReviewerManager did; or
      🔑 <b>an API key</b>, so the <b>AI reading</b> card inside Revigil can use that model.</p>
    <div class="scroll"><table class="small"><tr><th>Provider</th><th>Where the manuscript goes</th><th>🤖 App</th><th>🔑 API</th><th>Status</th><th></th></tr>
    ${Object.entries(P).map(([k, p]) => `<tr><td><b>${esc(p.name)}</b><br><span class="muted">${esc(p.company)}</span>
        <span class="pill ${RISK[p.risk][0]}">${RISK[p.risk][1]}</span></td>
      <td>${esc(p.where)}</td>
      <td>${appCell(p) || `<span class="muted">-</span>`}</td>
      <td>${!p.api ? `<span class="muted">-</span>` : p.has_key ? `<span class="pill good">✓ key</span> <span class="muted">${esc(p.model)}</span>` : `<span class="muted">no key</span>`}</td>
      <td>${p.accepted ? `<span class="pill ${p.ready || p.agent_ready ? "good" : "warn"}">${p.ready || p.agent_ready ? "ready" : "agreed"}</span><br><span class="muted">${esc((p.accepted_at || "").slice(0, 10))}</span>`
          : `<span class="pill">not set up</span>`}</td>
      <td style="white-space:nowrap">${p.ready ? `<button class="b ghost small" data-cmodels="${k}">Model</button> ` : ""}
        <button class="b ${p.accepted ? "ghost" : ""} small" data-csetup="${k}">${p.accepted ? "Settings" : "Set up…"}</button>
        ${p.accepted ? ` <button class="b danger small" data-cremove="${k}">Remove</button>` : ""}</td></tr>`).join("")}</table></div>
    <p class="small muted">Where it is used: 🤖 <b>Open in an AI app</b> on an article page and in the <b>Process</b> step; 🔑 the <b>AI reading</b> card (choose the
      provider next to <b>Run</b>). Every use is logged in <code>cloud_ai_log.jsonl</code> in Revigil's data folder and in the article's <code>checks/</code> folder.</p>`;
  box.querySelectorAll("[data-csetup]").forEach(b => b.onclick = () => cloudSetup(b.dataset.csetup, P[b.dataset.csetup], cs.phrase));
  box.querySelectorAll("[data-cremove]").forEach(b => b.onclick = async () => {
    if (!confirm(`Remove ${P[b.dataset.cremove].name}: its agreement and any saved API key?`)) return;
    await api("/api/cloud/remove", { provider: b.dataset.cremove }); toast("Removed"); renderCloudCard();
  });
  box.querySelectorAll("[data-cmodels]").forEach(b => b.onclick = async () => {
    const k = b.dataset.cmodels; b.disabled = true; b.textContent = "Loading...";
    let models = [];
    try { models = (await api("/api/cloud/models", { provider: k })).models; } catch (e) { toast(e.message); }
    const m = prompt(`Model for ${P[k].name}.${models.length ? "\n\nAvailable: " + models.slice(0, 40).join(", ") : ""}`, P[k].model);
    if (m) { await api("/api/cloud/model", { provider: k, model: m.trim() }); toast("Model saved"); }
    renderCloudCard();
  });
}

const appName = (k, p) => !p.agent ? "" : k === "other" ? (p.agent.command || "your AI tool") : p.agent.name;

function dialog(html) {
  const dlg = $("#cloud");
  $("#cloud-body").innerHTML = html;
  dlg.showModal();
  return dlg;
}

function cloudSetup(k, p, phrase) {
  const ag = p.agent;
  const dlg = dialog(`<h3>Set up ${esc(p.name)} <span class="muted">(${esc(p.company)})</span> <span class="pill ${RISK[p.risk][0]}">${RISK[p.risk][1]}</span></h3>
    <div class="danger-box">${p.agreement_text.split("\n\n").map(x => `<p>${esc(x)}</p>`).join("")}</div>
    <table class="small kv"><tr><th>Where it goes</th><td>${esc(p.where)}</td></tr><tr><th>What happens to it</th><td>${esc(p.data)}</td></tr>
      ${ag ? `<tr><th>Through the app</th><td>${esc(ag.app_data)}</td></tr>` : ""}
      <tr><th>Cost</th><td>${esc(p.cost)}</td></tr></table>
    ${ag ? `<h4>🤖 Way 1: ${k === "other" ? "your own AI tool" : `the ${esc(ag.name)} app`} (no API key)</h4>
      <p class="small">Revigil opens it in a console window inside the article's folder, with a review prompt, as ReviewerManager did.
        ${ag.found ? `<span class="pill good">✓ found: ${esc(ag.found)}</span>` : `<span class="pill">not found on this computer</span>`}</p>
      <ol class="small">${ag.install.map(s => `<li>${esc(s)}</li>`).join("")}</ol>
      ${k === "other" ? `<label class="small">Command that starts your AI tool<input id="c-cmd" value="${esc(ag.command || "")}" placeholder="gemini" style="width:100%"></label>` : ""}` : ""}
    ${p.api ? `<h4>🔑 ${ag ? "Way 2 (optional)" : "How to use it"}: an API key, for the AI reading inside Revigil</h4>
      <ol class="small">${p.key_steps.map(s => `<li>${esc(s)}</li>`).join("")}</ol>
      <p class="small"><a href="${esc(p.key_url)}" target="_blank" rel="noopener">Open ${esc(p.key_url)} ↗</a></p>
      <div class="form"><label>API key ${p.has_key ? "(saved; leave empty to keep it)" : ag ? "(optional)" : ""}<input id="c-key" type="password" autocomplete="off"></label>
        <label>Model<input id="c-model" value="${esc(p.model)}"></label></div>
      <p class="small muted">Model: ${esc(p.models_hint)}.</p>` : ""}
    <h4>Your agreement</h4>
    <label class="tick"><input type="checkbox" data-c="read_warning"><span>I have read this warning in full.</span></label>
    <label class="tick"><input type="checkbox" data-c="journal_policies"><span>I will use ${esc(p.name)} only for journals whose reviewer guidelines allow sending the manuscript to an outside AI service, and I will check that for every article.</span></label>
    <label class="tick"><input type="checkbox" data-c="responsible"><span>I alone am responsible for every manuscript I send. Revigil and its authors are not.</span></label>
    ${k === "deepseek" ? `<label class="tick"><input type="checkbox" data-c="deepseek_china"><span>I understand the manuscript will be stored on servers in the People's Republic of China, possibly indefinitely.</span></label>` : ""}
    <label class="small">Type <code>${esc(phrase)}</code><input id="c-phrase" autocomplete="off" style="width:100%"></label>
    <div id="c-msg"></div>
    <div style="text-align:right;margin-top:10px"><button class="b ghost" id="c-cancel">Cancel</button> <button class="b danger-solid" id="c-ok" disabled>Accept and save</button></div>`);
  const boxes = [...dlg.querySelectorAll("[data-c]")];
  const val = id => ($("#" + id) ? $("#" + id).value.trim() : "");
  // DeepSeek has no app: it needs the key. "Other" needs its command. Claude and ChatGPT work with the app alone.
  const check = () => $("#c-ok").disabled = !(boxes.every(x => x.checked) && val("c-phrase") === phrase
    && (k !== "deepseek" || val("c-key") || p.has_key) && (k !== "other" || val("c-cmd")));
  dlg.querySelectorAll("input").forEach(x => { x.oninput = check; x.onchange = check; });
  $("#c-cancel").onclick = () => dlg.close();
  $("#c-ok").onclick = async () => {
    const body = { provider: k, phrase: val("c-phrase"), api_key: val("c-key"), model: val("c-model"), command: val("c-cmd"),
      checks: Object.fromEntries(boxes.map(x => [x.dataset.c, x.checked])) };
    try { await api("/api/cloud/accept", body); dlg.close(); toast(`${p.name} set up. Revigil will ask you again for every article.`); renderCloudCard(); }
    catch (e) { $("#c-msg").innerHTML = `<p class="note">${esc(e.message)}</p>`; }
  };
}

// choose which AI app opens the article (when more than one is ready). Resolves to the provider key or null.
function chooseApp(apps) {
  if (apps.length === 1) return Promise.resolve(apps[0][0]);
  return new Promise(res => {
    const dlg = dialog(`<h3>🤖 Open the article in which AI app?</h3>
      ${apps.map(([k, p]) => `<p><button class="b" data-app="${k}">${esc(p.provider_app)}</button>
        <span class="small muted">${esc(p.name)} · ${esc(p.where)}</span></p>`).join("")}
      <div style="text-align:right"><button class="b ghost" id="app-no">Cancel</button></div>`);
    dlg.querySelectorAll("[data-app]").forEach(b => b.onclick = () => { dlg.close(); res(b.dataset.app); });
    $("#app-no").onclick = () => { dlg.close(); res(null); };
    dlg.oncancel = () => res(null);
  });
}

// the full path for one article: pick the app, confirm the journal allows it. Resolves to {agent, confirm} or null.
async function appConsent(journal) {
  const P = (await api("/api/cloud/status")).providers;
  for (const [k, p] of Object.entries(P)) p.provider_app = appName(k, p);
  const apps = Object.entries(P).filter(([, p]) => p.agent_ready);
  if (!apps.length) { toast("No AI app is set up: Settings → Cloud AI"); return null; }
  const k = await chooseApp(apps);
  if (!k) return null;
  const c = await cloudConfirm({ ...P[k], name: P[k].provider_app }, journal);
  return c ? { agent: k, confirm: c } : null;
}

// per article: the journal must allow it; the reviewer types the journal's name. Resolves to the confirmation or null.
function cloudConfirm(p, journal) {
  return new Promise(res => {
    const want = journal || "ALLOWED";
    const dlg = dialog(`<h3>☁️ Send this manuscript to ${esc(p.name)}?</h3>
      <div class="danger-box"><p>The full text of this unpublished manuscript will leave your computer and be processed on ${esc(p.where)}</p>
        <p>${esc(p.data)}</p></div>
      <p>Journal: <b>${esc(journal || "unknown")}</b></p>
      <label class="tick"><input type="checkbox" data-k="journal_allows"><span>I have checked the reviewer guidelines of <b>${esc(journal || "this journal")}</b>: they allow reviewers to use an outside AI service such as ${esc(p.name)} on the manuscript.</span></label>
      <label class="tick"><input type="checkbox" data-k="responsible"><span>I take responsibility for this, and I will disclose the AI use if the journal asks.</span></label>
      <label class="small">${journal ? "Type the journal's name to confirm" : "The journal is unknown: type ALLOWED to confirm"}<input id="cc-typed" autocomplete="off" placeholder="${esc(want)}" style="width:100%"></label>
      <p class="small muted">Recorded with the article (time, provider, what you typed). Choose <b>Local AI</b> instead to keep the manuscript on this computer.</p>
      <div style="text-align:right;margin-top:10px"><button class="b ghost" id="cc-no">Cancel</button> <button class="b danger-solid" id="cc-yes" disabled>Send to ${esc(p.name)}</button></div>`);
    const ks = [...dlg.querySelectorAll("[data-k]")];
    const norm = s => s.toLowerCase().replace(/\s+/g, " ").trim();
    const check = () => $("#cc-yes").disabled = !(ks.every(x => x.checked) && norm($("#cc-typed").value) === norm(want));
    ks.forEach(x => x.onchange = check); $("#cc-typed").oninput = check;
    const done = v => { dlg.close(); res(v); };
    $("#cc-no").onclick = () => done(null);
    dlg.oncancel = () => res(null);
    $("#cc-yes").onclick = () => done({ journal_allows: true, responsible: true, typed: $("#cc-typed").value.trim() });
  });
}

// ---------------- the agreement (first start) ----------------
function mdToHtml(md) {
  const inline = s => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\[(.+?)\]\((https?:[^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  let html = "", inList = false;
  for (const line of md.split(/\r?\n/)) {
    const li = line.match(/^- (.*)/);
    if (li) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${inline(li[1])}</li>`; continue; }
    if (inList) { html += "</ul>"; inList = false; }
    const h = line.match(/^(#{1,3}) (.*)/);
    if (h) html += `<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`;
    else if (line.trim() === "---") html += "<hr>";
    else if (line.trim()) html += `<p>${inline(line)}</p>`;
  }
  return html + (inList ? "</ul>" : "");
}
async function showAgreement(readOnly = false) {
  const a = await api("/api/agreement");
  if (a.accepted && !readOnly) return true;
  const dlg = $("#agree");
  $("#agree-body").innerHTML = mdToHtml(a.text);
  const ok = $("#agree-ok"), btn = $("#agree-btn");
  ok.checked = a.accepted; ok.disabled = a.accepted; btn.textContent = a.accepted ? "Close" : "I agree"; btn.disabled = !a.accepted;
  ok.onchange = () => btn.disabled = !ok.checked;
  dlg.oncancel = e => { if (!a.accepted) e.preventDefault(); };       // Esc cannot skip it
  return new Promise(res => {
    btn.onclick = async () => {
      dlg.close();
      if (!a.accepted) { await api("/api/agreement/accept", { accept: true }); await firstRunAI(); }
      res(true);
    };
    dlg.showModal();
  });
}

// first start: get the recommended local model, so AI works without ever touching the cloud
async function firstRunAI() {
  const st = await api("/api/ai/status");
  if (st.model) return;
  const rec = st.catalog.find(m => m.recommended) || st.catalog[0];
  const what = `${rec.name} (${rec.size_gb} GB, ${rec.license})`;
  if (!st.ollama_installed) {
    if (confirm(`Revigil's AI runs on your computer with open models. It needs Ollama (free, open source) and the recommended model ${what}.\n\nInstall Ollama and download the model now?`)) {
      await api("/api/ai/install", {});
      toast("Installing Ollama; the model download follows. See Settings → Local AI.");
      const wait = async () => { const j = (await api("/api/jobs"))["ai:install"] || {}; if (j.state === "running") return setTimeout(wait, 3000); if (j.state === "done") await api("/api/ai/pull", { model: rec.tag }); };
      setTimeout(wait, 3000);
      location.hash = "settings";
    }
    return;
  }
  if (confirm(`Download the recommended local model ${what} now? It runs on this computer only.`)) {
    await api("/api/ai/pull", { model: rec.tag });
    location.hash = "settings";
  }
}

async function markDeclined(key, yes) {
  if (yes && !confirm("Mark this invitation as declined? It leaves the to-review list and is not counted as a review. You can undo it under Declined.")) return;
  await api("/api/mail/update", { key, declined: yes });
  OV = null; toast(yes ? "Marked as declined" : "Moved back"); renderMail();
}

// ---------------- steps window: e-mail -> folder -> process ----------------
async function openSteps(key) {
  const dlg = $("#popup"), body = $("#popup-body");
  let st;
  try { st = await api(`/api/intake/status?key=${encodeURIComponent(key)}`); } catch (e) { return toast(e.message); }
  const done = ok => ok ? `<span class="pill good">done</span>` : "";
  const files = st.inbox.length + st.manuscript.length;
  body.innerHTML = `<h3>${esc(st.title || "Manuscript")}</h3>
  <p class="small muted">${esc(st.journal || "")} · ${st.round > 1 ? `revised version, round ${st.round}` : "new manuscript"} · ${esc(st.status)}${st.invitation ? ` since ${st.invitation}` : ""}</p>
  <ol class="steps">
    <li><b>Open the e-mail</b> and accept the invitation on the journal's site, then download the manuscript, supplements and figures${st.round > 1 ? ", and the authors' response to reviewers" : ""}.<br>
      <div class="copyrow"><span class="small muted">E-mail subject</span><code id="st-subj">${esc(st.subject || "")}</code>
        <button class="b ghost small" data-copy="st-subj">Copy</button></div>
      ${st.title && st.title !== st.subject ? `<div class="copyrow"><span class="small muted">Manuscript title</span><code id="st-title">${esc(st.title)}</code>
        <button class="b ghost small" data-copy="st-title">Copy</button></div>` : ""}
      <button class="b ghost" id="st-open">Open e-mail</button></li>
    <li><b>Create the folder</b> and copy the downloaded files into it (PDF, Word, zip are all fine). ${done(st.article)}<br>
      ${st.article ? `<span class="small muted">${esc(st.article)} · round ${st.round} · ${files} file${files === 1 ? "" : "s"} in it</span><br>` : ""}
      <button class="b ghost" id="st-folder">${st.article ? "Open folder" : "Create folder and open it"}</button></li>
    <li><b>Process</b>: Revigil prepares the files (text, tables, figure resolution) and starts the checks and the local AI reading on this computer. You read and write the review. ${done(st.prepared)}<br>
      <button class="b" id="st-proc" ${st.article && files ? "" : "disabled"}>Process</button>
      ${!st.article ? `<span class="small muted">Create the folder first.</span>` : !files ? `<span class="small muted">The folder is empty: copy the files in, then <a href="#" id="st-refresh">refresh</a>.</span>` : ""}</li>
    <li><b>Submit</b> the finished review (<code>review.docx</code> in the round folder) on the journal's site. ${done(st.review)}
      Revigil sees the journal's "thank you" e-mail and moves the manuscript on.</li>
  </ol>
  <p class="small">Turned it down? <button class="b ghost small" id="st-decline">I declined</button></p>
  <div id="st-msg"></div>`;
  $("#st-decline").onclick = async () => { dlg.close(); await markDeclined(key, true); };
  const msg = t => $("#st-msg").innerHTML = `<p class="note">${esc(t)}</p>`;
  const run = async (btn, path, label) => {
    btn.disabled = true; const t = btn.textContent; btn.textContent = label;
    try { const r = await api(path, { key }); if (r.message) msg(r.message); return r; }
    catch (e) { msg(e.message); }
    finally { btn.disabled = false; btn.textContent = t; }
  };
  body.querySelectorAll("[data-copy]").forEach(b => b.onclick = async () => {
    const t = $("#" + b.dataset.copy).textContent;
    try { await navigator.clipboard.writeText(t); } catch (e) { const r = document.createRange(); r.selectNodeContents($("#" + b.dataset.copy)); getSelection().removeAllRanges(); getSelection().addRange(r); document.execCommand("copy"); }
    b.textContent = "Copied"; setTimeout(() => b.textContent = "Copy", 1500);
  });
  $("#st-open").onclick = () => run($("#st-open"), "/api/intake/open", "Opening...");
  $("#st-folder").onclick = async () => { const r = await run($("#st-folder"), "/api/intake/folder", "Creating..."); if (r) { OV = null; openSteps(key); } };
  $("#st-proc").onclick = async () => {
    const cs = (await api("/api/cloud/status")).providers;
    let body = { key };
    if (Object.values(cs).some(p => p.agent_ready) && confirm("Also open this article in an AI app (Claude Code, Codex, ...)?\n\nOK: you choose the app and confirm that the journal allows it.\nCancel: local AI only; the manuscript stays on this computer.")) {
      $("#popup").close();
      const c = await appConsent(st.journal || "");
      if (!c) { openSteps(key); return; }
      body = { key, agent: c.agent, confirm: c.confirm };
      await openSteps(key);
    }
    const btn = $("#st-proc"); btn.disabled = true; btn.textContent = "Preparing files...";
    try { const r = await api("/api/intake/process", body); OV = null; setTimeout(() => openSteps(key).then(() => msg(r.message)), 300); }
    catch (e) { msg(e.message); btn.disabled = false; btn.textContent = "Process"; }
  };
  if ($("#st-refresh")) $("#st-refresh").onclick = e => { e.preventDefault(); openSteps(key); };
  $("#popup form button").textContent = "Close";
  if (!dlg.open) dlg.showModal();
}

function show365(domain) {
  $("#popup form button").textContent = "OK, got it";
  const dlg = $("#popup");
  $("#popup-body").innerHTML = `<h3>${esc(domain)} is a Microsoft 365 mailbox</h3>
  <p>Most Microsoft 365 organisations switch off password logins for IMAP and SMTP (Microsoft retired "basic authentication").
  If so, Revigil cannot log in with your password, even if it is correct, and the test will say the login failed.</p>
  <p><b>What you can do:</b></p>
  <ol>
    <li><b>Try it first.</b> Save the mailbox; some organisations still allow IMAP (sometimes with an app password from
      My Account → Security info).</li>
    <li><b>Forward review e-mails to a Gmail account</b> that Revigil watches: in Outlook, add a rule
      "from contains editorialmanager.com, manuscriptcentral.com, elsevier.com, springernature.com ... → forward to your Gmail".
      Your organisation may block forwarding outside; then ask IT.</li>
    <li><b>Ask your IT</b> to allow IMAP for your account, or to approve an app with OAuth access.</li>
  </ol>
  <p><b>Web of Science:</b> receipts are then forwarded from the Gmail account, so add that Gmail address to your Web of Science profile
  (Profile → Settings → E-mail addresses), or Web of Science cannot credit the review.</p>
  <p class="small"><a href="#help/m365" onclick="document.getElementById('popup').close()">More help with work mailboxes</a></p>`;
  if (dlg.showModal) dlg.showModal(); else alert(`${domain} is a Microsoft 365 mailbox: password logins are often blocked.`);
}

// #settings, #help/gmail, #articles/<id>, #popup365 open that place directly (used by Help links and screenshots)
const TABS = ["overview", "articles", "mail", "skill", "settings", "help"];
function fromHash() {
  const [tab, arg] = decodeURIComponent(location.hash.slice(1)).split("/");
  if (tab === "popup365") { show("settings"); show365("example.org"); return true; }
  if (tab === "cloudsetup" || tab === "cloudconfirm") {      // used by the help pages and screenshots
    show("settings");
    api("/api/cloud/status").then(cs => {
      const p = cs.providers[arg] || cs.providers.claude;
      if (tab === "cloudsetup") cloudSetup(arg in cs.providers ? arg : "claude", p, cs.phrase); else cloudConfirm(p, "Example Journal");
    });
    return true;
  }
  if (TABS.includes(tab)) { show(tab, arg); return true; }
  return false;
}
window.addEventListener("hashchange", fromHash);
let start = "overview";
try { start = localStorage.getItem("revigil-tab") || "overview"; } catch (e) { }
showAgreement().then(() => { if (!fromHash()) show(TABS.includes(start) ? start : "overview"); });
