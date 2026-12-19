// End-to-end browser verification for the isolated synthetic boundary-study session.
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {readFile} from "node:fs/promises";
import {join} from "node:path";
import {setTimeout as delay} from "node:timers/promises";

const [browser, origin, profile] = process.argv.slice(2);
const child = spawn(browser, [
  "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
  "--disable-background-networking", "--disable-component-update", "--disable-sync",
  "--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
  "--remote-debugging-port=0", "--user-data-dir=" + profile, "--window-size=1400,1000",
  "about:blank",
], {stdio:"ignore"});
let ws, seq = 0;
const pending = new Map();
const dialogs = [];

function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = ++seq;
    pending.set(id, {resolve, reject});
    ws.send(JSON.stringify({id, method, params}));
  });
}
async function evaluate(expression) {
  const result = await send("Runtime.evaluate", {expression, awaitPromise:true, returnByValue:true, userGesture:true});
  if (result.exceptionDetails) throw new Error("Browser expression failed");
  return result.result.value;
}
async function wait(expression, label, timeout = 12000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    if (await evaluate(expression)) return;
    await delay(100);
  }
  throw new Error("Browser contract timed out: " + label);
}
async function click(selector) {
  await wait("!!document.querySelector(" + JSON.stringify(selector) + ") && !document.querySelector(" + JSON.stringify(selector) + ").disabled", "control available");
  await evaluate("document.querySelector(" + JSON.stringify(selector) + ").click()");
}
async function value(selector, text, event = "input") {
  await evaluate("(()=>{const e=document.querySelector(" + JSON.stringify(selector) + ");e.value=" + JSON.stringify(text) + ";e.dispatchEvent(new Event(" + JSON.stringify(event) + ",{bubbles:true}));})()");
}
async function drag(from, to) {
  const box = await evaluate("(()=>{const e=document.querySelector('#wave');e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return{x:r.x,y:r.y,w:r.width,h:r.height}})()");
  const y = box.y + box.h / 2;
  const x1 = box.x + Math.max(0, Math.min(1, from)) * (box.w - 1);
  const x2 = box.x + Math.max(0, Math.min(1, to)) * (box.w - 1);
  await send("Input.dispatchMouseEvent", {type:"mouseMoved",x:x1,y});
  await send("Input.dispatchMouseEvent", {type:"mousePressed",x:x1,y,button:"left",clickCount:1});
  await send("Input.dispatchMouseEvent", {type:"mouseMoved",x:x2,y,buttons:1});
  await send("Input.dispatchMouseEvent", {type:"mouseReleased",x:x2,y,button:"left",clickCount:1});
}
async function dragSelectionEdge(edge, target, duration) {
  const viewport = await evaluate("(()=>({start:Number(document.querySelector('#pan').value),max:Number(document.querySelector('#pan').max)}))()");
  viewport.span = duration - viewport.max;
  const selected = await selectedInterval();
  const fraction = time => (time - viewport.start) / viewport.span;
  assert.ok(target >= viewport.start && target <= viewport.start + viewport.span,
    "drag target must be visible in the waveform viewport");
  await drag(fraction(selected[edge]), fraction(target));
}
async function selectedInterval() {
  return evaluate("(()=>{const m=document.querySelector('#selection-label').textContent.match(/Selection: (\\d+):(\\d+\\.\\d+) – (\\d+):(\\d+\\.\\d+)/);if(!m)return null;return{start:Number(m[1])*60+Number(m[2]),end:Number(m[3])*60+Number(m[4])}})()");
}
function close(actual, expected, message) {
  assert.ok(Math.abs(actual - expected) <= 0.002, message + ": " + actual + " vs " + expected);
}
async function closeToWavePixel(actual, expected, duration, message) {
  const width = await evaluate("document.querySelector('#wave').clientWidth");
  const tolerance = duration / Math.max(1, width - 1) + 0.001;
  assert.ok(Math.abs(actual - expected) <= tolerance,
    message + ": " + actual + " vs " + expected + " (pixel tolerance " + tolerance + ")");
}
async function api() {
  return evaluate("(async()=>{const s=await fetch('/api/sessions').then(r=>r.json());return fetch('/api/state/'+s.state_id+'/session/0/item/0').then(r=>r.json())})()");
}

try {
  let port;
  const deadline = Date.now() + 20000;
  while (!port && Date.now() < deadline) {
    try { port = (await readFile(join(profile, "DevToolsActivePort"), "utf8")).split(/\r?\n/)[0]; }
    catch { await delay(100); }
  }
  assert.ok(port, "browser launched");
  const page = (await (await fetch("http://127.0.0.1:" + port + "/json/list")).json()).find(t => t.type === "page");
  assert.ok(page, "browser page target");
  ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener("open", resolve, {once:true});
    ws.addEventListener("error", reject, {once:true});
  });
  ws.addEventListener("message", event => {
    const message = JSON.parse(event.data);
    if (message.id && pending.has(message.id)) {
      const callbacks = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) callbacks.reject(new Error("Browser protocol request failed"));
      else callbacks.resolve(message.result);
  } else if (message.method === "Page.javascriptDialogOpening") {
      dialogs.push(message.params.type);
      send("Page.handleJavaScriptDialog", {accept:true}).catch(() => {});
    }
  });
  await send("Page.enable");
  await send("Page.addScriptToEvaluateOnNewDocument", {source: "(() => {const NativeAudio=window.Audio;window.verificationMedia=[];window.Audio=function(...args){const audio=new NativeAudio(...args);window.verificationMedia.push(audio);return audio;};window.Audio.prototype=NativeAudio.prototype;})()"});
  await send("Page.navigate", {url:origin});
  await wait("document.querySelectorAll('.session-card').length===1", "isolated boundary-study dashboard");
  await click(".session-card button.primary");
  await wait("!document.querySelector('#workspace').hidden && !document.querySelector('#boundary-study-fields').hidden", "boundary-study workspace");
  assert.equal(await evaluate("document.querySelector('#target-heading').hidden && document.querySelector('#comparison-controls').hidden && document.querySelector('#boundary-section').hidden"), true, "no model target, cuts, or predictions displayed");
  await click("#play");
  await wait("Number(document.querySelector('#seek').value)>0.1", "playback progress");
  await click("#play");
  await drag(0.15, 0.38);
  await wait("!document.querySelector('#region-play').disabled", "study waveform selection");
  await wait("!document.querySelector('#selection-edge-controls').hidden", "accessible edge controls appear for boundary-study selection");
  const initial = await selectedInterval();
  const duration = await evaluate("window.verificationMedia[0].duration");
  assert.ok(initial && initial.end > initial.start, "selected study region has distinct boundaries");
  await click("#selection-start-earlier");
  let selected = await selectedInterval();
  close(selected.start, initial.start - 0.01, "start-earlier nudge moves start by 10 ms");
  close(selected.end, initial.end, "start nudge preserves end");
  await click("#selection-start-later");
  selected = await selectedInterval();
  close(selected.start, initial.start, "start-later nudge restores start");
  close(selected.end, initial.end, "start-later preserves end");
  await click("#selection-end-later");
  selected = await selectedInterval();
  close(selected.start, initial.start, "end nudge preserves start");
  close(selected.end, initial.end + 0.01, "end-later nudge moves end by 10 ms");
  await click("#selection-end-earlier");
  selected = await selectedInterval();
  close(selected.start, initial.start, "end-earlier preserves start");
  close(selected.end, initial.end, "end-earlier nudge restores end");

  await evaluate("document.querySelector('#selection-start-earlier').focus()");
  await send("Input.dispatchKeyEvent", {type:"keyDown",key:" ",code:"Space"});
  await send("Input.dispatchKeyEvent", {type:"keyUp",key:" ",code:"Space"});
  selected = await selectedInterval();
  close(selected.start, initial.start - 0.01, "keyboard activation adjusts start");
  close(selected.end, initial.end, "keyboard start adjustment preserves end");
  await click("#selection-start-later");

  await dragSelectionEdge("start", initial.start - duration * 0.04, duration);
  selected = await selectedInterval();
  await closeToWavePixel(selected.start, initial.start - duration * 0.04, duration, "dragging start handle adjusts start");
  close(selected.end, initial.end, "dragging start handle preserves end");
  await dragSelectionEdge("end", initial.end + duration * 0.05, duration);
  selected = await selectedInterval();
  close(selected.start, initial.start - duration * 0.04, "dragging end handle preserves start");
  await closeToWavePixel(selected.end, initial.end + duration * 0.05, duration, "dragging end handle adjusts end");
  const draggedEnd = selected.end;
  await click("#fit");
  await dragSelectionEdge("start", 0, duration);
  selected = await selectedInterval();
  close(selected.start, 0, "start handle clamps to the audio beginning");
  close(selected.end, draggedEnd, "start clamp preserves end");
  await click("#selection-start-earlier");
  selected = await selectedInterval();
  close(selected.start, 0, "start nudge clamps to the audio beginning");
  close(selected.end, draggedEnd, "clamped start nudge preserves end");
  await dragSelectionEdge("end", duration, duration);
  selected = await selectedInterval();
  close(selected.start, 0, "end handle clamp preserves start");
  await closeToWavePixel(selected.end, duration, duration,
    "end handle drag reaches the final waveform pixel");
  await click("#selection-end-later");
  selected = await selectedInterval();
  close(selected.start, 0, "clamped end nudge preserves start");
  close(selected.end, duration, "end nudge clamps exactly to audio duration");

  await drag(0.28, 0.4);
  selected = await selectedInterval();
  assert.ok(selected.start > 0 && selected.end < duration, "new bounded interval is valid");
  const beforeZoom = {...selected};
  await click("#zoom-in");
  selected = await selectedInterval();
  close(selected.start, beforeZoom.start, "zoom preserves selected start");
  close(selected.end, beforeZoom.end, "zoom preserves selected end");
  await click("#fit");
  await click("#region-play");
  await wait("!window.verificationMedia[0].paused && window.verificationMedia[0].currentTime>= " + Math.max(0, selected.start - 0.05), "selected-region replay starts");
  assert.ok(await evaluate("window.verificationMedia[0].currentTime < " + (selected.start + 0.15)), "selected-region replay begins at its start");
  await wait("window.verificationMedia[0].paused && Math.abs(window.verificationMedia[0].currentTime-" + selected.end + ")<0.1", "selected-region replay stops at its end", 12000);
  selected = await selectedInterval();
  close(selected.start, beforeZoom.start, "replay preserves selected start");
  close(selected.end, beforeZoom.end, "replay preserves selected end");

  await value("#boundary-words fieldset:nth-child(2) input", "targetword");
  await click("#boundary-words fieldset:nth-child(2) button");
  await wait("document.querySelector('#save-status').textContent==='Saved locally'", "revised target interval autosaved");
  let record = await api();
  close(record.values.target.start, selected.start, "normal word assignment uses adjusted start");
  close(record.values.target.end, selected.end, "normal word assignment uses adjusted end");

  for (const [index, word, range] of [
    [1,"leftword",[0.12,0.2]], [3,"rightword",[0.55,0.63]],
  ]) {
    await value("#boundary-words fieldset:nth-child(" + index + ") input", word);
    await drag(...range);
    await click("#boundary-words fieldset:nth-child(" + index + ") button");
  }
  await wait("document.querySelector('#save-status').textContent==='Saved locally'", "three word marks autosaved");
  record = await api();
  assert.equal(record.values.target.text, "targetword");
  close(record.values.target.start, selected.start, "adjusted target start saved");
  close(record.values.target.end, selected.end, "adjusted target end saved");
  await click("#dashboard-button");
  await wait("!document.querySelector('#dashboard').hidden", "saved draft dashboard");
  await click(".session-card button.primary");
  await wait("!document.querySelector('#workspace').hidden", "draft reopened");
  assert.equal(await evaluate("document.querySelector('#boundary-words fieldset:nth-child(2) input').value"), "targetword");
  record = await api();
  close(record.values.target.start, selected.start, "reopened assigned start is preserved");
  close(record.values.target.end, selected.end, "reopened assigned end is preserved");
  await evaluate("(()=>{window.savedFetch=window.fetch;window.fetch=(url,options)=>options?.method==='POST'&&String(url).includes('/item/')?Promise.reject(new Error('synthetic offline')):window.savedFetch(url,options)})()");
  await value("#boundary-words fieldset:nth-child(2) input", "unsavedtarget");
  await wait("document.querySelector('#save-status').textContent.startsWith('Save failed')", "unsaved draft remains pending");
  await send("Page.reload");
  await wait("!document.querySelector('#dashboard').hidden", "dashboard after warned reload");
  assert.ok(dialogs.includes("beforeunload"), "unsaved boundary study warns before reload");
  await click(".session-card button.primary");
  await wait("!!document.querySelector('#recover-draft .recovery')", "boundary recovery copy offered");
  await evaluate("Array.from(document.querySelectorAll('#recover-draft .recovery button')).find(b=>b.textContent==='Restore as draft').click()");
  await wait("document.querySelector('#boundary-words fieldset:nth-child(2) input').value==='unsavedtarget' && document.querySelector('#save-status').textContent==='Saved locally'", "boundary recovery restored");

  await evaluate("(()=>{const e=document.querySelectorAll('#boundary-words fieldset select')[1];e.value='absent';e.dispatchEvent(new Event('change',{bubbles:true}))})()");
  await click("#complete");
  await wait("!document.querySelector('#dashboard').hidden", "completed with explicitly absent neighbor");
  record = await api();
  assert.equal(record.status, "complete");
  assert.equal(record.values.right.state, "absent");
  await click(".session-card button.primary");
  await wait("!document.querySelector('#edit-completed').hidden", "completed record reopened");
  await click("#edit-completed");
  await value("#skip-reason", "no-speech", "change");
  await click("#skip");
  await wait("!document.querySelector('#dashboard').hidden", "skip with reason");
  record = await api();
  assert.equal(record.status, "skipped");
  assert.equal(record.values.skip_reason, "no-speech");
  console.log("Chromium: synthetic boundary-study browser contracts passed");
} finally {
  if (ws) ws.close();
  if (child.exitCode === null) {
    child.kill();
    await Promise.race([new Promise(resolve => child.once("exit", resolve)), delay(3000)]);
  }
}
