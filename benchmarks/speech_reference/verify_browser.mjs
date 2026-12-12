// Technical browser checks against the actual local interface and generated WAV.
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {readFile} from "node:fs/promises";
import {join} from "node:path";
import {setTimeout as delay} from "node:timers/promises";

const [browser, origin, profile] = process.argv.slice(2);
const processHandle = spawn(browser, [
  "--headless=new", "--disable-gpu", "--no-first-run",
  "--no-default-browser-check", "--disable-background-networking",
  "--disable-component-update", "--disable-sync", "--no-proxy-server",
  "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
  "--remote-debugging-port=0", "--user-data-dir=" + profile,
  "--window-size=1400,1000", "about:blank",
], {stdio: "ignore"});
let ws;
let number = 0;
const callbacks = new Map();

async function until(check, label, timeout = 12000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    if (await check()) return;
    await delay(100);
  }
  throw new Error("Browser contract timed out: " + label);
}

function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = ++number;
    callbacks.set(id, {resolve, reject});
    ws.send(JSON.stringify({id, method, params}));
  });
}

async function evaluate(expression) {
  const result = await send("Runtime.evaluate", {
    expression, awaitPromise: true, returnByValue: true, userGesture: true,
  });
  if (result.exceptionDetails) throw new Error("Browser expression failed");
  return result.result.value;
}

function wait(expression, label, timeout) {
  return until(() => evaluate(expression), label, timeout);
}

async function click(selector) {
  await wait("!!document.querySelector(" + JSON.stringify(selector) + ") && !document.querySelector(" +
    JSON.stringify(selector) + ").disabled", "control available");
  await evaluate("document.querySelector(" + JSON.stringify(selector) + ").click()");
}

async function value(selector, input, event = "input") {
  await evaluate("(() => {const e=document.querySelector(" + JSON.stringify(selector) +
    "); e.value=" + JSON.stringify(input) + "; e.dispatchEvent(new Event(" +
    JSON.stringify(event) + ",{bubbles:true}));})()");
}

async function drag(from, to) {
  const box = await evaluate("(() => {const e=document.querySelector('#wave');e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height};})()");
  const y = box.y + box.h / 2, x1 = box.x + box.w * from, x2 = box.x + box.w * to;
  await send("Input.dispatchMouseEvent", {type:"mouseMoved",x:x1,y});
  await send("Input.dispatchMouseEvent", {type:"mousePressed",x:x1,y,button:"left",clickCount:1});
  await send("Input.dispatchMouseEvent", {type:"mouseMoved",x:x2,y,buttons:1});
  await send("Input.dispatchMouseEvent", {type:"mouseReleased",x:x2,y,button:"left",clickCount:1});
}

async function api(session, item) {
  return await evaluate("(async()=>{const {state_id}=await fetch('/api/sessions').then(r=>r.json());return fetch('/api/state/'+state_id+'/session/" + session + "/item/" + item + "').then(r=>r.json());})()");
}

try {
  let port;
  await until(async () => {
    try { port = (await readFile(join(profile, "DevToolsActivePort"), "utf8")).split(/\r?\n/)[0]; return !!port; }
    catch { return false; }
  }, "installed browser launch", 20000);
  const targets = await (await fetch("http://127.0.0.1:" + port + "/json/list")).json();
  const page = targets.find(target => target.type === "page");
  assert.ok(page, "browser page target");
  ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener("open", resolve, {once:true});
    ws.addEventListener("error", reject, {once:true});
  });
  const foreign = [];
  ws.addEventListener("message", event => {
    const message = JSON.parse(event.data);
    if (message.id && callbacks.has(message.id)) {
      const {resolve, reject} = callbacks.get(message.id);
      callbacks.delete(message.id);
      if (message.error) reject(new Error("Browser protocol request failed"));
      else resolve(message.result);
    } else if (message.method === "Page.javascriptDialogOpening") {
      // Confirm the intentional recovery/reload test, including beforeunload.
      send("Page.handleJavaScriptDialog", {accept: true}).catch(() => {});
    } else if (message.method === "Network.requestWillBeSent") {
      const url = message.params.request.url;
      if (!url.startsWith(origin + "/") && url !== "about:blank" && !url.startsWith("data:"))
        foreign.push(true);
    }
  });
  await send("Network.enable");
  await send("Page.enable");
  const version = await send("Browser.getVersion");
  await send("Page.addScriptToEvaluateOnNewDocument", {source: "(() => {const NativeAudio=window.Audio;window.verificationMedia=[];window.Audio=function(...args){const audio=new NativeAudio(...args);window.verificationMedia.push(audio);return audio;};window.Audio.prototype=NativeAudio.prototype;})()"});
  await send("Page.navigate", {url:origin});
  await wait("document.querySelectorAll('.session-card').length===3", "dashboard sessions");
  assert.equal(await evaluate("(async()=>{const {reconcile}=await import('/transcript.js');const w=(text,uncertain=false,filler=false)=>({text,uncertain,filler,alternatives:[],start:null,end:null});let r=reconcile('go go now','go now',[w('go',true),w('go',false,true),w('now')],{start:0,end:3,type:'deleteByCut'});if(!r.words[0].filler||r.words[0].uncertain)return false;r=reconcile('go go now','go now',[w('go',true),w('go',false,true),w('now')]);if(r.words[0].filler||r.words[0].uncertain||r.lost!==2)return false;r=reconcile('go, go','go! go',[w('go',true),w('go',false,true)],{start:2,end:3,type:'insertText'});if(!r.words[0].uncertain||!r.words[1].filler)return false;r=reconcile(\"don't\",\"don’t\",[w(\"don't\",true)],{start:3,end:4,type:'insertText'});if(!r.words[0].uncertain)return false;r=reconcile('well known now','well-known now',[w('well',true),w('known',false,true),w('now',true)],{start:4,end:5,type:'insertText'});return r.words[0].text==='well-known'&&!r.words[0].uncertain&&r.words[1].uncertain;})()"),true,"transcript occurrence preservation");
  await click(".session-card button.primary");
  await wait("!document.querySelector('#workspace').hidden", "annotation workspace");
  assert.equal(await evaluate("document.querySelectorAll('#fields input:checked').length"), 0);
  await click("input[name=content][value=non-speech]");
  assert.equal(await evaluate("!!document.querySelector('input[name=non_speech_kind]') && !document.querySelector('input[name=speaker]')"),true);
  await click("input[name=non_speech_kind][value=music]");
  await click("input[name=content][value=speech]");
  assert.equal(await evaluate("!document.querySelector('input[name=non_speech_kind]')"),true);
  await click("input[name=language][value=unsupported]");
  assert.equal(await evaluate("!document.querySelector('#transcript')"),true);
  await click("input[name=language][value=english]");
  await click("input[name=speaker][value=unknown]");
  await click("input[name=overlap][value=unknown]");
  await evaluate("document.querySelector('#transcript').focus()");
  await send("Input.insertText", {text:"go go well-known don't"});
  await wait("document.querySelectorAll('.word-list button').length===4", "natural transcript");
  await click(".word-list button:nth-child(2)");
  await evaluate("document.querySelectorAll('.word-editor input[type=checkbox]')[0].click()");
  await evaluate("document.querySelectorAll('.word-editor input[type=checkbox]')[1].click()");
  await value(".word-editor textarea", "goe");
  await evaluate("document.querySelector('#transcript').focus();document.querySelector('#transcript').setSelectionRange(0,0)");
  await send("Input.insertText", {text:"now "});
  await wait("document.querySelector('#save-status').textContent==='Saved locally'", "autosave");
  let record = await api(0,0);
  assert.equal(record.status,"draft");
  assert.equal(record.values.words[2].text,"go");
  assert.equal(record.values.words[2].uncertain,true);
  assert.equal(record.values.words[2].filler,true);
  assert.deepEqual(record.values.words[2].alternatives,["goe"]);
  await click("#play");
  await wait("document.querySelector('#play').textContent==='Pause' && Number(document.querySelector('#seek').value)>0.1", "real media clock advances");
  await click("#play");
  await click("#complete");
  await wait("!document.querySelector('#dashboard').hidden", "annotation complete");
  await click(".session-card button.primary");
  await wait("!document.querySelector('#edit-completed').hidden", "completed annotation resumes");
  await click("#edit-completed");
  await wait("document.querySelector('#item-status').textContent==='Draft'", "completed result invalidated before correction");
  await click("#skip");
  await wait("!document.querySelector('#dashboard').hidden", "skip");
  await evaluate("document.querySelectorAll('.session-card button.primary')[2].click()");
  await wait("document.querySelector('#target-heading').textContent.startsWith('Target word:') && !document.querySelector('#workspace').hidden", "listening workspace");
  assert.equal(await evaluate("document.querySelectorAll('#fields input:checked').length"), 0);
  assert.equal(await evaluate("document.querySelector('#boundary-controls').hidden"), true);
  await value("#seek", "0.7");
  await wait("Math.abs(Number(document.querySelector('#seek').value)-0.7)<0.05", "seek");
  await click("#censored");
  await wait("document.querySelector('#censored').getAttribute('aria-pressed')==='true' && Math.abs(Number(document.querySelector('#seek').value)-0.7)<0.05", "synchronized switch");
  // Two rapid switches before either async move can finish must retain
  // the requested position, not the other element's previous clock.
  await click("#original");
  await value("#seek", "1.2");
  await wait("Math.abs(window.verificationMedia[0].currentTime-1.2)<0.05", "original seek");
  await evaluate("document.querySelector('#censored').click();document.querySelector('#original').click()");
  await wait("Math.abs(window.verificationMedia[0].currentTime-1.2)<0.05 && document.querySelector('#original').getAttribute('aria-pressed')==='true'", "rapid switching preserves actual clock");
  await click("#play");
  await wait("!window.verificationMedia[0].paused && window.verificationMedia[0].currentTime>1.25", "playing before rapid switches");
  await evaluate("document.querySelector('#censored').click();document.querySelector('#original').click()");
  await wait("!window.verificationMedia[0].paused && window.verificationMedia[1].paused && window.verificationMedia[0].currentTime>1.3", "rapid switching preserves playback without playing stale variant");
  await delay(150);
  assert.equal(await evaluate("window.verificationMedia[1].paused"),true,"stale variant must remain paused");
  await click("#play");
  await click("#zoom-in");
  await wait("!document.querySelector('#pan-label').hidden", "waveform zoom");
  await click("#fit");
  await drag(0.18,0.32);
  await wait("!document.querySelector('#region-play').disabled", "waveform selection");
  await click("#region-play");
  await wait("document.querySelector('#play').textContent==='Pause'", "selection playback");
  await wait("document.querySelector('#play').textContent==='Play'", "selection stops");
  await click("#region-loop");
  await wait("document.querySelector('#play').textContent==='Pause'", "loop starts");
  await delay(1400);
  assert.equal(await evaluate("document.querySelector('#play').textContent"), "Pause");
  await click("#region-loop");
  await click("#boundary-toggle");
  await click("#boundary-use");
  await wait("document.querySelector('#save-status').textContent==='Saved locally'", "optional boundary saved");
  record = await api(1,0);
  assert.ok(record.values.human_boundary.end>record.values.human_boundary.start);
  await drag(0.18,0.21);
  await wait("document.querySelector('#save-status').textContent==='Saved locally'", "dragged marker saved");
  await click("#boundary-remove");
  await wait("document.querySelector('#boundary-label').textContent==='No human marks'", "optional mark removed");
  await value("#speed","2","change");
  await click("#compare");
  await wait("document.querySelector('#original').getAttribute('aria-pressed')==='true' && document.querySelector('#play').textContent==='Pause'", "comparison original");
  await wait("document.querySelector('#censored').getAttribute('aria-pressed')==='true' && document.querySelector('#play').textContent==='Pause'", "comparison censored");
  await click("input[name=residue][value=unknown]");
  await click("input[name=neighbor_damage][value=no]");
  await click("#complete");
  await wait("document.querySelector('#item-heading').textContent.includes('Item 2 of 2')", "next mixed item");
  assert.equal(await evaluate("document.querySelector('#play').textContent"),"Play");
  record = await api(1,0);
  assert.equal(record.status,"complete");
  assert.equal(record.values.residue,"unknown");
  assert.equal(record.values.human_boundary,null);
  await click("#dashboard-button");
  await wait("!document.querySelector('#dashboard').hidden", "return to dashboard");
  await evaluate("document.querySelectorAll('.session-card button.primary')[1].click()");
  await wait("document.querySelector('#item-heading').textContent.includes('Annotation session 2')", "tone technical check");
  await value("#speed","1","change");
  await evaluate("((async () => {const context=new AudioContext();const analyser=context.createAnalyser();analyser.fftSize=4096;const source=context.createMediaElementSource(window.verificationMedia[0]);source.connect(analyser);analyser.connect(context.destination);await context.resume();window.verificationPitch=()=>{const bins=new Float32Array(analyser.frequencyBinCount);analyser.getFloatFrequencyData(bins);let best=1;for(let i=2;i<bins.length;i++)if(bins[i]>bins[best])best=i;return best*context.sampleRate/analyser.fftSize;};})())");
  await click("#play");
  await wait("Number(document.querySelector('#seek').value)>0.2", "tone media clock");
  await delay(300);
  const normalPitch = await evaluate("window.verificationPitch()");
  assert.ok(Math.abs(normalPitch-440)<30,"tone frequency at normal speed");
  await value("#speed","2","change");
  await delay(400);
  const fastPitch = await evaluate("window.verificationPitch()");
  assert.ok(Math.abs(fastPitch-normalPitch)<30,"actual output frequency preserved at double speed");
  await click("#play");
  // Simulate a transport failure on saves, then reload the real application.
  // The unsaved value must not appear in server state before explicit recovery.
  await evaluate("(()=>{const real=window.fetch;window.fetch=(url,options)=>options?.method==='POST'&&String(url).includes('/item/')?Promise.reject(new Error('fixture offline')):real(url,options);})()");
  await click("input[name=content][value=non-speech]");
  await click("input[name=non_speech_kind][value=music]");
  await wait("document.querySelector('#save-status').textContent.startsWith('Save failed')", "failed autosave is visible");
  record = await api(2,0);
  assert.equal(record.status,"not-started");
  // Mix corrupt and recoverable copies; do not assume storage key ordering.
  await evaluate("(()=>{const key=Object.keys(localStorage).find(k=>k.startsWith('muteinous-draft:'));const prefix=key.slice(0,key.lastIndexOf(':')+1);localStorage.setItem(prefix+'bad-json','{');localStorage.setItem(prefix+'bad-values',JSON.stringify({revision:'invalid-test-revision',values:{content:'speech',language:'english'}}));})()");
  await send("Page.reload");
  await wait("document.querySelectorAll('.session-card').length===3 && !document.querySelector('#dashboard').hidden", "reload dashboard");
  await evaluate("document.querySelectorAll('.session-card button.primary')[1].click()");
  await wait("document.querySelector('#item-heading').textContent.includes('Annotation session 2') && document.querySelectorAll('#recover-draft .recovery').length===3", "corrupt copies and interrupted draft offered independently");
  await evaluate("Array.from(document.querySelectorAll('#recover-draft .recovery')).find(group=>group.textContent.includes('different saved revision')).querySelector('button:nth-of-type(2)').click()");
  await wait("document.querySelector('#validation-error').textContent.startsWith('Recovery refused') && !document.querySelector('#save').disabled", "invalid recovery refused without locking controls");
  assert.equal((await api(2,0)).status,"not-started");
  assert.equal(await evaluate("document.querySelectorAll('#fields input:checked').length"),0,"saved answers remain visible");
  await click("#recover-draft .invalid-recovery button");
  await evaluate("Array.from(document.querySelectorAll('#recover-draft .recovery')).find(group=>group.textContent.includes('different saved revision')).querySelector('button:nth-of-type(3)').click()");
  await click("#recover-draft button:nth-of-type(2)");
  await wait("document.querySelector('#save-status').textContent==='Saved locally' && document.querySelector('input[name=non_speech_kind][value=music]')?.checked", "explicit recovery saved");
  record = await api(2,0);
  assert.equal(record.status,"draft");
  assert.equal(record.values.non_speech_kind,"music");
  assert.equal(foreign.length,0,"page initiated no external requests");
  console.log(version.product + ": generated-speech browser interaction contracts passed");
} finally {
  if (ws) ws.close();
  if (processHandle.exitCode === null) {
    processHandle.kill();
    await Promise.race([new Promise(resolve => processHandle.once("exit",resolve)), delay(3000)]);
  }
}
