"use strict";
const token = new URLSearchParams(location.search).get("token");
const api = (path, options = {}) => fetch(path, {...options, headers: {...(options.headers || {}), "X-Token": token}});
const $ = id => document.getElementById(id);
let items = [], at = 0, current = null, cutBuffer = null, originalBuffer = null;
let context = null, last = null, source = null, saveQueue = Promise.resolve(), autosaveTimer = null;
function stopPlayback() {
  if (!source) return;
  source.onended = null;
  try { source.stop(); } catch {}
  source = null;
}
const residues = ["none", "start", "end", "both", "most"];
const damage = ["no", "before", "after", "both"];
function message(text = "") { $("error").textContent = text; }
function selected(name) { return document.querySelector(`input[name="${name}"]:checked`)?.value || ""; }
function setSelected(name, value) {
  document.querySelectorAll(`input[name="${name}"]`).forEach(input => { input.checked = input.value === value; });
}
function queueSave() {
  clearTimeout(autosaveTimer);
  autosaveTimer = setTimeout(() => save(), 250);
}
function save() {
  clearTimeout(autosaveTimer);
  if (!current || !selected("residue") || !selected("neighbor_damage")) return Promise.resolve(false);
  const itemId = current.item_id;
  const payload = {schema: 1, residue: selected("residue"), neighbor_damage: selected("neighbor_damage"), note: $("note").value};
  const operation = saveQueue.catch(() => false).then(async () => {
    const response = await api(`/api/judgment/${itemId}`, {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
    if (!response.ok) throw new Error("Save failed. Please try again.");
    const result = await response.json();
    const listEntry = items.find(item => item.item_id === itemId);
    if (listEntry) listEntry.judged = true;
    $("count").textContent = `${items.filter(item => item.judged).length} judged`;
    $("saved").textContent = `Saved at ${new Date(result.judged_at).toLocaleTimeString()}`;
    message("");
    return true;
  }).catch(() => { message("Could not save: server not reachable. Your judgment is still on this page."); return false; });
  saveQueue = operation;
  return operation;
}
async function play(which) {
  try {
    stopPlayback();
    if (!context) context = new (window.AudioContext || window.webkitAudioContext)();
    await context.resume();
    let buffer = which === "cut" ? cutBuffer : originalBuffer;
    if (!buffer) {
      const response = await api(`/audio/${current.item_id}_${which === "cut" ? "cut" : "orig"}.wav`);
      if (!response.ok) throw new Error();
      buffer = await context.decodeAudioData(await response.arrayBuffer());
      if (which === "cut") cutBuffer = buffer; else originalBuffer = buffer;
    }
    const player = context.createBufferSource();
    player.buffer = buffer;
    player.connect(context.destination);
    player.onended = () => { if (source === player && last === which) play(which); };
    source = player;
    last = which;
    player.start();
  } catch {
    message("Could not load or play audio. Check the connection and try again.");
  }
}
async function load(index) {
  if (!items.length) return;
  stopPlayback();
  last = null;
  await saveQueue.catch(() => false);
  at = Math.max(0, Math.min(index, items.length - 1));
  current = null;
  cutBuffer = originalBuffer = null;
  try {
    const response = await api(`/api/item/${items[at].item_id}`);
    if (!response.ok) throw new Error();
    current = await response.json();
    localStorage.setItem("speech-judge-index", String(at));
    $("position").textContent = `Item ${at + 1} of ${items.length}`;
    $("count").textContent = `${items.filter(item => item.judged).length} judged`;
    $("prev").disabled = at === 0;
    $("next").disabled = at === items.length - 1;
    $("word").textContent = current.word;
    $("span").textContent = `Target span: ${current.start.toFixed(3)}–${current.end.toFixed(3)} s · cut: ${current.cut_start.toFixed(3)}–${current.cut_end.toFixed(3)} s · ${current.mode} · margins ${current.head_ms}/${current.tail_ms} ms`;
    setSelected("residue", current.judgment?.residue || "");
    setSelected("neighbor_damage", current.judgment?.neighbor_damage || "");
    $("note").value = current.judgment?.note || "";
    $("saved").textContent = current.judgment ? `Saved at ${new Date(current.judgment.judged_at).toLocaleTimeString()}` : "Not saved";
    message("");
  } catch {
    message("Could not load this item. Check the connection and try again.");
  }
}
async function go(index) { if (await save()) await load(index); else if (!selected("residue") || !selected("neighbor_damage")) await load(index); }
async function nextUnjudged() {
  const index = items.findIndex((item, n) => n > at && !item.judged);
  const first = items.findIndex(item => !item.judged);
  const target = index >= 0 ? index : first;
  if (target >= 0) await go(target);
  else message("All items have been judged.");
}
$("cut").onclick = () => play("cut");
$("original").onclick = () => play("orig");
$("prev").onclick = () => go(at - 1);
$("next").onclick = () => go(at + 1);
$("unjudged").onclick = nextUnjudged;
$("saveNext").onclick = async () => { if (await save()) await load(at + 1); };
document.querySelectorAll('input[name="residue"],input[name="neighbor_damage"]').forEach(input => input.onchange = queueSave);
$("note").oninput = queueSave;
window.onkeydown = event => {
  if (event.target.matches("input,textarea,select,[contenteditable=true]")) return;
  if (event.key === "1") { event.preventDefault(); play("cut"); }
  else if (event.key === "2") { event.preventDefault(); play("orig"); }
  else if (event.code === "Space") { event.preventDefault(); if (last) play(last); }
};
api("/api/items").then(response => { if (!response.ok) throw new Error(); return response.json(); })
  .then(async list => {
    items = list;
    const stored = Number(localStorage.getItem("speech-judge-index"));
    await load(Number.isInteger(stored) && stored >= 0 ? stored : 0);
  }).catch(() => message("Could not load the judgment session. Check the connection and refresh."));
