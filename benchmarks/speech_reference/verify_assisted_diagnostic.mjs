// Synthetic-only browser contract for the separately scoped assisted mode.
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
    const timeout = setTimeout(() => {
      pending.delete(id);
      reject(new Error("Browser protocol request timed out: " + method));
    }, 5000);
    pending.set(id, {
      resolve: result => { clearTimeout(timeout); resolve(result); },
      reject: error => { clearTimeout(timeout); reject(error); },
    });
    ws.send(JSON.stringify({id, method, params}));
  });
}
async function evaluate(expression) {
  const result = await send("Runtime.evaluate", {
    expression, awaitPromise:true, returnByValue:true, userGesture:true,
  });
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
async function interval() {
  return evaluate("(()=>{const s=window.assistedDebug[0];return {start:s.start,end:s.end}})()");
}
function close(a, b, label) {
  assert.ok(Math.abs(a-b) < 0.002, label + ": " + a + " != " + b);
}
async function api() {
  return evaluate("(async()=>{const s=await fetch('/api/sessions').then(r=>r.json());return fetch('/api/state/'+s.state_id+'/session/0/item/0').then(r=>r.json())})()");
}
async function waitCorrection(wordIndex, edge, value) {
  const expression = "(async()=>{const s=await fetch('/api/sessions').then(r=>r.json());const p=await fetch('/api/state/'+s.state_id+'/session/0/item/0').then(r=>r.json());return Math.abs(p.values.corrections[" +
    wordIndex + "][" + JSON.stringify(edge) + "]-" + value + ")<0.002})()";
  await wait(expression, "assisted correction persisted");
}
async function waitCorrectionCondition(condition) {
  const expression = "(async()=>{const s=await fetch('/api/sessions').then(r=>r.json());const p=await fetch('/api/state/'+s.state_id+'/session/0/item/0').then(r=>r.json());return " +
    condition + "})()";
  await wait(expression, "assisted waveform correction persisted");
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
  await send("Page.addScriptToEvaluateOnNewDocument", {source:
    "(()=>{const NativeAudio=window.Audio;window.verificationMedia=[];window.Audio=function(...a){const x=new NativeAudio(...a);window.verificationMedia.push(x);return x};window.Audio.prototype=NativeAudio.prototype;window.assistedDebug=[]})()"});
  await send("Page.navigate", {url:origin});
  await wait("document.querySelectorAll('.session-card').length===1", "isolated assisted session");
  assert.ok(await evaluate("document.querySelector('#session-list').textContent.includes('Assisted diagnostic')"), "diagnostic mode is clearly distinguished");
  await click(".session-card button.primary");
  await wait("!document.querySelector('#assisted-diagnostic-fields').hidden", "assisted workspace");
  await wait("!document.querySelector('#assisted-words').inert", "editable assisted controls");
  await evaluate("window.assistedDebug=(()=>{const s=document.querySelectorAll('#assisted-words fieldset');return [...s].map(x=>({start:Number(x.querySelector('[data-edge=start-value]').value),end:Number(x.querySelector('[data-edge=end-value]').value)}))})()");
  assert.equal(await evaluate("document.querySelector('#assisted-source').textContent.includes('aligner identity concealed')"), true);
  const start0 = await evaluate("window.assistedDebug[0].start");
  const end0 = await evaluate("window.assistedDebug[0].end");
  const start1 = await evaluate("window.assistedDebug[1].start");
  const end1 = await evaluate("window.assistedDebug[1].end");
  await click("#assisted-0-start-earlier");
  console.log("Assisted browser: start nudge");
  await wait("Number(document.querySelector('#assisted-words fieldset:nth-child(1) [data-edge=start-value]').value)<" + start0,
    "start nudge changes the reviewed field");
  await waitCorrection(0, "start", start0-0.01);
  let p = await api();
  close(p.values.corrections[0].start, start0-0.01, "start −10ms");
  close(p.values.corrections[0].end, end0, "start nudge preserves end");
  close(p.values.corrections[1].start, start1, "start nudge preserves another word");
  await click("#assisted-0-start-later");
  await click("#assisted-0-end-later");
  await waitCorrection(0, "end", end0+0.01);
  p = await api();
  close(p.values.corrections[0].end, end0+0.01, "end +10ms");
  close(p.values.corrections[0].start, start0, "end nudge preserves start");
  await click("#assisted-0-end-earlier");
  console.log("Assisted browser: independent nudges");

  // Drag the displayed first start marker by a real pointer gesture.
  const box = await evaluate("(()=>{const r=document.querySelector('#wave').getBoundingClientRect();return{x:r.x,y:r.y,w:r.width,h:r.height}})()");
  const duration = await evaluate("Number(document.querySelector('#duration').textContent.split(':').pop())");
  const x1 = box.x + box.w * start0/duration;
  const x2 = x1 + box.w * 0.02;
  const y = box.y + box.h / 2;
  await send("Input.dispatchMouseEvent",{type:"mouseMoved",x:x1,y});
  await send("Input.dispatchMouseEvent",{type:"mousePressed",x:x1,y,button:"left",clickCount:1});
  await send("Input.dispatchMouseEvent",{type:"mouseMoved",x:x2,y,buttons:1});
  await send("Input.dispatchMouseEvent",{type:"mouseReleased",x:x2,y,button:"left",clickCount:1});
  console.log("Assisted browser: boundary drag");
  await waitCorrectionCondition("p.values.corrections[0].start>" + (start0+0.01));
  p = await api();
  assert.ok(p.values.corrections[0].start > start0 + 0.01, "actual waveform marker drag changes selected start");
  close(p.values.corrections[0].end, end0, "marker drag preserves opposite edge");
  close(p.values.corrections[1].start, start1, "marker drag preserves other word");

  await wait("!document.querySelector('#assisted-words').inert && !document.querySelector('#assisted-0-replay').disabled",
    "reviewed word replay control enabled");
  await click("#assisted-0-replay");
  console.log("Assisted browser: replay click");
  await wait("window.verificationMedia[0].currentTime>0 || document.querySelector('#audio-error').textContent!==''", "corrected word replay starts");
  assert.equal(await evaluate("document.querySelector('#audio-error').textContent"), "",
    "corrected word replay must not fail");
  await wait("window.verificationMedia[0].paused", "corrected word replay completes");
  await evaluate("(()=>{const e=document.querySelector('#assisted-words fieldset:nth-child(1) input');e.value='reviewed';e.dispatchEvent(new Event('input',{bubbles:true}))})()");
  console.log("Assisted browser: correction input");
  await waitCorrectionCondition("p.values.corrections[0].text==='reviewed'");
  await wait("document.querySelector('#save-status').textContent==='Saved locally'", "human correction autosaves");
  p = await api();
  assert.equal(p.proposal.words[0].word, "Alpha", "original proposal remains unchanged");
  assert.equal(p.values.corrections[0].text, "reviewed", "human correction is separate");
  await send("Page.reload");
  console.log("Assisted browser: reload navigation");
  await wait("document.querySelectorAll('.session-card').length===1", "dashboard after reload");
  await click(".session-card button.primary");
  await wait("!document.querySelector('#assisted-diagnostic-fields').hidden", "saved assisted record reopened");
  p = await api();
  assert.equal(p.proposal.words[0].word, "Alpha");
  assert.equal(p.values.corrections[0].text, "reviewed");
  assert.deepEqual(dialogs, [], "saved corrections reload without an unsaved-changes warning");
  console.log("Chromium: synthetic assisted-diagnostic browser contracts passed");
} finally {
  if (ws) ws.close();
  child.kill();
}
