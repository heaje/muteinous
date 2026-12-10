"use strict";
const token = new URLSearchParams(location.search).get("token");
const api = (path, options={}) => fetch(path, {...options, headers:{...(options.headers||{}), "X-Token":token}});
const $ = id => document.getElementById(id);
let clips=[], at=0, annotation=null, audio=null, buffer=null, audioContext=null, duration=0, playhead=0, selected=-1, zoom=1, viewStart=0, looping=false, dirty=false, timer=null, playingSource=null, editRevision=0, saveQueue=Promise.resolve(), switching=false;
const canvas=$("wave"), ctx=canvas.getContext("2d");
function msg(text=""){ $("error").textContent=text; }
function changed(){editRevision++;dirty=true; $("saved").textContent="Unsaved changes";$("saveMessage").textContent="";clearTimeout(timer); timer=setTimeout(()=>save(),700);}
function current(){return clips[at]}
function headers(){return {"Content-Type":"application/json","X-Token":token}}
function timingToolsShown(){return $("showTimingTools").checked}
function hasOneTimingEdge(word){return (word.start==null)!==(word.end==null)}
function refreshMissingFlag(row,word){row?.classList.toggle("missing",timingToolsShown()&&hasOneTimingEdge(word))}
async function loadClip(index){
  if(!clips.length||switching)return;
  stopPlayback();switching=true;clearTimeout(timer);$("main").setAttribute("aria-busy","true");$("main").style.pointerEvents="none";
 try{
  // Finish all writes while the old index and annotation are still paired.
  await saveQueue.catch(()=>false);
  annotation=null;
  at=Math.max(0,Math.min(index,clips.length-1));
  const r=await api(`/api/annotation/${current().clip_id}`); annotation=await r.json(); selected=-1; playhead=0; buffer=null; audio=null; msg("");
  $("clip").textContent=current().clip_id; $("position").textContent=`Clip ${at+1} of ${clips.length}`; $("count").textContent=`${clips.filter(c=>c.status==="complete").length} complete`;
  $("prev").disabled=at===0; $("next").disabled=at===clips.length-1;
  fill(); draw();
  const requestedClip=current().clip_id;
   try{audio=await (await api(`/clips/${requestedClip}.wav`)).arrayBuffer(); if(!audioContext)audioContext=new (window.AudioContext||window.webkitAudioContext)(); buffer=await audioContext.decodeAudioData(audio); duration=buffer.duration; draw();}
  catch(e){duration=current().duration_seconds; msg("This clip could not be decoded. You can skip it and continue.");}
 }finally{switching=false;$("main").removeAttribute("aria-busy");$("main").style.pointerEvents="";}
}
function fill(){
 $("content").value=annotation.content||"speech"; $("language").value=annotation.language||""; $("kind").value=annotation.non_speech_kind||""; $("speakers").value=annotation.speaker_count??1; $("overlap").checked=!!annotation.overlap; $("note").value=annotation.quality_note||"";
 $("transcript").value=(annotation.words||[]).map(w=>w.text).join(" "); renderRows(); renderSpans(); toggleSpeech();
}
function wordRow(w,i){
  // Resolve the word by index inside handlers: autosave mutates/replaces data while row handlers remain alive.
  const word=()=>annotation.words[i];
  const row=document.createElement("div"); row.className="word"+(selected===i?" selected":""); row.dataset.wordIndex=i;refreshMissingFlag(row,w);
  row.onclick=()=>{selected=i;draw();$("words").querySelectorAll(".word").forEach((item,index)=>item.classList.toggle("selected",index===selected));};
  const primary=document.createElement("div");primary.className="primary";
  const timing=document.createElement("div");timing.className="timing-tools";
  const secondary=document.createElement("div");secondary.className="secondary timing-tools";
 const input=(value,type,placeholder,key,handler)=>{
  const el=document.createElement("input");el.value=value;el.type=type;el.placeholder=placeholder;el.dataset.focusKey=`${i}-${key}`;el.setAttribute("aria-label",placeholder);el.oninput=()=>handler(el);return el;
 };
  const text=input(w.text,"text","Word","text",el=>{word().text=el.value;$("transcript").value=annotation.words.map(item=>item.text).join(" ");changed();});
  const start=input(w.start??"","number","Start (s)","start",el=>{const currentWord=word();currentWord.start=el.value===""?null:Number(el.value);refreshMissingFlag(row,currentWord);changed();draw();});
  start.classList.add("time-input");
  start.step=".001";
  const end=input(w.end??"","number","End (s)","end",el=>{const currentWord=word();currentWord.end=el.value===""?null:Number(el.value);refreshMissingFlag(row,currentWord);changed();draw();});
  end.classList.add("time-input");
  end.step=".001";
  const mark=(parent,label,fn,key)=>{const b=document.createElement("button");b.textContent=label;b.dataset.focusKey=`${i}-${key}`;b.onclick=fn;parent.append(b);};
  const setTime=(edge)=>{word()[edge]=playhead;changed();draw();renderRows({focusKey:`${i}-${edge}`});};
  primary.append(text);
  for(const key of ["uncertain","filler"]){const l=document.createElement("label"),c=document.createElement("input");c.type="checkbox";c.checked=!!w[key];c.setAttribute("aria-label",key);c.oninput=()=>{word()[key]=c.checked;changed();};l.append(c,document.createTextNode(key));primary.append(l);}
  const alt=input((w.alternatives||[]).join(", "),"text","Alternatives, comma-separated","alternatives",el=>{word().alternatives=el.value.split(",").map(x=>x.trim()).filter(Boolean);changed();});primary.append(alt);
  mark(primary,"Delete",()=>{annotation.words.splice(i,1);selected=-1;changed();renderRows();},"delete");
  timing.append(start,end);
  mark(timing,"Start = playhead",()=>setTime("start"),"set-start");
  mark(timing,"End = playhead",()=>setTime("end"),"set-end");
  mark(timing,"Play word",()=>{const currentWord=word();playRange(Math.max(0,(currentWord.start||0)-.15),Math.min(duration,(currentWord.end||duration)+.15));},"play");
  for(const edge of ["start","end"])for(const delta of [-.01,-.001,.001,.01])mark(secondary,`${edge[0]}${delta>0?"+":""}${Math.round(delta*1000)}ms`,()=>{const currentWord=word();if(currentWord[edge]!=null){currentWord[edge]=Math.max(0,Math.min(duration,currentWord[edge]+delta));changed();draw();renderRows({focusKey:`${i}-${edge}`});}},`${edge}-${delta}`);
  row.append(primary,timing,secondary);
 return row;
}
function renderRows({focusKey=null}={}){const box=$("words"),active=document.activeElement,key=focusKey||active?.dataset?.focusKey,selection=active&&typeof active.selectionStart==="number"?[active.selectionStart,active.selectionEnd]:null;box.replaceChildren();annotation.words.forEach((w,i)=>box.append(wordRow(w,i)));if(key){const next=[...box.querySelectorAll("[data-focus-key]")].find(el=>el.dataset.focusKey===key);if(next){next.focus();if(selection&&next.setSelectionRange)next.setSelectionRange(...selection);}}}
function renderSpans(){const box=$("spans");box.replaceChildren();annotation.overlap_spans.forEach((span,i)=>{ // Index lookup stays current if autosave replaces a span object.
 const currentSpan=()=>annotation.overlap_spans[i];const line=document.createElement("div");line.className="span-row";const start=document.createElement("input"),end=document.createElement("input"),check=document.createElement("input"),label=document.createElement("label"),remove=document.createElement("button");for(const [el,name,value] of [[start,"Overlap start",span.start],[end,"Overlap end",span.end]]){el.type="number";el.step=".001";el.value=value;el.setAttribute("aria-label",name);el.oninput=()=>{currentSpan()[name==="Overlap start"?"start":"end"]=el.value===""?null:Number(el.value);changed();};}check.type="checkbox";check.checked=span.intelligible;check.setAttribute("aria-label","Overlap span intelligible");check.oninput=()=>{currentSpan().intelligible=check.checked;changed();};label.append(check,document.createTextNode("Intelligible"));remove.textContent="Delete";remove.onclick=()=>{annotation.overlap_spans.splice(i,1);renderSpans();changed();};line.append(start,end,label,remove);box.append(line);});}
function toggleSpeech(){const non=$("content").value==="non-speech";$("transcribing").style.opacity=non?".5":"1";$("transcript").disabled=$("makeRows").disabled=non;if(non){annotation.words=[];annotation.language=null;annotation.speaker_count=0;$("language").value="";$("speakers").value=0;renderRows();}}
function draw(){const dpr=devicePixelRatio||1;canvas.width=canvas.clientWidth*dpr;canvas.height=canvas.clientHeight*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);const w=canvas.clientWidth,h=canvas.clientHeight;ctx.clearRect(0,0,w,h);if(!annotation)return;if(buffer){const data=buffer.getChannelData(0), visible=duration/zoom, start=viewStart, step=Math.max(1,Math.floor(data.length*w/visible/buffer.sampleRate));ctx.strokeStyle="#3987a8";ctx.beginPath();for(let x=0;x<w;x++){const t=start+x/w*visible, i=Math.floor(t*buffer.sampleRate);let lo=1,hi=-1;for(let j=i;j<Math.min(data.length,i+step);j++){lo=Math.min(lo,data[j]);hi=Math.max(hi,data[j]);}ctx.moveTo(x,h/2+lo*h*.44);ctx.lineTo(x,h/2+hi*h*.44);}ctx.stroke();ctx.fillStyle="#333";ctx.font="12px sans-serif";ctx.fillText(`${start.toFixed(2)} s`,4,14);ctx.fillText(`${Math.min(duration,start+visible).toFixed(2)} s`,w-60,14);}
  const xAt=t=>(t-viewStart)/(duration/zoom)*w;ctx.strokeStyle="#d33";ctx.beginPath();ctx.moveTo(xAt(playhead),0);ctx.lineTo(xAt(playhead),h);ctx.stroke();if(timingToolsShown())(annotation?.words||[]).forEach((word,i)=>{ctx.strokeStyle=i===selected?"#ee7d00":"#3658c7";for(const t of [word.start,word.end])if(t!=null){ctx.beginPath();ctx.moveTo(xAt(t),22);ctx.lineTo(xAt(t),h);ctx.stroke();}});}
function stopPlayback(){if(!playingSource)return;playingSource.onended=null;try{playingSource.stop();}catch{}playingSource=null;}
function playRange(start=0,end=duration){if(!buffer)return;stopPlayback();const src=audioContext.createBufferSource();src.buffer=buffer;src.connect(audioContext.destination);src.start(0,start,Math.max(.01,end-start));playingSource=src;src.onended=()=>{if(playingSource!==src)return;playingSource=null;if(looping&&end>start)playRange(start,end);};}
function flushLiveValues(){
 annotation.content=$("content").value;
 annotation.language=annotation.content==="non-speech"?null:$("language").value||null;
 annotation.non_speech_kind=annotation.content==="non-speech"?$("kind").value||null:null;
 annotation.speaker_count=Number($("speakers").value);
 annotation.overlap=$("overlap").checked;
 annotation.quality_note=$("note").value;
  [...$("words").querySelectorAll(".word")].forEach((row,i)=>{
   const word=annotation.words[i],text=row.querySelector('.primary input[placeholder="Word"]'),timings=row.querySelectorAll(".timing-tools .time-input"),alt=row.querySelector('input[placeholder="Alternatives, comma-separated"]');
   word.text=text.value;word.start=timings[0].value===""?null:Number(timings[0].value);word.end=timings[1].value===""?null:Number(timings[1].value);word.alternatives=alt.value.split(",").map(x=>x.trim()).filter(Boolean);
  });
  [...$("spans").querySelectorAll(".span-row")].forEach((row,i)=>{const span=annotation.overlap_spans[i],fields=row.querySelectorAll('input[type="number"]');span.start=fields[0].value===""?null:Number(fields[0].value);span.end=fields[1].value===""?null:Number(fields[1].value);span.intelligible=row.querySelector('input[type="checkbox"]').checked;});
}
function save(requestedStatus){
 clearTimeout(timer);
 if(switching||!annotation)return Promise.resolve(false);
 const operation=saveQueue.catch(()=>false).then(async()=>{
  flushLiveValues();
  const autosave=requestedStatus==null;
  const status=requestedStatus|| (current().status==="complete"?"complete":"draft");
  const revision=editRevision;
  const put=async putStatus=>{
   const payload=JSON.parse(JSON.stringify(annotation));
   payload.status=putStatus;
   const omitted={words:0,spans:0};
   if(putStatus==="draft"){
    for(const word of payload.words){if((word.start==null)!==(word.end==null)){word.start=null;word.end=null;omitted.words++;}}
    for(const span of payload.overlap_spans){if((span.start==null)!==(span.end==null)){span.start=null;span.end=null;omitted.spans++;}}
   }
   const r=await api(`/api/annotation/${current().clip_id}`,{method:"PUT",headers:headers(),body:JSON.stringify(payload)});
   if(r.ok)return {result:await r.json(),error:null,omitted};
   let body={};try{body=await r.json();}catch{}
   return {result:null,error:body.error||"Save failed",omitted};
  };
  let outcome=await put(status),completionFallback=false,fallbackReason="";
  if(!outcome.result){
   if(autosave&&status==="complete"){
    fallbackReason=outcome.error;
    outcome=await put("draft");
    completionFallback=!!outcome.result;
   }
    if(!outcome.result){const error=outcome.error;msg(error);$("saveMessage").textContent=error;return false;}
   }
   const result=outcome.result;annotation.status=result.status;current().status=result.status;
  if(revision===editRevision){dirty=false;$("saved").textContent=`Saved at ${new Date().toLocaleTimeString()}`;}
  msg("");
   const omittedWords=outcome.omitted.words,omittedSpans=outcome.omitted.spans;
   const omissions=[];
   if(omittedWords)omissions.push(`${omittedWords} word${omittedWords===1?" has":"s have"} only one time set; ${omittedWords===1?"it was":"they were"} not saved yet.`);
   if(omittedSpans)omissions.push(`${omittedSpans} overlap span${omittedSpans===1?" has":"s have"} only one time set; ${omittedSpans===1?"it was":"they were"} not saved yet.`);
   if(completionFallback){
    const explanation=`This clip is no longer complete: ${fallbackReason}. It was saved as a draft.${omissions.length?" "+omissions.join(" "):""}`;
    $("saveMessage").textContent=explanation;
   }else if(result.status==="complete"){
   const clock=new Date().toLocaleTimeString();
   $("saved").textContent=`Saved as complete at ${clock}`;
   $("saveMessage").textContent="Complete saved. You can continue with Next unfinished.";
   }else $("saveMessage").textContent=`Draft saved.${omissions.length?" "+omissions.join(" "):""}`;
  $("count").textContent=`${clips.filter(c=>c.status==="complete").length} complete`;
  $("nextUnfinishedFooter").hidden=result.status!=="complete";
  return true;
 }).catch(()=>{
  dirty=true;$("saved").textContent="Unsaved changes";
  const error="Could not save: server not reachable. Your edits are still on this page.";
  msg(error);$("saveMessage").textContent=error;
  return false;
 });
 saveQueue=operation;return operation;
}
$("play").onclick=()=>playingSource?stopPlayback():playRange();$("selection").onclick=()=>{const w=annotation.words[selected];if(w?.start!=null&&w?.end!=null)playRange(w.start,w.end);};$("loop").onclick=()=>{looping=!looping;$("loop").textContent=`Loop selection: ${looping?"on":"off"}`;};
// Drag handlers keep using the index, not a word object that may have been replaced by autosave.
$("zoomIn").onclick=()=>{zoom=Math.min(20,zoom*1.5);draw();};$("zoomOut").onclick=()=>{zoom=Math.max(1,zoom/1.5);viewStart=0;draw();};canvas.onwheel=e=>{e.preventDefault();viewStart=Math.max(0,Math.min(duration-duration/zoom,viewStart+e.deltaY/500));draw();};let dragging=null;canvas.onpointerdown=e=>{const t=viewStart+(e.offsetX/canvas.clientWidth)*(duration/zoom), tolerance=duration/zoom*.015;let nearest=null,dist=Infinity;if(timingToolsShown())(annotation.words||[]).forEach((w,i)=>["start","end"].forEach(edge=>{if(w[edge]!=null&&Math.abs(w[edge]-t)<dist){nearest={i,edge};dist=Math.abs(w[edge]-t);}}));if(nearest&&dist<tolerance){dragging=nearest;selected=nearest.i;canvas.setPointerCapture(e.pointerId);draw();}else{playhead=t;draw();}};canvas.onpointermove=e=>{if(dragging&&timingToolsShown()){const t=Math.max(0,Math.min(duration,viewStart+(e.offsetX/canvas.clientWidth)*(duration/zoom))),word=annotation.words[dragging.i];word[dragging.edge]=t;const row=$("words").querySelector(`[data-word-index="${dragging.i}"]`),fields=row?.querySelectorAll(".timing-tools .time-input");if(fields)fields[dragging.edge==="start"?0:1].value=t;refreshMissingFlag(row,word);changed();draw();}};canvas.onpointerup=()=>{dragging=null;};
function splitTranscript(){
 const tokens=$("transcript").value.trim().split(/\s+/).filter(Boolean),old=annotation.words,n=old.length,m=tokens.length;
 const lcs=Array.from({length:n+1},()=>Array(m+1).fill(0));
 for(let i=n-1;i>=0;i--)for(let j=m-1;j>=0;j--)lcs[i][j]=old[i].text===tokens[j]?1+lcs[i+1][j+1]:Math.max(lcs[i+1][j],lcs[i][j+1]);
 const matched=new Map();let i=0,j=0;
 while(i<n&&j<m){if(old[i].text===tokens[j]){matched.set(j,old[i]);i++;j++;}else if(lcs[i+1][j]>=lcs[i][j+1])i++;else j++;}
 annotation.words=tokens.map((text,index)=>matched.get(index)||{text,start:null,end:null,uncertain:false,filler:false,alternatives:[]});
 selected=-1;changed();renderRows();
}
$("makeRows").onclick=splitTranscript;
async function goTo(index){if(index===at)return;if(dirty&&!await save("draft"))return;await loadClip(index);}
async function jumpUnfinished(){const next=clips.findIndex((c,n)=>n>at&&c.status!=="complete"),first=clips.findIndex(c=>c.status!=="complete"),target=next>=0?next:first;if(target<0){$("saveMessage").textContent="All clips are complete.";return;}await goTo(target);}
$("prev").onclick=()=>goTo(at-1);$("next").onclick=()=>goTo(at+1);$("unfinished").onclick=jumpUnfinished;$("nextUnfinishedFooter").onclick=jumpUnfinished;$("save").onclick=()=>save("draft");$("complete").onclick=()=>save("complete");
$("addSpan").onclick=()=>{const start=Math.max(0,playhead-.1);annotation.overlap_spans.push({start,end:Math.min(duration,playhead+.1),intelligible:true});$("overlap").checked=true;annotation.overlap=true;renderSpans();changed();};
$("content").oninput=changed;$("content").onchange=()=>{if($("content").value==="non-speech"&&annotation.words.length&&!window.confirm("Changing this clip to non-speech will remove its word rows. Continue?")){$("content").value="speech";return;}toggleSpeech();changed();};
for(const id of ["language","kind","speakers","overlap","note"]){$(id).onchange=changed;$(id).oninput=changed;}
$("showTimingTools").onchange=()=>{$("main").classList.toggle("timing-tools-shown",timingToolsShown());if(annotation)for(const row of $("words").querySelectorAll(".word"))refreshMissingFlag(row,annotation.words[Number(row.dataset.wordIndex)]);draw();};
window.onkeydown=e=>{if(!annotation||e.target.matches("input,textarea,select,[contenteditable=true]")||!timingToolsShown())return;if(e.code==="Space"){e.preventDefault();$("play").click();}if((e.key==="["||e.key==="]")&&annotation.words[selected]){const edge=e.key==="["?"start":"end";annotation.words[selected][edge]=playhead;changed();renderRows({focusKey:`${selected}-${edge}`});}if((e.key==="ArrowLeft"||e.key==="ArrowRight")&&annotation.words[selected]){e.preventDefault();const delta=e.shiftKey ? .01 : .001;const w=annotation.words[selected],edge=e.key==="ArrowLeft"?"start":"end";if(w[edge]!=null)w[edge]=Math.max(0,w[edge]+(e.key==="ArrowLeft"?-delta:delta));changed();draw();renderRows({focusKey:`${selected}-${edge}`});}};
window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue="";}};
api("/api/clips").then(r=>r.json()).then(async list=>{clips=list;await loadClip(0);}).catch(()=>msg("Could not load annotation session."));
