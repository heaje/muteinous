"use strict";
const token = new URLSearchParams(location.search).get("token");
const api = (path, options = {}) => fetch(path, {...options, headers: {...(options.headers || {}), "X-Token": token}});
const $ = id => document.getElementById(id);
let items = [], at = 0, current = null, cutBuffer = null, originalBuffer = null;
let context = null, last = null, source = null, playbackRequest = 0;
let saveQueue = Promise.resolve(true), autosaveTimer = null, busy = true;
let markStart = null, markEnd = null, playhead = 0, zoom = 1, viewStart = 0, markBuffer = null, dragMarker = null, selectedMarker = "start", pointerOrigin = null;

function message(text = "") { $("error").textContent = text; }
function selected(name) { return document.querySelector(`input[name="${name}"]:checked`)?.value || ""; }
function setSelected(name, value) {
  document.querySelectorAll(`input[name="${name}"]`).forEach(input => { input.checked = input.value === value; });
}
function setBusy(value) {
  busy = value;
  $("cut").disabled = value || !current || !isUnlocked();
  $("original").disabled = value || !current;
  $("saveNext").disabled = value || !current;
  $("retry").disabled = value || !items.length || Boolean(current);
  for (const id of ["prev", "next"]) {
    $(id).disabled = value || !items.length || (id === "prev" ? at === 0 : at === items.length - 1);
  }
  $("unjudged").disabled = value || !items.length;
  for (const id of ["saveMark", "skipMark", "playWhole", "playSelection"]) $(id).disabled = value || !current;
  document.querySelectorAll('input[name="residue"],input[name="neighbor_damage"]')
    .forEach(control => { control.disabled = value || !current || !isUnlocked(); });
  $("note").disabled = value || !current || !isUnlocked();
  $("cutLock").hidden = isUnlocked();
}
function isUnlocked() { return Boolean(current && current.mark); }
function updateUnlockUI() {
  $("cut").disabled = busy || !current || !isUnlocked();
  $("note").disabled = busy || !current || !isUnlocked();
  document.querySelectorAll('input[name="residue"],input[name="neighbor_damage"]')
    .forEach(control => { control.disabled = busy || !current || !isUnlocked(); });
  $("cutLock").hidden = isUnlocked();
}
function duration() { return markBuffer?.duration || current?.clip_duration || 0; }
function visibleDuration() { return duration() / zoom; }
function clampView() { viewStart = Math.max(0, Math.min(Math.max(0, duration() - visibleDuration()), viewStart)); }
function ensureVisible(time) {
  const visible = visibleDuration();
  if (time < viewStart) viewStart = time;
  else if (time > viewStart + visible) viewStart = time - visible;
  clampView();
}
function timeAt(clientX) {
  const rect = $("waveform").getBoundingClientRect();
  const left = rect.left + $("waveform").clientLeft, width = $("waveform").clientWidth;
  if (!width || !duration()) return 0;
  const fraction = Math.max(0, Math.min(1, (clientX - left) / width));
  return Math.max(0, Math.min(duration(), viewStart + fraction * visibleDuration()));
}
function setZoom(next, anchorTime, anchorFraction = .5) {
  const oldVisible = visibleDuration(), anchor = anchorTime ?? viewStart + oldVisible / 2;
  zoom = Math.max(1, Math.min(32, next));
  const nextVisible = visibleDuration();
  viewStart = anchor - anchorFraction * nextVisible;
  clampView(); drawWave();
}
function pan(fraction) {
  viewStart += visibleDuration() * fraction;
  clampView(); drawWave();
}
function drawWave() {
  const canvas = $("waveform"), ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(canvas.clientWidth * dpr);
  canvas.height = Math.round(canvas.clientHeight * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const width = canvas.clientWidth, height = canvas.clientHeight, waveTop = 20;
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#f8fafc"; ctx.fillRect(0, 0, width, height);
  const visible = visibleDuration();
  const xFor = time => (time - viewStart) / visible * width;
  ctx.fillStyle = "#333"; ctx.font = "12px sans-serif";
  ctx.fillText(`${viewStart.toFixed(2)} s`, 4, 14);
  ctx.textAlign = "right";
  ctx.fillText(`${Math.min(duration(), viewStart + visible).toFixed(2)} s`, width - 4, 14);
  ctx.textAlign = "left";
  if (markBuffer) {
    const data = markBuffer.getChannelData(0);
    const center = waveTop + (height - waveTop) / 2;
    const framesPerPixel = visible * markBuffer.sampleRate / width;
    const stride = Math.max(1, Math.floor(framesPerPixel));
    ctx.strokeStyle = "#668096"; ctx.beginPath();
    for (let x = 0; x < width; x++) {
      const p = Math.floor((viewStart + x / width * visible) * markBuffer.sampleRate);
      let lo = 1, hi = -1;
      for (let j = p; j < Math.min(data.length, p + stride); j++) { lo = Math.min(lo, data[j]); hi = Math.max(hi, data[j]); }
      ctx.moveTo(x, center + lo * (height - center) * .85); ctx.lineTo(x, center + hi * (height - center) * .85);
    }
    ctx.stroke();
    if (markStart !== null && markEnd !== null) { ctx.fillStyle = "#3987a833"; ctx.fillRect(xFor(markStart), waveTop, xFor(markEnd) - xFor(markStart), height - waveTop); }
    for (const [time, color] of [[markStart, "#d97706"], [markEnd, "#b91c1c"]]) if (time !== null) { ctx.strokeStyle = color; ctx.lineWidth = 3; ctx.beginPath(); ctx.moveTo(xFor(time), waveTop); ctx.lineTo(xFor(time), height); ctx.stroke(); }
    ctx.strokeStyle = "#111"; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(xFor(playhead), waveTop); ctx.lineTo(xFor(playhead), height); ctx.stroke();
  }
  $("markStatus").textContent = `Start: ${markStart === null ? "unset" : markStart.toFixed(3) + " s"} · End: ${markEnd === null ? "unset" : markEnd.toFixed(3) + " s"}`;
}
async function loadWave(item) {
  if (!context) context = new (window.AudioContext || window.webkitAudioContext)();
  const response = await api(`/audio/${item.item_id}_orig.wav`);
  if (!response.ok) throw new Error();
  markBuffer = await context.decodeAudioData(await response.arrayBuffer());
  zoom = 1; viewStart = 0; playhead = 0;
  clampView();
  drawWave();
}
function saveMark(skipped) {
  if (!current) return Promise.resolve(false);
  const duration = Math.min(current.clip_duration, markBuffer?.duration || current.clip_duration);
  if (!skipped && (markStart === null || markEnd === null || !(0 <= markStart && markStart < markEnd && markEnd <= duration))) {
    message("Set both markers with 0 ≤ start < end ≤ clip duration, or choose Can't tell / skip."); return Promise.resolve(false);
  }
  const item = current, id = item.item_id;
  const payload = skipped ? {schema: 1, skipped: true} : {schema: 1, start: markStart, end: markEnd, skipped: false};
  const operation = saveQueue.catch(() => false).then(async () => {
    const response = await api(`/api/mark/${id}`, {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
    if (!response.ok) throw new Error();
    item.mark = await response.json();
    if (skipped) markStart = markEnd = null;
    updateUnlockUI();
    return true;
  }).catch(() => { if (current === item) message("Could not save mark; it remains on this page."); return false; });
  const reveal = operation.then(async saved => {
    if (!saved || current !== item) return saved;
    try {
      const details = await api(`/api/item/${id}`);
      if (!details.ok) throw new Error();
      Object.assign(item, await details.json());
      if (item.start !== undefined) $("span").textContent = `Target span: ${item.start.toFixed(3)}–${item.end.toFixed(3)} s · cut: ${item.cut_start.toFixed(3)}–${item.cut_end.toFixed(3)} s · ${item.mode} · margins ${item.head_ms}/${item.tail_ms} ms`;
      message("");
    } catch {
      message("Mark saved; reload to see details.");
    }
    drawWave();
    return true;
  });
  saveQueue = reveal; return reveal;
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
function hasMarkEdits() {
  if (!current) return false;
  const saved = current.mark;
  return saved ? (saved.skipped ? markStart !== null || markEnd !== null : markStart !== saved.start || markEnd !== saved.end)
    : (markStart !== null || markEnd !== null);
}
function queueSave() {
  clearTimeout(autosaveTimer);
  if (!busy && current) autosaveTimer = setTimeout(() => save(), 250);
}
function save() {
  clearTimeout(autosaveTimer);
  if (!isUnlocked()) {
    message("Mark the word or choose Can't tell / skip before saving a judgment.");
    return Promise.resolve(false);
  }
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
  if (busy || !current || (which === "cut" && !isUnlocked())) return;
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
  $("context").textContent = ""; $("occurrence").textContent = "";
  setSelected("residue", "");
  setSelected("neighbor_damage", "");
  $("note").value = "";
  $("saved").textContent = "Not saved";
  markStart = markEnd = null; markBuffer = null; zoom = 1; viewStart = 0; playhead = 0;
  $("clearMarkers").hidden = true;
  drawWave();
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
    $("span").textContent = item.start === undefined ? "" : `Target span: ${item.start.toFixed(3)}–${item.end.toFixed(3)} s · cut: ${item.cut_start.toFixed(3)}–${item.cut_end.toFixed(3)} s · ${item.mode} · margins ${item.head_ms}/${item.tail_ms} ms`;
    $("context").textContent = item.context || "";
    $("occurrence").textContent = item.occurrence ? (item.occurrence.count > 1 ? `Occurrence ${item.occurrence.index} of ${item.occurrence.count}` : "") : "";
    if (!item.occurrence && item.occurrence_count > 1) $("occurrence").textContent = `This word appears ${item.occurrence_count} times; mark the occurrence that was silenced.`;
    setSelected("residue", item.judgment?.residue || "");
    setSelected("neighbor_damage", item.judgment?.neighbor_damage || "");
    $("note").value = item.judgment?.note || "";
    $("saved").textContent = item.judgment
      ? `Saved at ${new Date(item.judgment.judged_at).toLocaleTimeString()}`
      : "Not saved";
    current = item;
    if (item.mark && !item.mark.skipped) { markStart = item.mark.start; markEnd = item.mark.end; }
    await loadWave(item);
    if (item.mark) {
      $("span").textContent = item.start === undefined ? "" : `Target span: ${item.start.toFixed(3)}–${item.end.toFixed(3)} s · cut: ${item.cut_start.toFixed(3)}–${item.cut_end.toFixed(3)} s · ${item.mode} · margins ${item.head_ms}/${item.tail_ms} ms`;
    }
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
    if (current && hasMarkEdits()) {
      if (markStart === null || markEnd === null || !(markStart < markEnd && markEnd <= current.clip_duration)) {
        message("Complete or clear the word mark before navigating; your unsaved mark is still here.");
        $("clearMarkers").hidden = false;
        return;
      }
      if (!await saveMark(false)) return;
    }
    if (current && (hasEdits() || forceSave)) {
      if (!isUnlocked()) {
        message("Mark the word or choose Can't tell / skip before saving a judgment.");
        return;
      }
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
$("saveMark").onclick = () => saveMark(false);
$("skipMark").onclick = () => saveMark(true);
$("playWhole").onclick = () => play("orig");
$("playSelection").onclick = async () => {
  if (!markBuffer || markStart === null || markEnd === null || !(0 <= markStart && markStart < markEnd && markEnd <= markBuffer.duration)) { message("Set both markers to play a valid selection."); return; }
  stopPlayback();
  const player = context.createBufferSource(); player.buffer = markBuffer; player.connect(context.destination);
  player.loop = $("loop").checked; source = player; last = "selection";
  player.onended = () => { if (source === player) source = null; };
  if (player.loop) { player.loopStart = markStart; player.loopEnd = markEnd; player.start(0, markStart); }
  else player.start(0, markStart, markEnd - markStart);
};
$("zoomIn").onclick = () => setZoom(zoom * 1.5);
$("zoomOut").onclick = () => setZoom(zoom / 1.5);
$("panLeft").onclick = () => pan(-.25);
$("panRight").onclick = () => pan(.25);
$("clearMarkers").onclick = () => {
  if (current?.mark && !current.mark.skipped) {
    markStart = current.mark.start;
    markEnd = current.mark.end;
  } else {
    markStart = markEnd = null;
  }
  $("clearMarkers").hidden = true; drawWave();
};
const canvas = $("waveform");
canvas.onwheel = event => {
  event.preventDefault();
  if (event.shiftKey) pan(Math.sign(event.deltaY) * .1);
  else {
    const rect = canvas.getBoundingClientRect(), left = rect.left + canvas.clientLeft;
    const fraction = Math.max(0, Math.min(1, (event.clientX - left) / canvas.clientWidth));
    setZoom(zoom * (event.deltaY < 0 ? 1.2 : 1 / 1.2), timeAt(event.clientX), fraction);
  }
};
canvas.onpointerdown = event => {
  if (!markBuffer) return;
  const rect = canvas.getBoundingClientRect(), left = rect.left + canvas.clientLeft, width = canvas.clientWidth;
  const xFor = time => (time - viewStart) / visibleDuration() * width;
  const sx = markStart === null ? Infinity : Math.abs(xFor(markStart) - (event.clientX - left));
  const ex = markEnd === null ? Infinity : Math.abs(xFor(markEnd) - (event.clientX - left));
  pointerOrigin = {x: event.clientX, marker: Math.min(sx, ex) < 12 ? (sx <= ex ? "start" : "end") : null};
  dragMarker = null; canvas.setPointerCapture(event.pointerId);
};
canvas.onpointermove = event => {
  if (!pointerOrigin || !markBuffer) return;
  const value = timeAt(event.clientX);
  if (!dragMarker && Math.abs(event.clientX - pointerOrigin.x) > 3) {
    dragMarker = selectedMarker = pointerOrigin.marker || (markStart === null ? "start" : "end");
  }
  if (!dragMarker) return;
  const limit = Math.min(current.clip_duration, markBuffer.duration);
  if (dragMarker === "start") markStart = Math.min(limit, Math.min(value, markEnd ?? limit));
  else markEnd = Math.min(limit, Math.max(value, markStart ?? 0));
  ensureVisible(value);
  drawWave();
};
canvas.onpointerup = event => {
  if (pointerOrigin && !dragMarker && markBuffer) {
    playhead = timeAt(event.clientX);
    ensureVisible(playhead);
  }
  pointerOrigin = null; dragMarker = null; drawWave();
};
window.addEventListener("resize", drawWave);
document.querySelectorAll('input[name="residue"],input[name="neighbor_damage"]')
  .forEach(input => input.onchange = queueSave);
$("note").oninput = queueSave;
window.onkeydown = event => {
  if (busy || event.repeat || event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.target.closest("button,a,input,textarea,select,[contenteditable=true],[role=button]")) return;
  if (event.key === "[") { event.preventDefault(); selectedMarker = "start"; markStart = playhead; ensureVisible(playhead); drawWave(); }
  else if (event.key === "]") { event.preventDefault(); selectedMarker = "end"; markEnd = playhead; ensureVisible(playhead); drawWave(); }
  else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault(); const delta = (event.key === "ArrowLeft" ? -1 : 1) * (event.shiftKey ? .01 : .001);
    const limit = Math.min(current.clip_duration, markBuffer.duration);
    if (selectedMarker === "start") markStart = Math.min(markEnd ?? limit, Math.max(0, Math.min(limit, (markStart ?? playhead) + delta)));
    else markEnd = Math.max(markStart ?? 0, Math.max(0, Math.min(limit, (markEnd ?? playhead) + delta)));
    ensureVisible(selectedMarker === "start" ? markStart : markEnd);
    drawWave();
  }
  else if (event.key === "1") { event.preventDefault(); if (isUnlocked()) play("cut"); }
  else if (event.key === "2") { event.preventDefault(); play("orig"); }
  else if (event.code === "Space") {
    event.preventDefault();
    if (last === "selection") $("playSelection").click();
    else if (last && (last !== "cut" || isUnlocked())) play(last);
  }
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
