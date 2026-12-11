"use strict";
const token = new URLSearchParams(location.search).get("token");
const api = (path, options = {}) => fetch(path, {...options, headers: {...(options.headers || {}), "X-Token": token}});
const $ = id => document.getElementById(id);
let items = [], at = 0, current = null, cutBuffer = null, originalBuffer = null;
let context = null, last = null, source = null, playbackRequest = 0;
let saveQueue = Promise.resolve(true), autosaveTimer = null, busy = true;

function message(text = "") { $("error").textContent = text; }
function selected(name) { return document.querySelector(`input[name="${name}"]:checked`)?.value || ""; }
function setSelected(name, value) {
  document.querySelectorAll(`input[name="${name}"]`).forEach(input => { input.checked = input.value === value; });
}
function setBusy(value) {
  busy = value;
  for (const id of ["cut", "original", "saveNext"]) $(id).disabled = value || !current;
  $("retry").disabled = value || !items.length || Boolean(current);
  for (const id of ["prev", "next"]) {
    $(id).disabled = value || !items.length || (id === "prev" ? at === 0 : at === items.length - 1);
  }
  $("unjudged").disabled = value || !items.length;
  document.querySelectorAll('input[name="residue"],input[name="neighbor_damage"],#note')
    .forEach(control => { control.disabled = value || !current; });
}
function stopPlayback() {
  playbackRequest++;
  if (source) {
    source.onended = null;
    try { source.stop(); } catch {}
    source = null;
  }
}
function completeChoices() { return Boolean(selected("residue") && selected("neighbor_damage")); }
function hasEdits() {
  if (!current) return false;
  const judgment = current.judgment || {};
  return selected("residue") !== (judgment.residue || "")
    || selected("neighbor_damage") !== (judgment.neighbor_damage || "")
    || $("note").value !== (judgment.note || "");
}
function queueSave() {
  clearTimeout(autosaveTimer);
  if (!busy && current) autosaveTimer = setTimeout(() => save(), 250);
}
function save() {
  clearTimeout(autosaveTimer);
  if (!current || !completeChoices()) return Promise.resolve(false);
  const item = current;
  const itemId = item.item_id;
  const payload = {
    schema: 1,
    residue: selected("residue"),
    neighbor_damage: selected("neighbor_damage"),
    note: $("note").value,
  };
  const operation = saveQueue.catch(() => false).then(async () => {
    const response = await api(`/api/judgment/${itemId}`, {
      method: "PUT",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload),
    });
    if (!response.ok) throw new Error();
    const result = await response.json();
    item.judgment = result;
    const listEntry = items.find(entry => entry.item_id === itemId);
    if (listEntry) listEntry.judged = true;
    $("count").textContent = `${items.filter(entry => entry.judged).length} judged`;
    $("saved").textContent = `Saved at ${new Date(result.judged_at).toLocaleTimeString()}`;
    message("");
    return true;
  }).catch(() => {
    if (current === item) message("Could not save: server not reachable. Your judgment is still on this page.");
    return false;
  });
  saveQueue = operation;
  return operation;
}
async function play(which) {
  if (busy || !current) return;
  stopPlayback();
  const request = playbackRequest;
  const item = current;
  try {
    if (!context) context = new (window.AudioContext || window.webkitAudioContext)();
    await context.resume();
    if (request !== playbackRequest || busy || current !== item) return;
    let buffer = which === "cut" ? cutBuffer : originalBuffer;
    if (!buffer) {
      const response = await api(`/audio/${item.item_id}_${which === "cut" ? "cut" : "orig"}.wav`);
      if (!response.ok) throw new Error();
      buffer = await context.decodeAudioData(await response.arrayBuffer());
      if (request !== playbackRequest || busy || current !== item) return;
      if (which === "cut") cutBuffer = buffer; else originalBuffer = buffer;
    }
    if (request !== playbackRequest || busy || current !== item) return;
    const player = context.createBufferSource();
    player.buffer = buffer;
    player.connect(context.destination);
    player.onended = () => { if (source === player) source = null; };
    source = player;
    last = which;
    player.start();
  } catch {
    if (request === playbackRequest && !busy && current === item) {
      message("Could not load or play audio. Check the connection and try again.");
    }
  }
}
function clearItemView(index) {
  $("position").textContent = items.length ? `Item ${index + 1} of ${items.length}` : "Loading…";
  $("word").textContent = "";
  $("span").textContent = "";
  setSelected("residue", "");
  setSelected("neighbor_damage", "");
  $("note").value = "";
  $("saved").textContent = "Not saved";
}
async function load(index) {
  const itemId = items[index].item_id;
  current = null;
  cutBuffer = originalBuffer = null;
  clearItemView(index);
  try {
    const response = await api(`/api/item/${itemId}`);
    if (!response.ok) throw new Error();
    const item = await response.json();
    $("word").textContent = item.word;
    $("span").textContent = `Target span: ${item.start.toFixed(3)}–${item.end.toFixed(3)} s · cut: ${item.cut_start.toFixed(3)}–${item.cut_end.toFixed(3)} s · ${item.mode} · margins ${item.head_ms}/${item.tail_ms} ms`;
    setSelected("residue", item.judgment?.residue || "");
    setSelected("neighbor_damage", item.judgment?.neighbor_damage || "");
    $("note").value = item.judgment?.note || "";
    $("saved").textContent = item.judgment
      ? `Saved at ${new Date(item.judgment.judged_at).toLocaleTimeString()}`
      : "Not saved";
    current = item;
    at = index;
    try { localStorage.setItem("speech-judge-index", String(at)); } catch {}
    $("position").textContent = `Item ${at + 1} of ${items.length}`;
    $("count").textContent = `${items.filter(entry => entry.judged).length} judged`;
    message("");
    return true;
  } catch {
    current = null;
    clearItemView(index);
    message("Could not load this item. Retry or choose another item.");
    return false;
  }
}
async function navigate(index, forceSave = false) {
  if (busy || !items.length) return;
  const target = Math.max(0, Math.min(index, items.length - 1));
  if (target === at && current && !forceSave) return;

  // Lock synchronously: stop pending/current playback and prevent overlapping
  // navigation or playback while queued saves and the item request complete.
  setBusy(true);
  stopPlayback();
  last = null;
  clearTimeout(autosaveTimer);
  message("");
  try {
    await saveQueue;
    if (current && (hasEdits() || forceSave)) {
      if (!completeChoices()) {
        message("Choose both judgments before saving or navigating; your unsaved edits are still here.");
        return;
      }
      if (!await save()) return;
    }
    if (target === at && current) {
      message(target === items.length - 1
        ? "Judgment saved. This is the last item."
        : "Judgment saved.");
      return;
    }
    at = target;
    await load(target);
  } finally {
    setBusy(false);
  }
}
async function nextUnjudged() {
  if (busy) return;
  const index = items.findIndex((item, n) => n > at && !item.judged);
  const first = items.findIndex(item => !item.judged);
  const target = index >= 0 ? index : first;
  if (target === at && current) message("No other unjudged items; this item is still open.");
  else if (target >= 0) await navigate(target);
  else message("All items have been judged.");
}

$("cut").onclick = () => play("cut");
$("original").onclick = () => play("orig");
$("prev").onclick = () => navigate(at - 1);
$("next").onclick = () => navigate(at + 1);
$("unjudged").onclick = nextUnjudged;
$("retry").onclick = () => navigate(at);
$("saveNext").onclick = () => navigate(at + 1, true);
document.querySelectorAll('input[name="residue"],input[name="neighbor_damage"]')
  .forEach(input => input.onchange = queueSave);
$("note").oninput = queueSave;
window.onkeydown = event => {
  if (busy || event.repeat || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  if (event.target.closest("button,a,input,textarea,select,[contenteditable=true],[role=button]")) return;
  if (event.key === "1") { event.preventDefault(); play("cut"); }
  else if (event.key === "2") { event.preventDefault(); play("orig"); }
  else if (event.code === "Space") { event.preventDefault(); if (last) play(last); }
};
setBusy(true);
api("/api/items").then(response => {
  if (!response.ok) throw new Error();
  return response.json();
}).then(async list => {
  items = list;
  if (!items.length) {
    $("position").textContent = "No items";
    message("There are no items to judge.");
    return;
  }
  let stored = 0;
  try { stored = Number(localStorage.getItem("speech-judge-index")); } catch {}
  const index = Number.isInteger(stored) && stored >= 0 ? Math.min(stored, items.length - 1) : 0;
  at = index;
  await load(index);
}).catch(() => {
  message("Could not load the judgment session. Check the connection and refresh.");
}).finally(() => setBusy(false));
