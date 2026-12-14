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
const dialogs = [];
const intercepted = [];
let expectingReloadBeforeUnload = false;
let reloadsWithWarning = 0;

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

// Media and wall clocks are each sampled in one page evaluation, so both windows share exact endpoints.
async function clockRate(seconds) {
  const sample = "({media:window.verificationMedia[0].currentTime,wall:performance.now(),paused:window.verificationMedia[0].paused})";
  const first = await evaluate(sample);
  await delay(seconds * 1000);
  const last = await evaluate(sample);
  assert.ok(!first.paused && !last.paused, "clock sampled while playing: " + JSON.stringify({first, last}));
  return {rate: (last.media - first.media) / ((last.wall - first.wall) / 1000), start: first.media, end: last.media};
}

// Recovery copies carry a data-copy-key attribute so tests can address one copy.
const copyGroup = key => "document.querySelector(" + JSON.stringify('#recover-draft [data-copy-key="' + key + '"]') + ")";
const copyButton = (key, label) => "Array.from(" + copyGroup(key) + "?.querySelectorAll('button') ?? []).find(b=>b.textContent===" + JSON.stringify(label) + ")";
const failingPosts = "(()=>{window.realFetch=window.realFetch||window.fetch;window.fetch=(url,options)=>options?.method==='POST'&&String(url).includes('/item/')?Promise.reject(new Error('fixture offline')):window.realFetch(url,options);})()";

// A reload as the user does it. The page warns only when it holds unsaved work; the expectation is recorded for the dialog check.
async function reloadWithUnsavedWork(label) {
  expectingReloadBeforeUnload = true;
  reloadsWithWarning++;
  await send("Page.reload");
  await wait("document.querySelectorAll('.session-card').length===3 && !document.querySelector('#dashboard').hidden", label);
  expectingReloadBeforeUnload = false;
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
      dialogs.push({message: message.params.message, type: message.params.type, expectedReload: expectingReloadBeforeUnload});
      send("Page.handleJavaScriptDialog", {accept: true}).catch(() => {});
    } else if (message.method === "Fetch.requestPaused") {
      intercepted.push(message.params.request.url);
      send("Fetch.failRequest", {requestId: message.params.requestId, errorReason: "Failed"}).catch(() => {});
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
  await click('.session-card[data-session-kind="annotation"] button.primary');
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
  await click('.session-card[data-session-kind="annotation"] button.primary');
  await wait("!document.querySelector('#edit-completed').hidden", "completed annotation resumes");
  await click("#edit-completed");
  await wait("document.querySelector('#item-status').textContent==='Draft'", "completed result invalidated before correction");
  await click("#skip");
  await wait("!document.querySelector('#dashboard').hidden", "skip");
   await evaluate("document.querySelector('.session-card[data-session-kind=\"listening\"] .item-list button:first-child').click()");
  await wait("document.querySelector('#target-heading').textContent.startsWith('Target word:') && !document.querySelector('#workspace').hidden", "listening workspace");
  assert.equal(await evaluate("document.activeElement===document.querySelector('#item-heading')"),true,"item heading receives focus");
  await send("Input.dispatchKeyEvent", {type:"keyDown",key:"]",code:"BracketRight"});
  await wait("document.querySelector('#item-heading').textContent.includes('Item 2')", "next keyboard shortcut");
  await send("Input.dispatchKeyEvent", {type:"keyDown",key:"[",code:"BracketLeft"});
  await wait("document.querySelector('#item-heading').textContent.includes('Item 1')", "previous keyboard shortcut");
  assert.equal(await evaluate("document.querySelectorAll('#fields input:checked').length"), 0);
  await value("#seek", "2.5");
  await click("#back");
  await wait("Math.abs(Number(document.querySelector('#seek').value)-0.5)<0.05", "two-second backward jump");
  await click("#forward");
  await wait("Math.abs(Number(document.querySelector('#seek').value)-2.5)<0.05", "two-second forward jump");
  await value("#seek", String(await evaluate("Number(document.querySelector('#seek').max)-0.5")));
  await click("#forward");
  await wait("Math.abs(Number(document.querySelector('#seek').value)-Number(document.querySelector('#seek').max))<0.05", "forward jump clamps at clip end");
  await value("#seek", "0");
  await click("#back");
  await wait("Number(document.querySelector('#seek').value)<0.05", "backward jump clamps at clip start");
  await value("#seek", "0.5");
  await click("#restart");
  await wait("Number(document.querySelector('#seek').value)<0.05", "restart");
  await value("#volume", "0.4");
  assert.equal(await evaluate("window.verificationMedia[0].volume"),0.4,"volume slider updates active media");
  await send("Input.dispatchKeyEvent", {type:"keyDown",key:" ",code:"Space"});
  await wait("document.querySelector('#play').textContent==='Pause'", "space shortcut toggles playback on");
  await send("Input.dispatchKeyEvent", {type:"keyDown",key:" ",code:"Space"});
  await wait("document.querySelector('#play').textContent==='Play'", "space shortcut toggles playback off");
  assert.equal(await evaluate("document.querySelector('#boundary-controls').hidden"), true);
  await value("#seek", "0.7");
  await wait("Math.abs(Number(document.querySelector('#seek').value)-0.7)<0.05", "seek");
  await click("#censored");
  await wait("document.querySelector('#censored').getAttribute('aria-pressed')==='true' && Math.abs(Number(document.querySelector('#seek').value)-0.7)<0.05", "synchronized switch");
  await send("Input.dispatchKeyEvent", {type:"keyDown",key:"o",code:"KeyO"});
  await wait("document.querySelector('#original').getAttribute('aria-pressed')==='true'", "O shortcut switches original");
  await send("Input.dispatchKeyEvent", {type:"keyDown",key:"v",code:"KeyV"});
  await wait("document.querySelector('#censored').getAttribute('aria-pressed')==='true'", "V shortcut switches censored");
  await evaluate("document.querySelector('#fields textarea').focus()");
  await click("#original");
  await send("Input.dispatchKeyEvent", {type:"keyDown",key:"v",code:"KeyV"});
   assert.equal(await evaluate("document.activeElement===document.querySelector('#fields textarea') && document.querySelector('#original').getAttribute('aria-pressed')==='true'"),true,"shortcuts ignored while typing in an actual textarea");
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
  const staleCheckStart = Date.now();
  while (Date.now() - staleCheckStart < 600) {
    assert.equal(await evaluate("window.verificationMedia[1].paused"),true,"stale variant remains paused during observation");
    await delay(100);
  }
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
  await drag(0.24,0.34);
  await click("#boundary-use");
  await click("#boundary-reset");
  await wait("document.querySelector('#boundary-label').textContent==='No human marks'", "reset returns to saved empty boundary");
  await drag(0.18,0.32);
  await click("#boundary-use");
  await wait("document.querySelector('#save-status').textContent==='Saved locally'", "optional boundary saved");
  await click("#dashboard-button");
  await wait("!document.querySelector('#dashboard').hidden", "saved boundary reload dashboard");
  await click('.session-card[data-session-kind="listening"] .item-list button');
  await wait("!document.querySelector('#workspace').hidden", "saved boundary reopened");
  await click("#boundary-toggle");
  const savedBoundary = await evaluate("document.querySelector('#boundary-label').textContent");
  await drag(0.4,0.5);
  await click("#boundary-use");
  await click("#boundary-reset");
  assert.equal(await evaluate("document.querySelector('#boundary-label').textContent"),savedBoundary,"reset restores the loaded saved boundary after Use selection");
  record = await api(1,0);
  assert.ok(record.values.human_boundary.end>record.values.human_boundary.start);
  await drag(0.18,0.21);
  await wait("document.querySelector('#save-status').textContent==='Saved locally'", "dragged marker saved");
  await click("#boundary-remove");
  await wait("document.querySelector('#boundary-label').textContent==='No human marks'", "optional mark removed");
  await value("#speed","2","change");
  assert.equal(await evaluate("window.verificationMedia[0].playbackRate"),2,"double playback rate applied");
  assert.equal(await evaluate("window.verificationMedia[0].preservesPitch ?? window.verificationMedia[0].webkitPreservesPitch"),true,"pitch preservation enabled");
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
  assert.equal(await evaluate("document.activeElement===document.querySelector('#dashboard h2')"),true,"dashboard heading receives focus");
  await value('.session-card[data-session-kind="annotation"] select', "skipped", "change");
  assert.equal(await evaluate("document.querySelector('.session-card[data-session-kind=\"annotation\"] .item-list button').textContent.includes('Skipped')"),true,"status filter shows skipped items");
  await value('.session-card[data-session-kind="annotation"] select', "uncertain", "change");
  assert.equal(await evaluate("document.querySelector('.session-card[data-session-kind=\"annotation\"] .item-list button').textContent.includes('?')"),true,"uncertain filter shows uncertain items");
  await evaluate("document.querySelectorAll('.session-card[data-session-kind=\"annotation\"] button.primary')[1].click()");
  await wait("document.querySelector('#item-heading').textContent.includes('Annotation session 2')", "tone technical check");
  await value("#speed","1","change");
  await evaluate("((async () => {const context=new AudioContext();const analyser=context.createAnalyser();analyser.fftSize=4096;const source=context.createMediaElementSource(window.verificationMedia[0]);source.connect(analyser);analyser.connect(context.destination);await context.resume();window.verificationPitch=()=>{const bins=new Float32Array(analyser.frequencyBinCount);analyser.getFloatFrequencyData(bins);let best=1;for(let i=2;i<bins.length;i++)if(bins[i]>bins[best])best=i;return best*context.sampleRate/analyser.fftSize;};})())");
  await click("#play");
   await wait("Number(document.querySelector('#seek').value)>0.2", "tone media clock");
   const toneDuration = await evaluate("window.verificationMedia[0].duration");
   assert.ok(toneDuration >= 6, "generated tone duration is available and at least six seconds");
    const normalFrames = [];
   for (let i = 0; i < 5; i++) {
     normalFrames.push(await evaluate("({pitch:window.verificationPitch(),time:window.verificationMedia[0].currentTime})"));
     await delay(100);
   }
    assert.ok(normalFrames.every(frame => Math.abs(frame.pitch-440)<30), "fresh analyser frames near 440Hz at normal speed: " + JSON.stringify(normalFrames));
    assert.ok(normalFrames.at(-1).time > normalFrames[0].time, "tone clock moves across normal-speed analyser frames");
    assert.ok(normalFrames.every(frame => frame.time > 0 && frame.time < toneDuration), "normal-speed pitch samples remain inside generated tone: " + JSON.stringify(normalFrames));
    const normalPitch = normalFrames.at(-1).pitch;
    const normalClock = await clockRate(1.2);
    assert.ok(normalClock.rate > 0.7 && normalClock.rate < 1.3, "normal-speed control: media clock tracks wall time over the same window: " + JSON.stringify(normalClock));
   await click("#restart");
   await wait("window.verificationMedia[0].currentTime<0.05 && Number(document.querySelector('#seek').value)<0.05", "restart tone before double-speed measurement");
   await value("#speed","2","change");
   await wait("window.verificationMedia[0].currentTime>0.1", "double-speed tone playback advances before pitch samples");
  assert.equal(await evaluate("window.verificationMedia[0].playbackRate"),2,"double playback rate applied");
  assert.equal(await evaluate("window.verificationMedia[0].preservesPitch ?? window.verificationMedia[0].webkitPreservesPitch"),true,"pitch preservation enabled");
   const fastFrames = [];
   for (let i = 0; i < 5; i++) {
     fastFrames.push(await evaluate("({pitch:window.verificationPitch(),time:window.verificationMedia[0].currentTime})"));
     await delay(100);
   }
    assert.ok(fastFrames.every(frame => Math.abs(frame.pitch-440)<30), "fresh analyser frames near 440Hz at double speed: " + JSON.stringify(fastFrames));
    assert.ok(fastFrames.at(-1).time > fastFrames[0].time, "tone clock moves across double-speed analyser frames");
    assert.ok(fastFrames.every(frame => frame.time > 0 && frame.time < toneDuration), "double-speed pitch samples remain inside generated tone: " + JSON.stringify(fastFrames));
    const fastPitch = fastFrames.at(-1).pitch;
    const fastClock = await clockRate(1.2);
    assert.ok(fastClock.rate > 1.3, "media clock exceeds 1.3x wall time over the same window: " + JSON.stringify(fastClock));
    assert.ok(fastClock.start > 0 && fastClock.end < toneDuration, "double-speed clock measurement remains within generated tone: " + JSON.stringify({fastClock, toneDuration}));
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
   const [preReloadKey, preReloadValue] = await evaluate("(()=>{const k=Object.keys(localStorage).find(k=>k.includes(':2:0:')&&String(localStorage.getItem(k)).includes('music'));return [k,localStorage.getItem(k)];})()");
    assert.ok(preReloadKey, "unsaved copy exists before the reload");
    await reloadWithUnsavedWork("reload dashboard");
    await evaluate("document.querySelectorAll('.session-card[data-session-kind=\"annotation\"] button.primary')[1].click()");
    await wait("document.querySelector('#item-heading').textContent.includes('Annotation session 2') && document.querySelectorAll('#recover-draft .recovery').length===3", "reloaded page lists corrupt, stale and pre-reload copies");
    assert.equal(await evaluate(copyGroup(preReloadKey) + "!==null"), true, "pre-reload copy is listed like any other copy");
    await evaluate("Array.from(document.querySelectorAll('#recover-draft .recovery')).find(group=>group.textContent.includes('different saved revision')).querySelector('button:nth-of-type(2)').click()");
    await wait("document.querySelector('#validation-error').textContent.startsWith('Recovery refused') && !document.querySelector('#save').disabled", "invalid recovery refused without locking controls");
    assert.equal((await api(2,0)).status,"not-started");
    assert.equal(await evaluate("document.querySelectorAll('#fields input:checked').length"),0,"saved answers remain visible");
    await click("#recover-draft .invalid-recovery button");
    await wait("!document.querySelector('#recover-draft .invalid-recovery')", "unreadable copy discarded");
    // A new edit before recovery must leave the pre-reload copy intact and still listed.
    await value("#fields textarea", "post-reload edit");
    await wait("document.querySelector('#save-status').textContent==='Saved locally'", "post-reload edit saved before recovery");
    assert.equal(await evaluate("localStorage.getItem(" + JSON.stringify(preReloadKey) + ")===" + JSON.stringify(preReloadValue)), true, "post-reload edit left the pre-reload copy intact");
    await wait(copyGroup(preReloadKey) + "!==null", "pre-reload copy still listed after the post-reload edit");
    // Restore is refused with feedback while this item has unsaved edits; the copy is kept.
    await evaluate(failingPosts);
    await value("#fields textarea", "unsaved before restore");
    await wait("document.querySelector('#save-status').textContent.startsWith('Save failed')", "unsaved edits fail to save");
    await evaluate("(" + copyButton(preReloadKey, "Restore as draft") + ").click()");
    await wait("document.querySelector('#validation-error').textContent.startsWith('Save your unsaved edits')", "restore explains that unsaved edits come first");
    assert.equal(await evaluate(copyGroup(preReloadKey) + "!==null"), true, "copy kept while unsaved edits block restore");
    await evaluate("window.fetch=window.realFetch");
    await click("#save");
    await wait("document.querySelector('#save-status').textContent==='Saved locally'", "unsaved edits saved before restore");
    await evaluate("(" + copyButton(preReloadKey, "Restore as draft") + ").click()");
    await wait("document.querySelector('#save-status').textContent==='Saved locally' && document.querySelector('input[name=non_speech_kind][value=music]')?.checked", "explicit restore saved");
    assert.equal(await evaluate("localStorage.getItem(" + JSON.stringify(preReloadKey) + ")"), null, "restored copy is consumed");
    record = await api(2,0);
    assert.equal(record.status,"draft");
    assert.equal(record.values.non_speech_kind,"music");
    // A reload with nothing unsaved shows no unsaved-work warning.
    const warningsBefore = dialogs.filter(({type}) => type === "beforeunload").length;
    await send("Page.reload");
    await wait("document.querySelectorAll('.session-card').length===3 && !document.querySelector('#dashboard').hidden", "clean reload dashboard");
    assert.equal(dialogs.filter(({type}) => type === "beforeunload").length, warningsBefore, "clean reload shows no unsaved-work warning");
    await wait("!document.querySelector('#dashboard').hidden", "dashboard before failed reload regression");
   await evaluate("document.querySelector('.session-card[data-session-kind=\"listening\"] .item-list button:first-child').click()");
   await wait("!document.querySelector('#workspace').hidden", "listening item for reload regression");
   const reloadInitial = await evaluate("({status:document.querySelector('#item-status').textContent, inert:document.querySelector('#fields').inert, index:document.querySelector('#item-heading').textContent})");
   if (reloadInitial.status.startsWith("Completed")) {
     await click("#edit-completed");
     await wait("document.querySelector('#item-status').textContent==='Draft'", "completed reload fixture reopened as draft");
   }
   await evaluate("(()=>{window.realFetch=window.fetch;window.failedSaveCalls=0;window.failedGets=0;window.cursorFailures=0;window.failGets=false;window.failCursor=false;window.fetch=(url,options)=>{const text=String(url);if(options?.method==='POST'&&text.includes('/item/')){window.failedSaveCalls++;return Promise.reject(new Error('fixture offline'));}if(!options?.method&&text.includes('/item/')&&window.failGets){window.failedGets++;return Promise.reject(new Error('fixture GET offline'));}if(options?.method==='POST'&&text.includes('/cursor/')&&window.failCursor){window.cursorFailures++;return Promise.reject(new Error('fixture cursor offline'));}return window.realFetch(url,options);};})()");
    // Item writes stay refused for the whole section, so the timed autosave retry armed by a refused discard also fails. Assertions wait on that retry instead of racing it.
    await value("#fields textarea", "reload recovery draft");
    await wait("document.querySelector('#save-status').textContent.startsWith('Save failed') && window.failedSaveCalls>=1", "reload regression autosave failure");
    const recoveryCopyKept = "Object.keys(localStorage).some(k=>k.startsWith('muteinous-draft:') && String(localStorage.getItem(k)).includes('reload recovery draft'))";
    const reloadError = "document.querySelector('#global-error').textContent==='Could not contact the local server. Your changes are not confirmed saved.'";
    await evaluate("window.failGets=true");
    await click("#reload-item");
    await wait(reloadError + " && window.failedGets>=1 && window.failedSaveCalls>=2 && document.querySelector('#save-status').textContent.startsWith('Save failed') && !document.querySelector('#dashboard-button').disabled", "failed reload GET settled after its retry");
    assert.equal(await evaluate("document.querySelector('#item-status').textContent.includes('Unsaved changes') && !document.querySelector('#reload-item').hidden"), true, "failed reload preserves dirty UI state");
    assert.equal(await evaluate(recoveryCopyKept), true, "failed reload keeps the recovery copy");
    await evaluate("window.failGets=false;window.failCursor=true");
    await click("#reload-item");
    await wait(reloadError + " && window.cursorFailures>=1 && window.failedSaveCalls>=3 && document.querySelector('#save-status').textContent.startsWith('Save failed') && !document.querySelector('#dashboard-button').disabled", "failed reload cursor request settled after its retry");
    assert.equal(await evaluate("document.querySelector('#item-status').textContent.includes('Unsaved changes') && !document.querySelector('#reload-item').hidden"), true, "failed cursor request preserves dirty UI state");
    assert.equal(await evaluate(recoveryCopyKept), true, "failed cursor request keeps the recovery copy");
  await evaluate("window.fetch=window.realFetch");
  await click("#next");
  await wait("document.querySelector('#item-heading').textContent.includes('Item 2')", "next saves recovered edits as draft");
  record = await api(1,0);
  assert.equal(record.values.note,"reload recovery draft","failed reload edit saved before navigation");
  // A recovery copy from an earlier revision must not make a completed item draft; only the explicit correction action may.
  const completedBase = await api(1,1);
  assert.equal(completedBase.status,"not-started");
  const staleKey = await evaluate("(async()=>{const {state_id}=await fetch('/api/sessions').then(r=>r.json());return 'muteinous-draft:'+state_id+':1:1:stale-revision-copy';})()");
  await evaluate("localStorage.setItem(" + JSON.stringify(staleKey) + "," + JSON.stringify(JSON.stringify({revision:completedBase.revision, values:{...completedBase.values, note:"stale recovery copy"}})) + ")");
  await click("input[name=residue][value=none]");
  await click("input[name=neighbor_damage][value=no]");
  await click("#complete");
  await wait("!document.querySelector('#dashboard').hidden", "stale-copy listening item completed");
  await click('.session-card[data-session-kind="listening"] .item-list button:nth-child(2)');
  await wait("!!(" + copyButton(staleKey, "Restore as draft") + ")", "recovery copy offered for completed item");
  assert.equal(await evaluate("document.querySelector('#item-status').textContent==='Completed' && !document.querySelector('#edit-completed').hidden"), true, "completed item reopened beside the recovery copy");
  assert.deepEqual(await evaluate("(()=>{const b=" + copyButton(staleKey, "Restore as draft") + ";return {disabled:b.disabled};})()"), {disabled:true}, "restore disabled for completed item");
  await evaluate("(()=>{const b=" + copyButton(staleKey, "Restore as draft") + ";b.disabled=false;b.click();})()");
  await wait("document.querySelector('#validation-error').textContent.startsWith('Edit the completed item first')", "handler refuses restore over completed item");
  assert.equal((await api(1,1)).status,"complete","refused restore leaves completed item complete");
  assert.equal(await evaluate("localStorage.getItem(" + JSON.stringify(staleKey) + ")!==null"),true,"recovery copy retained after refused restore");
  await click("#edit-completed");
  await wait("document.querySelector('#item-status').textContent==='Draft'", "explicit correction durably reopens completed item");
  assert.equal((await api(1,1)).status,"draft");
  await wait("(()=>{const b=" + copyButton(staleKey, "Restore as draft") + ";return !!b&&!b.disabled;})()", "restore offered after explicit correction");
  await evaluate("(" + copyButton(staleKey, "Restore as draft") + ").click()");
  await wait("document.querySelector('#item-status').textContent==='Draft' && document.querySelector('#fields textarea').value==='stale recovery copy'", "restore applies after explicit correction");
  assert.equal((await api(1,1)).values.note,"stale recovery copy","explicitly corrected item restored from the copy");
  assert.equal(await evaluate("localStorage.getItem(" + JSON.stringify(staleKey) + ")===null"),true,"restored copy is consumed");
  // Navigation intent silences the item before a pending save settles. A refused navigation keeps dirty answers and playback resumes; an accepted one stops audio.

  const holdSaves = "(()=>{window.realFetch=window.realFetch||window.fetch;window.heldSaves=[];window.fetch=(url,options)=>{if(options?.method==='POST'&&String(url).includes('/item/'))return new Promise((resolve,reject)=>window.heldSaves.push({release:()=>resolve(window.realFetch(url,options)),fail:()=>reject(new Error('fixture held save offline'))}));return window.realFetch(url,options)};})()";
  await click("#play");
  await wait("!window.verificationMedia[0].paused && window.verificationMedia[0].currentTime>0.05", "playing before navigation stops");
  await evaluate(holdSaves);
  await value("#fields textarea", "navigation dirty draft");
  await wait("window.heldSaves.length===1", "autosave held before previous-item navigation");
  await click("#previous");
  await wait("document.querySelector('#previous').disabled", "previous-item navigation busy");
  assert.equal(await evaluate("window.verificationMedia[0].paused"), true, "navigation intent stops playback while its save is pending");
  await evaluate("document.querySelector('#play').click()");
  await evaluate("document.activeElement?.blur()");
  await send("Input.dispatchKeyEvent", {type:"keyDown",key:" ",code:"Space"});
  await delay(400);
  assert.equal(await evaluate("window.verificationMedia[0].paused && document.querySelector('#item-heading').textContent.includes('Item 2 of 2')"), true, "busy navigation cannot restart playback");
  await evaluate("window.heldSaves[0].fail()");
  await wait("!document.querySelector('#previous').disabled && document.querySelector('#save-status').textContent.startsWith('Save failed')", "refused navigation settles");
  assert.equal(await evaluate("document.querySelector('#item-heading').textContent.includes('Item 2 of 2') && document.querySelector('#fields textarea').value==='navigation dirty draft' && document.querySelector('#item-status').textContent.includes('Unsaved changes')"), true, "refused navigation keeps dirty answers");
  await click("#play");
  await wait("!window.verificationMedia[0].paused", "playback resumes after refused navigation");
  await evaluate(holdSaves);
  await evaluate("document.querySelector('#dashboard-button').click()");
  await wait("window.heldSaves.length===1 && document.querySelector('#dashboard-button').disabled", "dashboard navigation waits for its save");
  assert.equal(await evaluate("window.verificationMedia[0].paused"), true, "dashboard navigation intent stops playback while its save is pending");
  await evaluate("document.querySelector('#play').click()");
  await delay(400);
  assert.equal(await evaluate("window.verificationMedia[0].paused && document.querySelector('#dashboard').hidden"), true, "busy dashboard navigation cannot restart playback");
  await evaluate("window.heldSaves[0].release()");
  await wait("!document.querySelector('#dashboard').hidden", "dashboard navigation completes after its save");
  assert.equal(await evaluate("window.verificationMedia[0].paused"), true, "accepted navigation leaves audio stopped");
  assert.equal((await api(1,1)).values.note,"navigation dirty draft","dirty answers saved before dashboard navigation");
  await evaluate("window.fetch=window.realFetch");
  await click('.session-card[data-session-kind="listening"] .item-list button:nth-child(2)');
  await wait("!document.querySelector('#workspace').hidden", "listening item reopened after navigation");
  const listeningPrefix = await evaluate("(async()=>{const {state_id}=await fetch('/api/sessions').then(r=>r.json());return 'muteinous-draft:'+state_id+':1:1:';})()");
// Discard reload: autosave must not publish the draft being dropped while its replacement loads; a refused discard keeps the draft and its copy.
  const discardFixture = "(()=>{window.realFetch=window.realFetch||window.fetch;window.postCount=0;window.heldGets=[];window.holdGet=false;window.fetch=(url,options)=>{const text=String(url);if(options?.method==='POST'&&text.includes('/item/')){window.postCount++;return Promise.reject(new Error('fixture offline'));}if(!options?.method&&text.includes('/item/')&&window.holdGet){return new Promise((resolve,reject)=>window.heldGets.push({release:()=>resolve(window.realFetch(url,options)),fail:()=>reject(new Error('fixture GET offline'))}));}return window.realFetch(url,options);};})()";
  await evaluate(discardFixture);
  await value("#fields textarea", "discard candidate");
  await wait("document.querySelector('#save-status').textContent.startsWith('Save failed')", "discard candidate unsaved");
  await evaluate("(()=>{window.postCount=0;window.holdGet=true;const t=document.querySelector('#fields textarea');t.value='discard candidate 2';t.dispatchEvent(new Event('input',{bubbles:true}));document.querySelector('#reload-item').click();})()");
  await wait("window.heldGets.length===1", "discard replacement request held");
  await delay(700);
  assert.equal(await evaluate("window.postCount"), 0, "autosave did not publish the draft being discarded");
  await evaluate("window.heldGets[0].fail()");
  await wait("document.querySelector('#global-error').textContent==='Could not contact the local server. Your changes are not confirmed saved.' && !document.querySelector('#dashboard-button').disabled", "refused discard settles");
  assert.equal(await evaluate("document.querySelector('#item-status').textContent.includes('Unsaved changes') && document.querySelector('#fields textarea').value==='discard candidate 2'"), true, "refused discard keeps the unsaved draft");
  assert.equal(await evaluate("Object.keys(localStorage).some(k=>k.startsWith(" + JSON.stringify(listeningPrefix) + ")&&String(localStorage.getItem(k)).includes('discard candidate 2'))"), true, "refused discard keeps its recovery copy");
  await wait("window.postCount>=1 && document.querySelector('#save-status').textContent.startsWith('Save failed')", "resumed autosave attempt settles");
  await evaluate("(()=>{window.fetch=window.realFetch;window.holdGet=false;})()");
  await evaluate("document.querySelector('#reload-item').click()");
  await wait("document.querySelector('#fields textarea').value==='navigation dirty draft' && document.querySelector('#save-status').textContent==='Saved locally'", "discard restores the saved version");
  assert.equal(await evaluate("Object.keys(localStorage).some(k=>k.startsWith(" + JSON.stringify(listeningPrefix) + ")&&String(localStorage.getItem(k)).includes('discard candidate'))"), false, "successful discard clears its own recovery copy");
   await click("#dashboard-button");
   await wait("!document.querySelector('#dashboard').hidden", "dashboard before censored failure regression");
   await send("Network.setCacheDisabled", {cacheDisabled:true});
   await send("Fetch.enable", {patterns:[{urlPattern:"*censored",requestStage:"Request"}]});
   await evaluate("document.querySelector('.session-card[data-session-kind=\"listening\"] .item-list button:first-child').click()");
   await wait("!document.querySelector('#workspace').hidden", "listening item before censored failure");
   await until(() => intercepted.some(url => url.includes("/audio/0/censored")), "censored audio preload intercepted");
   assert.ok(intercepted.some(url => url.endsWith("/audio/0/censored")), "expected censored audio URL intercepted: " + intercepted.join(" | "));
   const audioBeforeSwitch = await evaluate("({item:document.querySelector('#item-heading').textContent,variant:document.querySelector('#censored').getAttribute('aria-pressed'),readyState:window.verificationMedia[1].readyState,error:window.verificationMedia[1].error?.code??null,src:window.verificationMedia[1].currentSrc})");
   assert.ok(audioBeforeSwitch.src.endsWith("/audio/0/censored"), "censored media source is loaded: " + JSON.stringify(audioBeforeSwitch));
   await evaluate("document.querySelector('#audio-error').hidden=true;document.querySelector('#audio-error').textContent=''");
   await click("#censored");
   await wait("document.querySelector('#audio-error').textContent==='Playback failed. Try playing the audio again.'", "failed preloaded censored audio is reported; fixture=" + JSON.stringify({audioBeforeSwitch, intercepted}), 10000);
// Recovery after a failed censored audio load: an unsaved edit survives a reload and can be discarded explicitly.
    await evaluate(failingPosts);
    await value("#fields textarea", "censored recovery draft");
    await wait("document.querySelector('#save-status').textContent.startsWith('Save failed')", "censored-item edit unsaved");
    const censoredKey = await evaluate("Object.keys(localStorage).find(k=>k.includes(':1:0:')&&String(localStorage.getItem(k)).includes('censored recovery draft'))");
    assert.ok(censoredKey, "censored-item copy exists before the reload");
    await reloadWithUnsavedWork("reload after censored failure");
    await evaluate("document.querySelector('.session-card[data-session-kind=\"listening\"] .item-list button:first-child').click()");
    await wait("!document.querySelector('#workspace').hidden && " + copyGroup(censoredKey) + "!==null", "censored-item copy listed after reload");
    await evaluate("(" + copyButton(censoredKey, "Discard local draft") + ").click()");
    await wait("localStorage.getItem(" + JSON.stringify(censoredKey) + ")===null", "explicit discard removes the copy");
    assert.equal(await evaluate("document.querySelector('#fields textarea').value"), (await api(1,0)).values.note, "discard leaves the saved answers");
    const CONFIRMATIONS = [
     "Changing to non-speech clears the transcript. Continue?",
     "Changing the language clears the English transcript. Continue?",
     "Reload the saved version? Unsaved changes in this tab will be discarded. Copy the draft first if needed.",
     "Replace the saved answers with this recovery copy?",
     "Permanently discard this recovery copy? If another open tab or window wrote it, that tab loses this copy.",
     "Permanently discard this unreadable local recovery copy?",
    ];
    // A beforeunload warning is accepted only for a reload this script performed with unsaved work; confirmations must be confirm dialogs with a known message.
    assert.ok(dialogs.every(({message, type, expectedReload}) => type === "beforeunload"
      ? expectedReload && (message === "" || message === "Changes you made may not be saved.")
      : type === "confirm" && CONFIRMATIONS.includes(message)), "unexpected dialog: " + JSON.stringify(dialogs));
    assert.equal(dialogs.filter(({type}) => type === "beforeunload").length, reloadsWithWarning, "one unsaved-changes warning per reload with unsaved work");
    assert.equal(foreign.length,0,"page initiated no external requests");
  console.log(version.product + ": generated-speech browser interaction contracts passed");
} finally {
  if (ws) ws.close();
  if (processHandle.exitCode === null) {
    processHandle.kill();
    await Promise.race([new Promise(resolve => processHandle.once("exit",resolve)), delay(3000)]);
  }
}
