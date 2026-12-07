// The settings page. It edits one settings file at a time (yours, or this project's) as a draft in memory;
// the server checks every draft with the same code routing uses, and nothing is written until Save.
"use strict";

// ------------------------------------------------------------------------------------------ helpers

const $ = (sel, root = document) => root.querySelector(sel);

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key === "vars") for (const [k, v] of Object.entries(value)) el.style.setProperty(k, v);
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) el.append(kid);
  return el;
}

const clone = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));
const canon = (v) =>
  JSON.stringify(v ?? null, (_, x) =>
    x && typeof x === "object" && !Array.isArray(x) ? Object.fromEntries(Object.keys(x).sort().map((k) => [k, x[k]])) : x,
  );
const pct = (x) => `${Math.round(x * 100)}%`;
const two = (x) => (Math.round(x * 100) / 100).toFixed(2);
const money = (x) => `$${Number.isInteger(Number(x)) ? Number(x) : Number(x).toFixed(2)}`;
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

async function api(path, body) {
  const options =
    body === undefined
      ? {}
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let res;
  try {
    res = await fetch(path, options);
  } catch (err) {
    serverGone();
    throw err;
  }
  let data = {};
  try {
    data = await res.json();
  } catch {
    /* an empty or non-JSON reply */
  }
  if (!res.ok) {
    const err = new Error(data.error || `The request failed (${res.status})`);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

// ------------------------------------------------------------------------------------------ words

const TYPE_LABELS = {
  frontend_ui: "Frontend and UI",
  backend_logic: "Backend logic",
  debugging: "Debugging",
  testing: "Testing",
  devops_shell: "DevOps and shell",
  data_sql: "Data and SQL",
  ml_data_science: "ML and data science",
  security: "Security",
  architecture_planning: "Architecture and planning",
  code_explain_review: "Explaining and reviewing code",
  agent_tool_use: "Agent and tool use",
  math_quant: "Maths and quantitative",
  reasoning: "Reasoning",
  science_engineering: "Science and engineering",
  medical_health: "Medical and health",
  law_finance: "Law and finance",
  general_knowledge: "General knowledge",
  writing_editing: "Writing and editing",
  summarization: "Summarising",
  translation: "Translation",
  extraction_classification: "Extraction and classification",
  creative: "Creative writing",
  conversation: "Conversation",
  other: "Other",
};
const typeLabel = (name) => TYPE_LABELS[name] || name.replace(/_/g, " ");

const KEY_LABELS = {
  tiers: "the line",
  types: "type settings",
  default_model: "the model for unsure prompts",
  unsure: "what happens when unsure",
};

function layerLabel(label) {
  if (!label) return "the built-in defaults";
  if (label.startsWith("profile ")) return `the ${profileLabel(label.slice(8))} profile`;
  return (
    {
      defaults: "the built-in defaults",
      "user config": "your settings",
      "project config": "this project",
      environment: "an IMR_ environment variable",
      flags: "a command-line flag",
    }[label] || label
  );
}

const SCOPE_LAYER = { user: "user config", project: "project config" };
const LAYERS_ABOVE = {
  user: ["project config", "environment", "flags"],
  project: ["environment", "flags"],
};

function costWords(cost) {
  if (cost === null || cost === undefined) return "Cost unknown: a model on the line has no price";
  const diff = Math.round((1 - cost) * 100);
  if (diff === 0) return "About the same as sending everything to Opus";
  return diff > 0 ? `${diff}% less than sending everything to Opus` : `${-diff}% more than sending everything to Opus`;
}

// ------------------------------------------------------------------------------------------ state

const S = {
  scope: "user",
  page: {}, // the server's state, per scope
  draft: {}, // the file's content as edited here, per scope
  saved: {}, // the file's content on disk, per scope
  base: {}, // the fingerprint of the file as read, per scope
  check: null, // the server's check of the current draft
  effective: null, // the last good check's settings
  inherited: null, // the last good check's "without this file"
  models: [],
  types: [],
  profiles: [],
  log: { enabled: false, count: 0 },
  files: {},
  examples: null,
  examplesNote: "Scoring the sample prompts…",
  line: { models: [], bounds: [0, 100] },
  activeHandle: null,
  tried: "",
  closeArmed: false,
  seq: 0,
};

const dark = window.matchMedia("(prefers-color-scheme: dark)");

function model(name) {
  return S.models.find((m) => m.name === name) || { name, label: name, colour: "#8a919c", colour_dark: "#7d8590" };
}

function colour(name) {
  const m = model(name);
  return dark.matches ? m.colour_dark : m.colour;
}

// White or near-black, whichever reads better on the fill (the same two in both themes). Each model's
// fill gives one of the two at least 4.5:1 (a browser test checks).
function textOn(hex) {
  const lin = (c) => {
    const v = parseInt(c, 16) / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex);
  if (!m) return "#ffffff";
  const L = 0.2126 * lin(m[1]) + 0.7152 * lin(m[2]) + 0.0722 * lin(m[3]);
  const nearBlack = 0.00237; // #06080b
  return (1.05 / (L + 0.05)) >= ((L + 0.05) / (nearBlack + 0.05)) ? "#ffffff" : "#06080b";
}

const draft = () => S.draft[S.scope];
const dirty = (scope = S.scope) => S.page[scope] && canon(S.draft[scope]) !== canon(S.saved[scope]);
const order = (name) => {
  const i = S.models.findIndex((m) => m.name === name);
  return i < 0 ? 1e9 : i;
};
const profileLabel = (name) => S.profiles.find((p) => p.name === name)?.label || name;

// ------------------------------------------------------------------------------------------ start

async function start() {
  bindStatic();
  const asked = new URLSearchParams(location.search).get("scope");
  try {
    await openScope(asked === "project" ? "project" : "user");
  } catch (err) {
    showFatal(err);
    return;
  }
  loadExamples();
}

async function openScope(scope) {
  if (!S.page[scope]) {
    const state = await api(`api/state?scope=${encodeURIComponent(scope)}`);
    takeState(scope, state);
  }
  S.scope = scope;
  const page = S.page[scope];
  useCheck(page.check?.ok ? page.check : null);
  if (!S.check && page.start?.ok) {
    S.effective = page.start.effective;
    S.inherited = page.start.inherited;
  }
  S.check = page.check;
  renderAll();
  if (dirty()) scheduleCheck(0);
}

function takeState(scope, state) {
  S.page[scope] = state;
  S.saved[scope] = clone(state.doc);
  S.draft[scope] = clone(state.doc);
  S.base[scope] = state.base;
  S.models = state.models;
  S.types = state.types;
  S.profiles = state.profiles;
  S.log = state.log;
  S.files = state.files;
}

function useCheck(check) {
  if (check?.ok) {
    S.effective = check.effective;
    S.inherited = check.inherited;
  }
}

async function loadExamples() {
  try {
    const res = await api("api/examples", {});
    S.examples = res.examples;
    S.examplesNote = "";
  } catch (err) {
    S.examples = null;
    S.examplesNote =
      err.status === 503
        ? "Sample prompts show here once the model is downloaded: run imr download, then reload this page."
        : `The sample prompts could not be scored: ${err.message}`;
  }
  renderDots();
  renderSamples();
  renderCallout();
}

// ------------------------------------------------------------------------------------------ checking

let checkTimer = null;

function scheduleCheck(delay = 160) {
  clearTimeout(checkTimer);
  checkTimer = setTimeout(runCheck, delay);
}

async function runCheck() {
  clearTimeout(checkTimer);
  const seq = ++S.seq;
  const scope = S.scope;
  let res;
  try {
    res = await api("api/check", { scope, doc: draft() });
  } catch (err) {
    if (err.status) res = { ok: false, problems: err.data?.problems || [err.message] };
    else return;
  }
  if (seq !== S.seq || scope !== S.scope) return;
  S.check = res;
  useCheck(res);
  renderAfterCheck();
  if (S.tried) runTry(false);
}

// An edit to the draft: change it, redraw what it touches, and check it.
function edit(change, redraw = []) {
  change(draft());
  S.closeArmed = false;
  for (const fn of redraw) fn();
  renderSavebar();
  renderScope();
  scheduleCheck();
}

// ------------------------------------------------------------------------------------------ rendering

function renderAll() {
  renderScope();
  renderFile();
  renderShadowed();
  renderProfiles();
  buildLine();
  renderMix();
  renderSamples();
  renderTypes();
  renderRules();
  renderFallbacks();
  renderRecent();
  renderSavebar();
}

function renderAfterCheck() {
  renderShadowed();
  renderProfiles();
  renderMix();
  keepFocus($("#types"), renderTypes);
  renderRulesNote();
  keepFocus($("#fallbacks"), renderFallbacks);
  renderRecent();
  renderSavebar();
}

// Redraw a part of the page without losing the place of someone using the keyboard.
function keepFocus(root, render) {
  const active = document.activeElement;
  const key = active && root.contains(active) ? active.dataset.focus : null;
  render();
  if (key) root.querySelector(`[data-focus="${CSS.escape(key)}"]`)?.focus();
}

function renderScope() {
  for (const button of document.querySelectorAll(".scope button")) {
    const scope = button.dataset.scope;
    button.setAttribute("aria-checked", String(scope === S.scope));
    button.tabIndex = scope === S.scope ? 0 : -1;
    button.classList.toggle("dirty", Boolean(dirty(scope)));
    button.title = dirty(scope) ? "Unsaved changes" : "";
  }
}

function renderFile() {
  const file = S.files[S.scope];
  const page = S.page[S.scope];
  const el = $("#file");
  if (!page.readable) {
    el.textContent = `${file.path} can't be read, so this page can't change it. Fix the file, then reload this page.`;
    return;
  }
  if (S.scope === "project") {
    el.textContent = file.exists
      ? `Saved in ${file.path}. A project's file can change routing only; it applies to anyone working in this folder.`
      : `This project has no settings file yet. Saving creates ${file.path}. A project's file can change routing only.`;
  } else {
    el.textContent = file.exists ? `Saved in ${file.path}` : `Not saved yet. Saving creates ${file.path}`;
  }
}

function renderShadowed() {
  const el = $("#shadowed");
  const origin = S.effective?.origin || {};
  const above = LAYERS_ABOVE[S.scope];
  const names = { profile: "the profile", tiers: "the line", types: "type settings", rules: "rules", fallbacks: "fallbacks" };
  const hidden = Object.entries(origin).filter(([key, layer]) => above.includes(layer) && names[key]);
  if (!hidden.length) {
    el.hidden = true;
    return;
  }
  const byLayer = {};
  for (const [key, layer] of hidden) (byLayer[layer] ||= []).push(names[key]);
  el.textContent = Object.entries(byLayer)
    .map(([layer, keys]) => `${capital(layerLabel(layer))} ${layer === "environment" ? "sets" : "set"} ${list(keys)}, so changes to ${keys.length > 1 ? "them" : "it"} here don't apply in this folder.`)
    .join(" ");
  el.hidden = false;
}

const capital = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const list = (items) => (items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`);

// ------------------------------------------------------------------------------------------ profiles

function renderProfiles() {
  const root = $("#profiles");
  const current = S.effective?.profile;
  root.replaceChildren(
    ...S.profiles.map((p) =>
      h(
        "button",
        {
          type: "button",
          class: "profile",
          role: "radio",
          "aria-checked": String(p.name === current),
          tabindex: p.name === current ? "0" : "-1",
          "data-profile": p.name,
          onclick: () => chooseProfile(p.name),
          onkeydown: (e) => arrowKeys(e, root, "[role=radio]"),
        },
        h("span", { class: "profile-name", text: p.label }),
        h("span", { class: "profile-summary", text: p.summary }),
        miniBar(p.mix),
        h("span", { class: "profile-cost", text: costWords(p.cost) }),
      ),
    ),
  );
  const custom = S.effective?.custom || {};
  const keys = Object.keys(custom);
  const el = $("#custom");
  if (!keys.length) {
    el.hidden = true;
    return;
  }
  const mine = keys.filter((k) => custom[k] === SCOPE_LAYER[S.scope]);
  el.replaceChildren(
    h(
      "span",
      { text: `Custom, based on ${profileLabel(current)}. Changed: ${list(keys.map((k) => `${KEY_LABELS[k] || k} (in ${layerLabel(custom[k])})`))}.` },
    ),
    mine.length
      ? h("button", { type: "button", class: "button", text: `Reset to ${profileLabel(current)}`, onclick: resetToProfile })
      : null,
  );
  el.hidden = false;
}

function chooseProfile(name) {
  edit(
    (d) => {
      d.profile = name;
      delete d.tiers; // the line follows the profile you chose; type settings stay
    },
    [buildLine],
  );
  // the radio state follows the check; show the choice at once
  for (const b of document.querySelectorAll(".profile")) b.setAttribute("aria-checked", String(b.dataset.profile === name));
}

function resetToProfile() {
  edit(
    (d) => {
      for (const key of Object.keys(KEY_LABELS)) delete d[key];
    },
    [buildLine, renderTypes],
  );
}

function miniBar(mix, tall = false) {
  const entries = Object.entries(mix || {}).filter(([, v]) => v > 0).sort((a, b) => order(a[0]) - order(b[0]));
  const bar = h("div", { class: `minibar${tall ? " tall" : ""}`, role: "img", "aria-label": entries.map(([m, v]) => `${m} ${pct(v)}`).join(", ") });
  for (const [m, v] of entries) bar.append(h("span", { vars: { "--c": colour(m), "flex-basis": `${v * 100}%` }, title: `${m} ${pct(v)}` }));
  return bar;
}

function legend(mix) {
  const entries = Object.entries(mix || {}).filter(([, v]) => v > 0).sort((a, b) => order(a[0]) - order(b[0]));
  return h("div", { class: "mix-legend" }, entries.map(([m, v]) => h("span", { vars: { "--c": colour(m) }, text: `${m} ${pct(v)}` })));
}

// ------------------------------------------------------------------------------------------ the line

function toShares(tiers) {
  if (!Array.isArray(tiers) || !tiers.length) return [];
  if ("share" in tiers[0]) return tiers.map((t) => ({ model: t.model, share: Number(t.share) }));
  let below = 0;
  return tiers.map((t, i) => {
    const upto = i === tiers.length - 1 ? 1 : Number(t.upto);
    const share = upto - below;
    below = upto;
    return { model: t.model, share };
  });
}

// The tiers this file has, or the ones it would follow without its own.
function lineTiers() {
  const own = draft()?.tiers;
  if (Array.isArray(own) && own.length) return toShares(own);
  return S.inherited?.tiers || S.effective?.tiers || [];
}

function readLine() {
  const tiers = lineTiers();
  const bounds = [0];
  let acc = 0;
  tiers.forEach((t, i) => {
    acc = i === tiers.length - 1 ? 100 : Math.min(99, acc + Math.round(t.share * 100));
    bounds.push(acc);
  });
  S.line = { models: tiers.map((t) => t.model), bounds: tiers.length ? bounds : [0, 100] };
}

// Write the line into the draft, as shares in whole percents (or as lines, if the file used lines).
function writeLine() {
  const { models, bounds } = S.line;
  const d = draft();
  const asLines = Array.isArray(d.tiers) && d.tiers[0] && "upto" in d.tiers[0];
  const tiers = models.map((m, i) =>
    asLines ? { model: m, upto: bounds[i + 1] / 100 } : { model: m, share: (bounds[i + 1] - bounds[i]) / 100 },
  );
  const inherited = (S.inherited?.tiers || []).map((t) => ({ model: t.model, share: Math.round(t.share * 100) / 100 }));
  const same = !asLines && canon(tiers) === canon(inherited);
  if (same) delete d.tiers;
  else d.tiers = tiers;
}

function buildLine() {
  readLine();
  const { models } = S.line;
  const bar = $("#bar");
  bar.setAttribute("role", "img");
  bar.replaceChildren(
    ...models.map((m) => {
      const c = colour(m);
      return h("div", { class: "seg", vars: { "--c": c, "--t": textOn(c) } }, h("span", { class: "seg-name", text: m }), h("span", { class: "seg-share" }));
    }),
  );
  $("#handles").replaceChildren(...models.slice(0, -1).map((_, i) => makeHandle(i)));
  renderRuler();
  renderTierTable();
  renderAddModel();
  layoutLine();
  renderDots();
  renderSamples();
}

function makeHandle(i) {
  const { models } = S.line;
  const el = h(
    "div",
    {
      class: "handle",
      role: "slider",
      tabindex: "0",
      "aria-label": `Line between ${models[i]} and ${models[i + 1]}`,
      "aria-valuemin": "0",
      "aria-valuemax": "1",
      "aria-orientation": "horizontal",
      "data-handle": String(i),
    },
    h("span", { class: "handle-value" }),
  );
  el.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    el.setPointerCapture(e.pointerId);
    el.focus();
    el.classList.add("active");
    S.activeHandle = i;
    renderCallout();
  });
  el.addEventListener("pointermove", (e) => {
    if (!el.hasPointerCapture(e.pointerId)) return;
    const rect = $("#bar").getBoundingClientRect();
    moveLine(i, Math.round(((e.clientX - rect.left) / rect.width) * 100));
  });
  const end = (e) => {
    if (!el.hasPointerCapture(e.pointerId)) return;
    el.releasePointerCapture(e.pointerId);
    el.classList.remove("active");
    commitLine();
  };
  el.addEventListener("pointerup", end);
  el.addEventListener("pointercancel", end);
  el.addEventListener("focus", () => {
    S.activeHandle = i;
    renderCallout();
  });
  el.addEventListener("blur", () => {
    if (S.activeHandle === i) S.activeHandle = null;
    renderCallout();
  });
  el.addEventListener("keydown", (e) => {
    const at = S.line.bounds[i + 1];
    const step = e.shiftKey ? 5 : 1;
    const to = {
      ArrowLeft: at - step,
      ArrowDown: at - step,
      ArrowRight: at + step,
      ArrowUp: at + step,
      PageDown: at - 10,
      PageUp: at + 10,
      Home: 0,
      End: 100,
    }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    moveLine(i, to);
    commitLine();
  });
  return el;
}

// Move line i (between model i and i+1) to `to` hundredths, keeping every model at least 1%.
function moveLine(i, to) {
  const b = S.line.bounds;
  const value = Math.max(b[i] + 1, Math.min(b[i + 2] - 1, to));
  if (value === b[i + 1]) return;
  b[i + 1] = value;
  layoutLine();
}

function commitLine() {
  edit(writeLine);
}

function layoutLine() {
  const { models, bounds } = S.line;
  const segs = $("#bar").children;
  models.forEach((m, i) => {
    const seg = segs[i];
    const width = bounds[i + 1] - bounds[i];
    const leftGap = i > 0 ? 1 : 0;
    const rightGap = i < models.length - 1 ? 1 : 0;
    seg.style.left = `calc(${bounds[i]}% + ${leftGap}px)`;
    seg.style.width = `calc(${width}% - ${leftGap + rightGap}px)`;
    seg.querySelector(".seg-share").textContent = `${width}%`;
    // a stretch too narrow for its name prints none; the table and the bar's label still name it
    seg.classList.toggle("narrow", (width / 100) * barWidth() < 58);
  });
  $("#bar").setAttribute(
    "aria-label",
    models.map((m, i) => `${m} takes scores ${two(bounds[i] / 100)} to ${two(bounds[i + 1] / 100)} (${bounds[i + 1] - bounds[i]}%)`).join("; "),
  );
  for (const el of $("#handles").children) {
    const i = Number(el.dataset.handle);
    const v = bounds[i + 1];
    el.style.left = `${v}%`;
    el.querySelector(".handle-value").textContent = two(v / 100);
    el.setAttribute("aria-valuenow", two(v / 100));
    el.setAttribute("aria-valuetext", `${two(v / 100)}: ${models[i]} below, ${models[i + 1]} above`);
  }
  for (const row of $("#tiers tbody").children) {
    const i = Number(row.dataset.index);
    row.querySelector(".range").textContent = `${two(bounds[i] / 100)} to ${two(bounds[i + 1] / 100)}`;
    row.querySelector(".share").textContent = `${bounds[i + 1] - bounds[i]}%`;
  }
  colourDots();
  renderCallout();
}

function renderRuler() {
  const ruler = $("#ruler");
  const ticks = [];
  for (let i = 0; i <= 10; i += 1) ticks.push(h("div", { class: "tick", vars: { left: `${i * 10}%` } }, i % 2 === 0 ? h("span", { text: (i / 10).toFixed(1) }) : null));
  const bands = ["trivial", "simple", "moderate", "hard", "expert"].map((name, i) =>
    h("span", { class: "band-name", vars: { left: `${i * 20 + 10}%` }, text: name }),
  );
  ruler.replaceChildren(...ticks, ...bands);
}

function modelAt(score) {
  const { models, bounds } = S.line;
  const at = score * 100;
  for (let i = 0; i < models.length; i += 1) if (at <= bounds[i + 1]) return models[i];
  return models.at(-1);
}

function renderDots() {
  const root = $("#dots");
  if (!S.examples) {
    root.replaceChildren();
    root.style.height = "0px";
    return;
  }
  const rows = [];
  const minGap = (13 / barWidth()) * 100; // dots 10px wide, 3px apart, at any width
  const dots = S.examples.map((e, i) => {
    const x = e.score * 100;
    let row = rows.findIndex((last) => x - last >= minGap);
    if (row < 0) {
      rows.push(x);
      row = rows.length - 1;
    } else rows[row] = x;
    const dot = h("span", { class: "dot", "data-example": String(i), vars: { left: `${x}%`, top: `${8 + row * 13}px` } });
    dot.addEventListener("pointerenter", () => showTip(dot, e));
    dot.addEventListener("pointerleave", hideTip);
    return dot;
  });
  root.style.height = `${18 + rows.length * 13}px`;
  root.replaceChildren(...dots);
  colourDots();
}

function colourDots() {
  if (!S.examples) return;
  for (const dot of $("#dots").children) {
    const e = S.examples[Number(dot.dataset.example)];
    dot.style.setProperty("--c", colour(modelAt(e.score)));
  }
}

function showTip(dot, example) {
  const tip = $("#tip");
  tip.textContent = `${example.text} (${two(example.score)}, ${modelAt(example.score)})`;
  const figure = $("#figure").getBoundingClientRect();
  const r = dot.getBoundingClientRect();
  tip.style.left = `${Math.min(Math.max(r.left - figure.left + 5, 160), figure.width - 160)}px`;
  tip.style.top = `${r.bottom - figure.top}px`;
  tip.hidden = false;
}

function hideTip() {
  $("#tip").hidden = true;
}

// What the active line separates: the sample prompts just below and just above it.
function renderCallout() {
  const el = $("#callout");
  for (const dot of $("#dots").children) dot.classList.remove("near");
  const i = S.activeHandle;
  const { models, bounds } = S.line;
  if (i === null || i === undefined || i >= models.length - 1) {
    el.textContent =
      models.length > 1
        ? "Drag a line, or select it and use the arrow keys (hold Shift for bigger steps)."
        : "Add a second model to split the line between them.";
    if (S.examplesNote) el.append(" ", S.examplesNote);
    return;
  }
  const v = bounds[i + 1] / 100;
  const parts = [h("b", { text: `${models[i]} up to ${two(v)}, ${models[i + 1]} above.` })];
  if (S.examples) {
    const below = [...S.examples].reverse().find((e) => e.score <= v && e.score > bounds[i] / 100);
    const above = S.examples.find((e) => e.score > v && e.score <= bounds[i + 2] / 100);
    if (below) parts.push(" Just below, ", models[i], " takes ", h("q", { text: below.text }), ` (${two(below.score)}).`);
    if (above) parts.push(" Just above, ", models[i + 1], " takes ", h("q", { text: above.text }), ` (${two(above.score)}).`);
    if (!below && !above) parts.push(" No sample prompt sits next to this line.");
    for (const e of [below, above]) {
      if (!e) continue;
      const idx = S.examples.indexOf(e);
      $(`#dots [data-example="${idx}"]`)?.classList.add("near");
    }
  }
  el.replaceChildren(...parts);
}

function renderTierTable() {
  const { models } = S.line;
  const body = $("#tiers tbody");
  body.replaceChildren(
    ...models.map((m, i) => {
      const info = model(m);
      const choices = S.models.filter((x) => x.name === m || !models.includes(x.name));
      const select = h(
        "select",
        { "aria-label": `Model ${i + 1} on the line`, "data-focus": `tier-${i}`, onchange: (e) => swapModel(i, e.target.value) },
        choices.map((x) => h("option", { value: x.name, selected: x.name === m, text: x.name })),
      );
      if (!S.models.some((x) => x.name === m)) select.prepend(h("option", { value: m, selected: true, text: m }));
      const price = info.price ? `${money(info.price.input)} / ${money(info.price.output)}` : "no price";
      return h(
        "tr",
        { "data-index": String(i) },
        h("td", {}, h("span", { class: "swatch", vars: { "--c": colour(m) } })),
        h("td", {}, select),
        h("td", { class: "range" }),
        h("td", { class: "num share" }),
        h("td", { class: "num", text: price }),
        h(
          "td",
          {},
          h("button", {
            type: "button",
            class: "icon-button",
            "aria-label": `Remove ${m} from the line`,
            title: `Remove ${m}`,
            "data-focus": `remove-${i}`,
            disabled: models.length < 2,
            text: "✕",
            onclick: () => removeModel(i),
          }),
        ),
      );
    }),
  );
}

function renderAddModel() {
  const select = $("#add-model");
  const free = S.models.filter((m) => !S.line.models.includes(m.name));
  select.replaceChildren(
    h("option", { value: "", text: free.length ? "Choose a model" : "Every model is on the line" }),
    ...free.map((m) => {
      const price = m.price ? `${money(m.price.input)} in, ${money(m.price.output)} out per million tokens` : "no price";
      const context = m.context ? `, holds ${m.context >= 1e6 ? `${m.context / 1e6}M` : `${Math.round(m.context / 1000)}K`} tokens` : "";
      return h("option", { value: m.name, text: `${m.name}: ${price}${context}` });
    }),
  );
  select.disabled = !free.length;
}

function addModel(name) {
  const { models, bounds } = S.line;
  let j = models.findIndex((m) => order(m) > order(name));
  if (j < 0) j = models.length;
  // the new model takes half of its weaker neighbour's stretch, or of its stronger one at the bottom
  const k = j > 0 ? j - 1 : 0;
  if (bounds[k + 1] - bounds[k] < 2) {
    toast(`Make ${models[k]}'s stretch wider first: there is no room to split it.`);
    return;
  }
  const mid = Math.round((bounds[k] + bounds[k + 1]) / 2);
  if (j > 0) {
    bounds.splice(j, 0, mid);
    models.splice(j, 0, name);
  } else {
    bounds.splice(1, 0, mid);
    models.unshift(name);
  }
  writeAndRebuild();
}

function removeModel(i) {
  const { models, bounds } = S.line;
  if (models.length < 2) return;
  bounds.splice(i > 0 ? i : 1, 1);
  models.splice(i, 1);
  writeAndRebuild();
  $("#tiers tbody select")?.focus();
}

function swapModel(i, name) {
  S.line.models[i] = name;
  writeAndRebuild();
  $(`#tiers [data-focus="tier-${i}"]`)?.focus();
}

function writeAndRebuild() {
  const keep = { models: [...S.line.models], bounds: [...S.line.bounds] };
  edit(() => {
    S.line = keep;
    writeLine();
  });
  buildLine();
}

// ------------------------------------------------------------------------------------------ mix and samples

function renderMix() {
  const root = $("#mix");
  const eff = S.effective;
  if (!eff) {
    root.replaceChildren();
    return;
  }
  root.replaceChildren(
    h("p", { class: "cost", text: costWords(eff.cost) }, h("small", { text: "For an even mix of prompts (every type, every level) with your type settings, at list prices, with 3 input tokens for each output token." })),
    miniBar(eff.mix, true),
    legend(eff.mix),
  );
}

function renderSamples() {
  const note = $("#samples-note");
  const body = $("#samples tbody");
  if (!S.examples) {
    note.textContent = S.examplesNote;
    body.replaceChildren();
    return;
  }
  note.textContent = "Placed by score only. A type setting or a rule can still send a prompt elsewhere; try one on the right to see the whole decision.";
  body.replaceChildren(
    ...S.examples.map((e) =>
      h(
        "tr",
        {},
        h("td", { text: e.text }),
        h("td", { class: "num", text: two(e.score) }),
        h("td", {}, h("span", { class: "swatch", vars: { "--c": colour(modelAt(e.score)) } }), ` ${modelAt(e.score)}`),
      ),
    ),
  );
}

// ------------------------------------------------------------------------------------------ types

const KINDS = [
  ["follow", "Follows the line"],
  ["always", "Always"],
  ["min", "At least"],
  ["max", "At most"],
  ["between", "Between"],
  ["own", "Its own line"],
];

function kindOf(setting) {
  if (!setting) return "follow";
  if (setting.tiers) return "own";
  if (setting.model) return "always";
  if (setting.min_model && setting.max_model) return "between";
  if (setting.min_model) return "min";
  if (setting.max_model) return "max";
  return "follow";
}

function typeSetting(name) {
  const own = draft()?.types?.[name];
  if (own !== undefined) return { setting: own, from: own ? SCOPE_LAYER[S.scope] : null };
  const inherited = S.inherited?.types?.[name] ?? null;
  return { setting: inherited, from: inherited ? S.inherited.type_origin?.[name] : null };
}

function setType(name, setting) {
  edit((d) => {
    const inherited = S.inherited?.types?.[name] ?? null;
    d.types = { ...(d.types || {}) };
    if (canon(setting) === canon(inherited)) delete d.types[name];
    else d.types[name] = setting;
    if (!Object.keys(d.types).length) delete d.types;
  });
  keepFocus($("#types"), renderTypes);
}

const pick = (...names) => names.find((n) => S.models.some((m) => m.name === n)) || S.models.at(-1)?.name;

function defaultSetting(kind, current) {
  const low = current?.min_model || current?.model || pick("sonnet");
  const high = current?.max_model || current?.model || pick("opus");
  return {
    follow: null,
    always: { model: current?.model || current?.min_model || pick("opus") },
    min: { min_model: low },
    max: { max_model: high },
    between: { min_model: low, max_model: order(high) >= order(low) ? high : low },
  }[kind];
}

function modelSelect(value, label, focus, onchange) {
  return h(
    "select",
    { "aria-label": label, "data-focus": focus, onchange: (e) => onchange(e.target.value) },
    S.models.map((m) => h("option", { value: m.name, selected: m.name === value, text: m.name })),
  );
}

function renderTypes() {
  const root = $("#types");
  const query = $("#type-search").value.trim().toLowerCase();
  const setOnly = $("#type-set-only").checked;
  const groups = {};
  for (const t of S.types) {
    const { setting, from } = typeSetting(t.name);
    const text = `${typeLabel(t.name)} ${t.name} ${t.description}`.toLowerCase();
    if (query && !text.includes(query)) continue;
    if (setOnly && !setting) continue;
    (groups[t.group] ||= []).push(typeRow(t, setting, from));
  }
  const parts = Object.entries(groups).map(([group, rows]) => h("div", { class: "group" }, h("h3", { text: group }), rows));
  root.replaceChildren(...(parts.length ? parts : [h("p", { class: "empty", text: setOnly && !query ? "No type has a setting yet. Every type follows the line." : "No type matches." })]));
}

function typeRow(t, setting, from) {
  const kind = kindOf(setting);
  const name = typeLabel(t.name);
  const kindSelect = h(
    "select",
    {
      "aria-label": `${name}: which model`,
      "data-focus": `type-${t.name}`,
      onchange: (e) => setType(t.name, defaultSetting(e.target.value, setting)),
    },
    KINDS.filter(([k]) => k !== "own" || kind === "own").map(([k, label]) => h("option", { value: k, selected: k === kind, text: label })),
  );
  const controls = [kindSelect];
  if (kind === "always")
    controls.push(modelSelect(setting.model, `${name}: always this model`, `type-${t.name}-model`, (v) => setType(t.name, { model: v })));
  if (kind === "min")
    controls.push(modelSelect(setting.min_model, `${name}: at least this model`, `type-${t.name}-min`, (v) => setType(t.name, { min_model: v })));
  if (kind === "max")
    controls.push(modelSelect(setting.max_model, `${name}: at most this model`, `type-${t.name}-max`, (v) => setType(t.name, { max_model: v })));
  if (kind === "between")
    controls.push(
      modelSelect(setting.min_model, `${name}: at least this model`, `type-${t.name}-min`, (v) => setType(t.name, { ...setting, min_model: v })),
      h("span", { class: "none", text: "and" }),
      modelSelect(setting.max_model, `${name}: at most this model`, `type-${t.name}-max`, (v) => setType(t.name, { ...setting, max_model: v })),
    );
  if (kind === "own")
    controls.push(h("span", { class: "none", text: toShares(setting.tiers).map((x) => `${x.model} ${pct(x.share)}`).join(", ") }));
  const note = from && from !== SCOPE_LAYER[S.scope] ? h("span", { class: "type-from", text: `From ${layerLabel(from)}` }) : null;
  return h(
    "div",
    { class: `type${setting ? " set" : ""}` },
    h("div", {}, h("div", { class: "type-name", text: name }), h("div", { class: "type-desc", text: t.description }), note),
    h("div", { class: "type-control" }, controls),
  );
}

// ------------------------------------------------------------------------------------------ rules

const RULE_KINDS = [
  ["model", "Always"],
  ["min", "At least"],
  ["max", "At most"],
  ["between", "Between"],
];

function rulesNow() {
  const own = draft()?.rules;
  return clone(Array.isArray(own) ? own : S.inherited?.rules || []);
}

function setRules(change, redraw = true) {
  edit((d) => {
    const rules = rulesNow();
    change(rules);
    if (canon(rules) === canon(S.inherited?.rules || [])) delete d.rules;
    else d.rules = rules;
  });
  if (redraw) keepFocus($("#rules"), renderRules);
}

function ruleKind(rule) {
  if (rule.model) return "model";
  if (rule.min_model && rule.max_model) return "between";
  if (rule.max_model) return "max";
  return "min";
}

function renderRulesNote() {
  const el = $("#rules-inherited");
  const own = Array.isArray(draft()?.rules);
  const inherited = S.inherited?.rules || [];
  if (!own && inherited.length) {
    el.textContent =
      S.scope === "project"
        ? "These rules come from your settings. Changing them here gives this project its own list in their place."
        : "These rules come from the built-in defaults.";
    el.hidden = false;
  } else el.hidden = true;
}

function renderRules() {
  const rules = rulesNow();
  const root = $("#rules");
  root.replaceChildren(
    ...rules.map((rule, i) => {
      const kind = ruleKind(rule);
      const setKind = (k) =>
        setRules((rs) => {
          const r = rs[i];
          const low = r.min_model || r.model || pick("sonnet");
          const high = r.max_model || r.model || pick("opus");
          rs[i] = { match: r.match, ...{ model: { model: high }, min: { min_model: low }, max: { max_model: high }, between: { min_model: low, max_model: high } }[k] };
        });
      const models = [];
      if (kind === "model") models.push(modelSelect(rule.model, `Rule ${i + 1}: always this model`, `rule-${i}-model`, (v) => setRules((rs) => (rs[i].model = v))));
      if (kind === "min" || kind === "between")
        models.push(modelSelect(rule.min_model, `Rule ${i + 1}: at least this model`, `rule-${i}-min`, (v) => setRules((rs) => (rs[i].min_model = v))));
      if (kind === "between") models.push(h("span", { class: "none", text: "and" }));
      if (kind === "max" || kind === "between")
        models.push(modelSelect(rule.max_model, `Rule ${i + 1}: at most this model`, `rule-${i}-max`, (v) => setRules((rs) => (rs[i].max_model = v))));
      const input = h("input", {
        type: "text",
        value: rule.match,
        placeholder: "Words to find, such as migration",
        "aria-label": `Rule ${i + 1}: words to find`,
        "data-focus": `rule-${i}-match`,
        spellcheck: "false",
        autocomplete: "off",
      });
      input.addEventListener("input", () => {
        setRules((rs) => (rs[i].match = input.value), false);
        scheduleMatch(i, input.value);
      });
      const found = h("p", { class: "rule-found", id: `rule-found-${i}` });
      scheduleMatch(i, rule.match, 0);
      return h(
        "li",
        { class: "rule" },
        h(
          "div",
          { class: "rule-row" },
          input,
          h(
            "select",
            { "aria-label": `Rule ${i + 1}: what it does`, "data-focus": `rule-${i}-kind`, onchange: (e) => setKind(e.target.value) },
            RULE_KINDS.map(([k, label]) => h("option", { value: k, selected: k === kind, text: label })),
          ),
          models,
          h("button", { type: "button", class: "icon-button", "aria-label": `Move rule ${i + 1} up`, title: "Move up", "data-focus": `rule-${i}-up`, disabled: i === 0, text: "↑", onclick: () => moveRule(i, -1) }),
          h("button", { type: "button", class: "icon-button", "aria-label": `Move rule ${i + 1} down`, title: "Move down", "data-focus": `rule-${i}-down`, disabled: i === rules.length - 1, text: "↓", onclick: () => moveRule(i, 1) }),
          h("button", { type: "button", class: "icon-button", "aria-label": `Remove rule ${i + 1}`, title: "Remove", "data-focus": `rule-${i}-remove`, text: "✕", onclick: () => setRules((rs) => rs.splice(i, 1)) }),
        ),
        found,
      );
    }),
  );
  if (!rules.length) root.replaceChildren(h("li", { class: "empty", text: "No rules. Every prompt is routed by its score and type." }));
  renderRulesNote();
}

function moveRule(i, by) {
  setRules((rs) => {
    const [r] = rs.splice(i, 1);
    rs.splice(i + by, 0, r);
  });
  $(`#rules [data-focus="rule-${i + by}-${by < 0 ? "up" : "down"}"]`)?.focus();
}

const matchTimers = {};

function scheduleMatch(i, pattern, delay = 280) {
  clearTimeout(matchTimers[i]);
  matchTimers[i] = setTimeout(async () => {
    const el = $(`#rule-found-${i}`);
    if (!el) return;
    if (!pattern) {
      el.className = "rule-found";
      el.textContent = "Type the words this rule looks for.";
      return;
    }
    let res;
    try {
      res = await api("api/match", { pattern });
    } catch {
      return;
    }
    if ($(`#rule-found-${i}`) !== el) return;
    el.className = `rule-found${res.ok ? "" : " bad"}`;
    if (!res.ok) {
      el.textContent = res.error;
      return;
    }
    if (!res.count) {
      el.textContent = `Finds none of the ${res.checked} sample prompts.`;
      return;
    }
    const shown = res.matches.slice(0, 2);
    el.replaceChildren(
      `Finds ${res.count} of the ${res.checked} sample prompts, such as `,
      ...shown.flatMap((t, k) => [k ? " and " : "", h("q", { text: t })]),
      ".",
    );
  }, delay);
}

// ------------------------------------------------------------------------------------------ fallbacks

function fallbacksOf(name) {
  const own = draft()?.fallbacks;
  if (own && name in own) return [...(own[name] || [])];
  return [...(S.inherited?.fallbacks?.[name] || [])];
}

function setFallbacks(name, chain) {
  edit((d) => {
    const inherited = S.inherited?.fallbacks?.[name] || [];
    d.fallbacks = { ...(d.fallbacks || {}) };
    if (canon(chain) === canon(inherited)) delete d.fallbacks[name];
    else d.fallbacks[name] = chain;
    if (!Object.keys(d.fallbacks).length) delete d.fallbacks;
  });
  keepFocus($("#fallbacks"), renderFallbacks);
}

function renderFallbacks() {
  const root = $("#fallbacks");
  root.replaceChildren(
    ...S.models.map((m) => {
      const chain = fallbacksOf(m.name);
      const free = S.models.filter((x) => x.name !== m.name && !chain.includes(x.name));
      const chips = chain.map((f, i) =>
        h(
          "span",
          { class: "chip" },
          h("span", { class: "swatch", vars: { "--c": colour(f) } }),
          f,
          h("button", { type: "button", class: "icon-button", "aria-label": `Try ${f} earlier`, title: "Earlier", "data-focus": `fb-${m.name}-${f}-left`, disabled: i === 0, text: "‹", onclick: () => setFallbacks(m.name, swap(chain, i, i - 1)) }),
          h("button", { type: "button", class: "icon-button", "aria-label": `Try ${f} later`, title: "Later", "data-focus": `fb-${m.name}-${f}-right`, disabled: i === chain.length - 1, text: "›", onclick: () => setFallbacks(m.name, swap(chain, i, i + 1)) }),
          h("button", { type: "button", class: "icon-button", "aria-label": `Stop using ${f} for ${m.name}`, title: "Remove", "data-focus": `fb-${m.name}-${f}-remove`, text: "✕", onclick: () => setFallbacks(m.name, chain.filter((x) => x !== f)) }),
        ),
      );
      const add = free.length
        ? h(
            "select",
            { "aria-label": `Add a fallback for ${m.name}`, "data-focus": `fb-${m.name}-add`, onchange: (e) => e.target.value && setFallbacks(m.name, [...chain, e.target.value]) },
            h("option", { value: "", text: chain.length ? "Then…" : "Add a model" }),
            free.map((x) => h("option", { value: x.name, text: x.name })),
          )
        : null;
      return h(
        "div",
        { class: "fallback" },
        h("div", { class: "fallback-from" }, h("span", { class: "swatch", vars: { "--c": colour(m.name) } }), `If ${m.name} can't`),
        h("div", { class: "chain" }, chain.length ? [h("span", { class: "none", text: "use" }), ...chips] : h("span", { class: "none", text: "the error is passed on to you" }), add),
      );
    }),
  );
}

function swap(items, a, b) {
  const out = [...items];
  [out[a], out[b]] = [out[b], out[a]];
  return out;
}

// ------------------------------------------------------------------------------------------ recent prompts

function renderRecent() {
  const root = $("#recent");
  const recent = S.check?.ok ? S.check.recent : null;
  const logOn = S.log.enabled || draft()?.log?.enabled === true;
  if (recent) {
    const notes = [`Your last ${plural(recent.count, "prompt", "prompts")} from the decision log, each routed again on its own.`];
    if (recent.with_text < recent.count)
      notes.push(
        recent.with_text
          ? `Rules can only be checked on the ${recent.with_text} whose text the log kept.`
          : "The log keeps no prompt text, so rules are left out here.",
      );
    notes.push("In a conversation, follow-ups keep their task's model, so real routing can differ a little.");
    root.replaceChildren(
      h("p", { class: "hint", text: notes.join(" ") }),
      h(
        "div",
        { class: "recent-rows" },
        recentRow("As they went", recent.went, recent.went_cost),
        recentRow("With these settings", recent.draft, recent.cost),
      ),
    );
    return;
  }
  if (S.log.enabled) {
    root.replaceChildren(h("p", { class: "hint", text: "The decision log is on but holds no prompts yet. Use Claude Code with the router for a while, then come back to check these settings against your own prompts." }));
    return;
  }
  const parts = [h("p", { class: "hint", text: "Turn on the decision log to check these settings against your own prompts. It keeps each prompt's scores and the model it went to, not the prompt's text, and stays on this machine." })];
  if (logOn) parts.push(h("p", { class: "hint", text: "The log starts when you save." }));
  else if (S.scope === "user")
    parts.push(h("button", { type: "button", class: "button", text: "Turn on the log", onclick: () => edit((d) => (d.log = { ...(d.log || {}), enabled: true }), [renderRecent]) }));
  else parts.push(h("p", { class: "hint", text: "The log is one of your own settings: switch to Your settings to turn it on." }));
  root.replaceChildren(...parts);
}

function recentRow(label, mix, cost) {
  const total = Object.values(mix).reduce((a, b) => a + b, 0) || 1;
  const shares = Object.fromEntries(Object.entries(mix).map(([m, n]) => [m, n / total]));
  return h(
    "div",
    { class: "recent-row" },
    h("div", { class: "mix-label" }, label, h("div", { class: "type-from", text: cost === null || cost === undefined ? "" : `${two(cost)} × all-Opus cost` })),
    h("div", {}, miniBar(shares, true), legend(shares)),
  );
}

// ------------------------------------------------------------------------------------------ try a prompt

async function runTry(focusResult = true) {
  const text = $("#try-text").value;
  const out = $("#try-result");
  if (!text.trim()) {
    out.replaceChildren(h("p", { class: "hint", text: "Type a prompt first." }));
    return;
  }
  S.tried = text;
  let res;
  try {
    res = await api("api/try", { scope: S.scope, doc: draft(), prompt: text });
  } catch (err) {
    out.replaceChildren(
      h("p", { class: "error", text: err.status === 503 ? "The model isn't downloaded yet. Run imr download, then try again." : err.message }),
    );
    return;
  }
  if ($("#try-text").value !== text) return;
  if (!res.ok) {
    out.replaceChildren(h("p", { class: "error", text: "Fix the problems in these settings first (listed at the bottom of the page)." }));
    return;
  }
  const facts = [
    ["Type", `${typeLabel(res.type)} (${pct(res.type_confidence)} sure)`],
    ["Score", `${two(res.score)}, ${res.level}`],
  ];
  if (res.complexity_confidence !== null && res.complexity_confidence !== undefined) facts.push(["Sure of the level", pct(res.complexity_confidence)]);
  if (res.rule !== null && res.rule !== undefined) facts.push(["Rule", `number ${res.rule + 1}`]);
  if (res.cut) facts.push(["Length", "too long to read whole: the start and end were scored"]);
  const same = res.saved_model === res.model;
  out.replaceChildren(
    h("div", { class: "verdict" }, h("span", { class: "swatch", vars: { "--c": colour(res.model) } }), res.model),
    h("p", { class: "reason", text: capital(res.reason) }),
    h("dl", { class: "facts" }, facts.flatMap(([k, v]) => [h("dt", { text: k }), h("dd", { text: v })])),
    res.saved_model ? h("p", { class: "differs", text: same ? "The same as with your saved settings." : `With your saved settings: ${res.saved_model}.` }) : null,
  );
  if (focusResult) out.focus?.();
}

// ------------------------------------------------------------------------------------------ saving

function renderSavebar() {
  const bar = $("#savebar");
  const problems = S.check && !S.check.ok ? S.check.problems || [] : [];
  const isDirty = Boolean(dirty());
  bar.hidden = !isDirty && !problems.length;
  const n = S.check?.ok ? S.check.changes?.length || 0 : 0;
  const where = S.scope === "user" ? "your settings" : "this project's settings";
  $("#save-status").textContent = problems.length
    ? "These settings can't be saved yet:"
    : n
      ? `${plural(n, "unsaved change", "unsaved changes")} to ${where}`
      : `Unsaved changes to ${where}`;
  $("#review").disabled = Boolean(problems.length) || !isDirty || !S.page[S.scope]?.readable;
  $("#discard").hidden = !isDirty;
  const ul = $("#problems");
  ul.replaceChildren(...problems.map((p) => h("li", { text: p })));
  ul.hidden = !problems.length;
}

async function review() {
  if (!dirty()) return;
  await runCheck();
  if (!S.check?.ok) {
    $("#problems").scrollIntoView({ block: "nearest" });
    return;
  }
  const file = S.files[S.scope];
  $("#review-file").textContent = file.exists ? `In ${file.path}` : `Creates ${file.path}`;
  $("#review-changes").replaceChildren(...(S.check.changes.length ? S.check.changes : ["Only the layout of the file changes."]).map((c) => h("li", {}, h("code", { text: c }))));
  $("#review-error").hidden = true;
  $("#review-reload").hidden = true;
  $("#review-save").hidden = false;
  $("#review-dialog").showModal();
  $("#review-save").focus();
}

async function save(doc = draft(), { undoOf = null } = {}) {
  const scope = S.scope;
  const before = clone(S.saved[scope]);
  let state;
  try {
    state = await api("api/save", { scope, doc, base: S.base[scope] });
  } catch (err) {
    const box = $("#review-error");
    if (err.status === 409) {
      box.textContent = `${err.message}, perhaps by imr config set. Load it again to see what changed; your edits on this page will be lost.`;
      $("#review-reload").hidden = false;
      $("#review-save").hidden = true;
    } else {
      box.textContent = [err.message, ...(err.data?.problems || [])].join(" ");
    }
    box.hidden = false;
    if (!$("#review-dialog").open) toast(box.textContent);
    return;
  }
  takeState(scope, state);
  useCheck(state.check);
  S.check = state.check;
  if ($("#review-dialog").open) $("#review-dialog").close();
  renderAll();
  const file = state.files[scope].path;
  if (undoOf) toast(`Undone. ${file} is back as it was.`);
  else toast(`Saved to ${file}. Routing uses it from the next prompt.`, () => save(before, { undoOf: true }));
}

async function reloadScope() {
  delete S.page[S.scope];
  await openScope(S.scope); // the dialog closes on the file's settings, never on the old draft
  if ($("#review-dialog").open) $("#review-dialog").close();
  toast("Loaded the file again.");
}

function discard() {
  S.draft[S.scope] = clone(S.saved[S.scope]);
  S.check = S.page[S.scope].check;
  useCheck(S.check?.ok ? S.check : null);
  renderAll();
  scheduleCheck(0);
}

let toastTimer = null;

function toast(text, undo = null) {
  const el = $("#toast");
  $("#toast-text").textContent = text;
  const button = $("#toast-undo");
  button.hidden = !undo;
  button.onclick = undo
    ? () => {
        el.hidden = true;
        undo();
      }
    : null;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), undo ? 12000 : 6000);
}

// ------------------------------------------------------------------------------------------ closing

async function closePage() {
  const unsaved = Object.keys(S.page).filter((s) => dirty(s));
  if (unsaved.length && !S.closeArmed) {
    S.closeArmed = true;
    $("#close").textContent = "Close without saving";
    toast("You have unsaved changes. Save them, or select Close without saving.");
    return;
  }
  try {
    await api("api/quit", {});
  } catch {
    /* already stopped */
  }
  S.closed = true;
  showClosed("Settings closed", "Run imr settings to open them again. You can close this tab.");
}

function showClosed(title, text) {
  document.body.replaceChildren(h("main", { class: "closed" }, h("h1", { text: title }), h("p", { class: "hint", text })));
}

function serverGone() {
  if (S.closed) return;
  S.closed = true;
  showClosed("This page has stopped", "The settings server is no longer running. Run imr settings to open the page again; anything not saved here is lost.");
}

function showFatal(err) {
  showClosed("The settings could not be loaded", err.message || String(err));
}

// ------------------------------------------------------------------------------------------ wiring

function arrowKeys(e, root, selector) {
  const keys = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
  if (!(e.key in keys)) return;
  e.preventDefault();
  const items = [...root.querySelectorAll(selector)];
  const next = items[(items.indexOf(e.currentTarget) + keys[e.key] + items.length) % items.length];
  next.focus();
  next.click();
}

const barWidth = () => $("#bar").getBoundingClientRect().width || 800;

function bindStatic() {
  // Labels and dot rows depend on the bar's width in pixels: lay them out again when it changes.
  let lastWidth = 0;
  new ResizeObserver(() => {
    const w = Math.round(barWidth());
    if (w === lastWidth || !S.page[S.scope]) return;
    lastWidth = w;
    layoutLine();
    renderDots();
  }).observe($("#bar"));
  if (/Mac|iPhone|iPad/.test(navigator.platform)) $(".keys").textContent = "⌘+Enter";
  const scopeRoot = $(".scope");
  for (const button of scopeRoot.querySelectorAll("button")) {
    button.addEventListener("click", async () => {
      if (button.dataset.scope === S.scope) return;
      try {
        await openScope(button.dataset.scope);
      } catch (err) {
        toast(err.message);
      }
    });
    button.addEventListener("keydown", (e) => arrowKeys(e, scopeRoot, "button"));
  }
  $("#close").addEventListener("click", closePage);
  $("#add-model").addEventListener("change", (e) => {
    if (e.target.value) addModel(e.target.value);
    e.target.value = "";
  });
  $("#type-search").addEventListener("input", renderTypes);
  $("#type-set-only").addEventListener("change", renderTypes);
  $("#add-rule").addEventListener("click", () => {
    const n = rulesNow().length;
    setRules((rs) => rs.push({ match: "", min_model: pick("opus") }));
    $(`#rules [data-focus="rule-${n}-match"]`)?.focus();
  });
  $("#try-form").addEventListener("submit", (e) => {
    e.preventDefault();
    runTry();
  });
  $("#try-text").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      runTry();
    }
  });
  $("#review").addEventListener("click", review);
  $("#discard").addEventListener("click", discard);
  $("#review-back").addEventListener("click", () => $("#review-dialog").close());
  $("#review-save").addEventListener("click", () => save());
  $("#review-reload").addEventListener("click", reloadScope);
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      review();
    }
  });
  window.addEventListener("beforeunload", (e) => {
    if (!S.closed && Object.keys(S.page).some((s) => dirty(s))) e.preventDefault();
  });
  dark.addEventListener("change", () => {
    if (S.page[S.scope]) renderAll();
  });
}

start();
