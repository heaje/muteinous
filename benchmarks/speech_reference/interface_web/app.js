import {Player} from "./player.js";
import {reconcile} from "./transcript.js";

const $ = id => document.getElementById(id);
const STATUS = {
  "not-started": "Not started", draft: "Draft", skipped: "Skipped", complete: "Completed",
};
const RESIDUE = [
  ["none", "None — completely removed"], ["start", "Beginning of the word"],
  ["end", "End of the word"], ["both", "Both beginning and end"],
  ["most", "Most or all of the word"], ["unknown", "Can’t tell"],
];
const DAMAGE = [
  ["no", "No"], ["before", "Word before the target"], ["after", "Word after the target"],
  ["both", "Words on both sides"], ["unknown", "Can’t tell"],
];
let sessions = [];
let stateId = "";
// Fresh write key per page load: a later edit never overwrites an earlier load's copy.
const tabId = crypto.randomUUID();
let backupUnavailable = false;
let current = null;
let busy = false;
let dirty = false;
let changes = 0;
let timer = null;
let pending = null;
let saveFailure = false;
let selectedWord = -1;
let selectedFilter = new Map();
const player = new Player(boundary => {
  if (current && editable()) {
    current.values.human_boundary = boundary;
    changed();
  }
});

function node(tag, text = "", className = "") {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function button(label, handler, className = "") {
  const control = node("button", label, className);
  control.type = "button";
  control.onclick = handler;
  return control;
}

function errorAt(id, message = "") {
  $(id).textContent = message;
  $(id).hidden = !message;
}

async function request(path, payload) {
  const options = payload === undefined ? {} : {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload),
  };
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Could not contact the local server. Your changes are not confirmed saved.");
  }
  let result;
  try { result = await response.json(); }
  catch { throw new Error("Unexpected response from the local server."); }
  if (!response.ok) throw new Error(result.error || "The local server refused this request.");
  return result;
}

function backupPrefix(item) {
  return "muteinous-draft:" + stateId + ":" + item.session.id + ":" + item.index + ":";
}
function backupKey(item) { return backupPrefix(item) + tabId; }
function storeBackup(item) {
  try {
    localStorage.setItem(backupKey(item), JSON.stringify({
      revision: item.revision, values: item.values,
    }));
    backupUnavailable = false;
  } catch { backupUnavailable = true; }
}
function clearBackup(item) {
  try { localStorage.removeItem(backupKey(item)); }
  catch { backupUnavailable = true; }
}
function recoverBackups() {
  const controls = $("recover-draft");
  controls.replaceChildren();
  if (!current) return;
  try {
    const prefix = backupPrefix(current);
    const keys = Object.keys(localStorage).filter(key => key.startsWith(prefix));
    for (const key of keys) {
      let saved;
      try {
        saved = JSON.parse(localStorage.getItem(key));
        if (!saved || typeof saved.revision !== "string" || !saved.values ||
            typeof saved.values !== "object" || Array.isArray(saved.values)) {
          throw new Error("Invalid recovery copy");
        }
      } catch {
        controls.append(unreadableGroup(key));
        continue;
      }
      // This load's own copy that matches the in-memory draft adds nothing; it is hidden, not deleted.
      if (key === backupKey(current) && JSON.stringify(saved.values) === JSON.stringify(current.values)) continue;
      controls.append(recoveryGroup(key, saved));
    }
  } catch { backupUnavailable = true; }
}

function unreadableGroup(key) {
  const group = node("div", "", "recovery invalid-recovery");
  group.append(node("p", "A local recovery copy is unreadable. Other recovery copies remain available."));
  group.append(button("Discard unreadable copy", () => {
    if (!confirm("Permanently discard this unreadable local recovery copy?")) return;
    try { localStorage.removeItem(key); recoverBackups(); }
    catch { errorAt("validation-error", "Could not discard the local recovery copy."); }
  }));
  return group;
}

function recoveryGroup(key, saved) {
  const stale = saved.revision !== current.revision;
  const complete = current.status === "complete";
  const group = node("div", "", "recovery");
  group.dataset.copyKey = key;
  group.append(node("p", "Unsaved recovery copy is available" +
    (stale ? " from a different saved revision." : ".") +
    " It will not overwrite the saved item automatically."));
  if (complete) group.append(node("p", "Edit the completed item first to restore this copy; restoring would replace the completed result.", "hint"));
  group.append(button("Copy local draft", async () => {
    try { await navigator.clipboard.writeText(JSON.stringify(saved.values, null, 2)); }
    catch { errorAt("validation-error", "Could not copy the local draft."); }
  }));
  const restore = button("Restore as draft", () => restoreCopy(key, saved));
  restore.disabled = complete;
  group.append(restore);
  group.append(button("Discard local draft", () => {
    if (!confirm("Permanently discard this recovery copy? If another open tab or window wrote it, that tab loses this copy.")) return;
    try { localStorage.removeItem(key); } catch { backupUnavailable = true; }
    recoverBackups();
  }));
  return group;
}

async function restoreCopy(key, saved) {
  if (busy || pending) {
    errorAt("validation-error", "Wait for the current save to finish, then restore this copy.");
    return;
  }
  if (dirty) {
    errorAt("validation-error", "Save your unsaved edits or reload the saved version before restoring this copy.");
    return;
  }
  // A completed item stays complete until explicit correction durably makes it a draft.
  if (current.status === "complete") {
    errorAt("validation-error", "Edit the completed item first, then restore this recovery copy.");
    return;
  }
  if (!confirm("Replace the saved answers with this recovery copy?")) return;
  busy = true;
  setControls();
  try {
    // Publish through the server before replacing visible answers; a refusal keeps the copy.
    const item = current;
    const response = await request(base() + "/item/" + item.index, {
      revision: item.revision, status: "draft", values: saved.values,
    });
    Object.assign(item, response);
    item.session.items[item.index].status = response.status;
    selectedWord = -1;
    try { localStorage.removeItem(key); } catch { backupUnavailable = true; }
    player.boundary = item.values.human_boundary ?? null;
    player.update();
    errorAt("validation-error");
    saveStatus();
    renderFields();
    recoverBackups();
  } catch (error) {
    errorAt("validation-error", "Recovery refused or not confirmed saved. " + error.message);
  } finally {
    busy = false;
    setControls();
  }
}
function sessionBase(id) { return "/api/state/" + stateId + "/session/" + id; }
function base() { return sessionBase(current.session.id); }
function editable() { return !!current && current.status !== "complete" && !busy; }

function heading(session) {
  const kind = session.kind === "annotation" ? "Annotation" :
    session.kind === "boundary-study" ? "Boundary study" :
    session.kind === "assisted-diagnostic" ? "Assisted diagnostic" : "Listening";
  const ordinal = sessions.filter(item => item.kind === session.kind && item.id <= session.id).length;
  return kind + " session " + ordinal;
}

function renderDashboard() {
  const list = $("session-list");
  list.replaceChildren();
  for (const kind of ["annotation", "boundary-study", "assisted-diagnostic", "listening"]) {
    list.append(node("h3", kind === "annotation" ? "Speech annotation" :
      kind === "boundary-study" ? "Human boundary study" :
      kind === "assisted-diagnostic" ? "Assisted diagnostic" :
      "Censorship evaluation"));
    const group = sessions.filter(session => session.kind === kind);
    if (!group.length) list.append(node("p", "No configured sessions.", "hint"));
    for (const session of group) {
      const card = node("article", "", "session-card");
      card.dataset.sessionKind = session.kind;
      card.append(node("h3", heading(session)));
      const counts = Object.fromEntries(Object.keys(STATUS).map(status => [status, 0]));
      for (const item of session.items) counts[item.status]++;
      const uncertain = session.items.filter(item => item.uncertain).length;
      const total = session.items.length;
      const percent = total ? Math.round(counts.complete / total * 100) : 0;
      const progress = node("progress");
      progress.max = total || 1;
      progress.value = counts.complete;
      progress.setAttribute("aria-label", "Completed items");
      card.append(
        node("p", counts.complete + " of " + total + " completed (" + percent + "%)"),
        progress,
        node("p", counts["not-started"] + " not started · " + counts.draft + " drafts · " +
          counts.skipped + " skipped · " + uncertain + " with uncertainty", "hint"),
      );
      const controls = node("div", "", "actions");
      const resume = button("Resume last item", () => openItem(session, session.cursor), "primary");
      resume.disabled = !total;
      const first = button("First unfinished item", () => openItem(session, session.items.findIndex(i => i.status !== "complete")));
      first.disabled = !total || counts.complete === total;
      const label = node("label", "Filter items ");
      const filter = node("select");
      for (const [value, title] of [["all", "All"], ...Object.entries(STATUS), ["uncertain", "With uncertainty"]]) {
        const option = node("option", title);
        option.value = value;
        filter.append(option);
      }
      filter.value = selectedFilter.get(session.id) || "all";
      label.append(filter);
      controls.append(resume, first, label);
      card.append(controls);
      const items = node("div", "", "item-list");
      const renderItems = () => {
        selectedFilter.set(session.id, filter.value);
        items.replaceChildren();
        for (const [index, item] of session.items.entries()) {
          if (filter.value !== "all" && filter.value !== item.status &&
              !(filter.value === "uncertain" && item.uncertain)) continue;
          const control = button(
            "Item " + (index + 1) + " · " + STATUS[item.status] + (item.uncertain ? " · ?" : ""),
            () => openItem(session, index), item.status === "complete" ? "complete-item" : "",
          );
          items.append(control);
        }
        if (!items.children.length) items.append(node("p", "No matching items.", "hint"));
      };
      filter.onchange = renderItems;
      renderItems();
      card.append(items);
      list.append(card);
    }
  }
}

async function dashboard() {
  if (busy) return;
  busy = true;
  player.hold();
  setControls();
  try {
    if (current && !await flush()) return;
    const data = await request("/api/sessions");
    player.stop();
    current = null;
    stateId = data.state_id;
    sessions = data.sessions;
    renderDashboard();
    $("workspace").hidden = true;
    $("dashboard-button").hidden = true;
    $("dashboard").hidden = false;
    $("dashboard").querySelector("h2").focus();
    errorAt("global-error");
  } catch (error) {
    errorAt("global-error", error.message);
  } finally {
    player.release();
    busy = false;
    setControls();
  }
}

async function openItem(session, index, {discard = false} = {}) {
  if (busy || index < 0 || index >= session.items.length) return;
  busy = true;
  player.hold();
  // A discard must not let autosave publish the draft it is about to drop.
  if (discard) clearTimeout(timer);
  setControls();
  try {
    if (!discard && current && !await flush()) return;
    const prefix = sessionBase(session.id);
    const item = await request(prefix + "/item/" + index);
    await request(prefix + "/cursor/" + index, {});
    if (discard && current) {
      clearTimeout(timer);
      clearBackup(current);
      dirty = false;
      saveFailure = false;
    }
    player.stop();
    current = {...item, session, index};
    session.cursor = index;
    dirty = false;
    changes = 0;
    saveFailure = false;
    selectedWord = -1;
    errorAt("global-error");
    errorAt("validation-error");
    $("dashboard").hidden = true;
    $("workspace").hidden = false;
    $("dashboard-button").hidden = false;
    $("item-heading").textContent = heading(session) + " · Item " + (index + 1) + " of " + session.items.length;
    $("item-heading").focus();
      $("target-heading").hidden = session.kind !== "listening";
    $("target-heading").textContent = session.kind === "listening" ? "Target word: " + item.target : "";
    player.load(prefix, index, item.duration, session.kind === "listening", item.values.human_boundary, session.kind === "boundary-study");
      $("boundary-study-fields").hidden = session.kind !== "boundary-study";
    $("assisted-diagnostic-fields").hidden = session.kind !== "assisted-diagnostic";
    if (session.kind === "assisted-diagnostic") {
      const words = item.proposal.words.map((word, i) => ({
        text: item.values.corrections[i].text,
        start: item.values.corrections[i].start,
        end: item.values.corrections[i].end,
        proposedText: word.word,
        proposedStart: word.start,
        proposedEnd: word.end,
      }));
      item.assistedWords = words;
      player.loadAssistedWords(words, (wordIndex, correction) => {
        Object.assign(item.values.corrections[wordIndex], {
          text: correction.text,
          start: correction.start,
          end: correction.end,
        });
        const inputs = $("assisted-words").querySelectorAll("fieldset");
        const row = inputs[wordIndex];
        if (row) {
          row.querySelector('[data-edge="start-value"]').value = correction.start ?? "";
          row.querySelector('[data-edge="end-value"]').value = correction.end ?? "";
        }
        changed();
      });
    }
    renderFields();
    recoverBackups();
    saveStatus();
    window.scrollTo(0, 0);
  } catch (error) {
    errorAt("global-error", error.message);
    // A refused discard keeps the unsaved draft, so autosave resumes.
    if (discard && dirty && current) timer = setTimeout(() => { persist("draft"); }, 350);
  } finally {
    player.release();
    busy = false;
    setControls();
  }
}

function setControls() {
  $("dashboard-button").disabled = busy;
  if (!current) return;
  const complete = current.status === "complete";
  $("skip").textContent = ["boundary-study", "assisted-diagnostic"].includes(current.session.kind)
    ? "Skip with reason and continue" : "Save draft and skip";
  $("previous").disabled = busy || current.index === 0;
  $("next").disabled = busy || current.index === current.session.items.length - 1;
  $("fields").inert = busy || complete;
  $("assisted-words").inert = busy || complete;
  $("save").disabled = busy || complete;
  $("skip").disabled = busy || complete;
  $("complete").disabled = busy || complete;
  $("edit-completed").hidden = !complete;
  $("edit-completed").disabled = busy;
  player.setEditable(!complete && !busy);
  $("item-status").textContent = STATUS[current.status] + (dirty ? " · Unsaved changes" : "");
  $("reload-item").hidden = !saveFailure;
  $("copy-draft").hidden = !saveFailure;
}

function saveStatus(message = null) {
  $("save-status").textContent = message ?? (
    saveFailure ? "Save failed — your latest changes are not confirmed saved." :
    dirty ? "Unsaved changes" :
    current?.status === "not-started" ? "Not yet saved" : "Saved locally"
  );
  if (backupUnavailable && dirty) $("save-status").textContent += " · Browser recovery storage unavailable; keep this tab open.";
  if (current) $("item-status").textContent = STATUS[current.status] + (dirty ? " · Unsaved changes" : "");
}

function changed() {
  if (!editable()) return;
  dirty = true;
  changes++;
  storeBackup(current);
  saveFailure = false;
  errorAt("validation-error");
  saveStatus();
  clearTimeout(timer);
  timer = setTimeout(() => { persist("draft"); }, 350);
}

async function persist(status, force = false) {
  clearTimeout(timer);
  while (pending) {
    const result = await pending;
    if (!result) return false;
  }
  if (!current || (!dirty && !force)) return true;
  const item = current;
  const generation = changes;
  const snapshot = JSON.parse(JSON.stringify(item.values));
  saveStatus("Saving locally…");
  pending = (async () => {
    try {
      const response = await request(base() + "/item/" + item.index, {
        revision: item.revision, status, values: snapshot,
      });
      item.revision = response.revision;
      item.status = response.status;
      item.session.items[item.index].status = response.status;
      dirty = changes !== generation;
      if (dirty) storeBackup(item);
      else clearBackup(item);
      saveFailure = false;
      saveStatus();
      setControls();
      if (dirty) {
        clearTimeout(timer);
        timer = setTimeout(() => { persist("draft"); }, 200);
      }
      return true;
    } catch (error) {
      saveFailure = true;
      saveStatus();
      errorAt("validation-error", error.message);
      setControls();
      return false;
    } finally {
      pending = null;
    }
  })();
  return await pending;
}

async function flush() {
  clearTimeout(timer);
  if (pending && !await pending) return false;
  while (dirty) {
    if (!await persist("draft")) return false;
  }
  return true;
}

function validationMessage(status = "complete") {
  const values = current.values;
  if (current.session.kind === "assisted-diagnostic") {
    if (status === "skipped" && !values.skip_reason) return "Choose a reason for skipping this clip.";
    if (status !== "skipped" && (
      !values.corrections.length ||
      values.corrections.some(word => !word.text.trim() || word.start === null || word.end === null)
    )) return "Review every proposed word and provide valid start and end times, or skip the clip.";
  } else if (current.session.kind === "boundary-study") {
    if (status === "skipped" && !values.skip_reason) return "Choose a reason for skipping this clip.";
    if (status !== "skipped") {
      const target = values.target;
      if (!target.text.trim() || target.start === null || target.end === null) return "Enter the target word and assign its waveform selection.";
      for (const side of ["left", "right"]) {
        const word = values[side];
        if (word.state === "marked" && (!word.text.trim() || word.start === null || word.end === null))
          return "Enter each neighboring word and mark it, or explicitly choose absent or uncertain.";
      }
    }
  } else if (current.session.kind === "listening") {
    if (!values.residue || !values.neighbor_damage) return "Answer both listening questions. You can choose Can’t tell.";
  } else {
    if (!values.content) return "Choose speech or non-speech.";
    if (values.content === "non-speech" && !values.non_speech_kind) return "Choose the type of non-speech sound.";
    if (values.content === "speech") {
      if (!values.language || !values.speaker || !values.overlap) return "Answer the language, speaker and overlapping-speech questions. You can choose Can’t tell.";
      if (values.language === "english" && !values.words.length) return "Enter the English transcript.";
    }
  }
  return "";
}

async function explicitSave(status, advance = false) {
  if (!current || busy) return;
  if (status === "complete" || (status === "skipped" && ["boundary-study", "assisted-diagnostic"].includes(current.session.kind))) {
    const problem = validationMessage(status);
    if (problem) {
      errorAt("validation-error", problem);
      return;
    }
  }
  busy = true;
  if (advance) player.hold();
  setControls();
  let success = false;
  try {
    success = await persist(status, true);
    if (success) errorAt("validation-error");
  } finally {
    busy = false;
    setControls();
  }
  if (success && advance) {
    const {session, index} = current;
    if (index + 1 < session.items.length) await openItem(session, index + 1);
    else await dashboard();
  } else if (advance) player.release();
}

function choices(parent, title, field, options, after = null) {
  const group = node("fieldset");
  group.append(node("legend", title));
  const row = node("div", "", "choices");
  for (const [value, name] of options) {
    const label = node("label");
    const input = node("input");
    input.type = "radio";
    input.name = field;
    input.value = value;
    input.checked = current.values[field] === value;
    input.onchange = () => {
      if (!editable()) return;
      const old = current.values[field];
      if (after && !after(value, old)) {
        renderFields();
        return;
      }
      current.values[field] = value;
      changed();
      if (after) renderFields();
    };
    label.append(input, document.createTextNode(name));
    row.append(label);
  }
  group.append(row);
  parent.append(group);
}

function notes(parent, field, title, limit) {
  const label = node("label", title);
  const input = node("textarea");
  input.value = current.values[field];
  input.maxLength = limit;
  input.rows = 2;
  input.oninput = () => {
    current.values[field] = input.value;
    changed();
  };
  label.append(input);
  parent.append(label);
}

function annotationFields(parent) {
  const values = current.values;
  choices(parent, "What is in this clip?", "content", [
    ["speech", "Speech"], ["non-speech", "Non-speech"],
  ], (value, old) => {
    if (value === old) return true;
    if (value === "non-speech") {
      if (values.words.length && !confirm("Changing to non-speech clears the transcript. Continue?")) return false;
      Object.assign(values, {
        language: null, speaker: null, overlap: null, transcript: "", words: [],
      });
    } else values.non_speech_kind = null;
    selectedWord = -1;
    return true;
  });
  if (values.content === "speech") {
    choices(parent, "Language", "language", [
      ["english", "English"], ["unsupported", "Other language"],
      ["mixed", "Multiple languages"], ["unknown", "Can’t tell"],
    ], (value, old) => {
      if (value !== "english" && old === "english") {
        if (values.words.length && !confirm("Changing the language clears the English transcript. Continue?")) return false;
        values.transcript = "";
        values.words = [];
        selectedWord = -1;
      }
      return true;
    });
    choices(parent, "How many people are speaking?", "speaker", [
      ["one", "One person"], ["multiple", "More than one person"], ["unknown", "Can’t tell"],
    ]);
    choices(parent, "Is speech overlapping?", "overlap", [
      ["yes", "Yes"], ["no", "No"], ["unknown", "Can’t tell"],
    ]);
    if (values.language === "english") transcriptFields(parent);
  } else if (values.content === "non-speech") {
    choices(parent, "What kind of sound?", "non_speech_kind", [
      ["silence", "Silence"], ["effect", "Sound effects"], ["music", "Music"],
      ["vocal-effort", "Grunts, screams, or other non-word vocal sounds"],
      ["ambience", "Background or environmental sounds"], ["other", "Other"],
    ]);
  }
  notes(parent, "quality_note", "Quality notes (optional)", 500);
}

function transcriptFields(parent) {
  const values = current.values;
  const label = node("label", "Transcript");
  label.htmlFor = "transcript";
  const input = node("textarea");
  input.id = "transcript";
  input.rows = 4;
  input.value = values.transcript;
  input.spellcheck = false;
  const hint = node("p", "Type what you hear. Select a word below to mark uncertainty, filler words, or alternative spellings.", "hint");
  const warning = node("p", "", "hint");
  warning.setAttribute("role", "status");
  const list = node("div", "", "word-list");
  const editor = node("div", "", "word-editor");
  editor.hidden = true;
  parent.append(label, input, hint, warning, list, editor);
  let before = null;
  const renderButtons = () => {
    list.replaceChildren();
    values.words.forEach((word, index) => {
      const control = button(
        word.text + (word.uncertain ? " ?" : "") + (word.filler ? " · filler" : "") +
        (word.alternatives.length ? " · alt" : ""),
        () => {
          selectedWord = index;
          renderButtons();
          renderEditor();
        },
      );
      control.setAttribute("aria-pressed", selectedWord === index);
      list.append(control);
    });
  };
  const renderEditor = () => {
    editor.replaceChildren();
    const word = values.words[selectedWord];
    editor.hidden = !word;
    if (!word) return;
    editor.append(node("strong", "Selected word: " + word.text));
    for (const [field, name] of [["uncertain", "Uncertain word"], ["filler", "Filler word"]]) {
      const label = node("label");
      const checkbox = node("input");
      checkbox.type = "checkbox";
      checkbox.checked = word[field];
      checkbox.onchange = () => {
        word[field] = checkbox.checked;
        changed();
        renderButtons();
      };
      label.append(checkbox, document.createTextNode(" " + name));
      editor.append(label);
    }
    const alternatives = node("label", "Alternative spellings or acceptable equivalents (one per line)");
    const area = node("textarea");
    area.rows = 2;
    area.value = word.alternatives.join("\n");
    area.oninput = () => {
      word.alternatives = area.value.split("\n").map(line => line.trim()).filter(Boolean);
      changed();
      renderButtons();
    };
    alternatives.append(area);
    editor.append(alternatives);
  };
  input.addEventListener("beforeinput", event => {
    before = {start: input.selectionStart, end: input.selectionEnd, type: event.inputType || ""};
  });
  input.oninput = () => {
    const result = reconcile(values.transcript, input.value, values.words, before);
    values.transcript = input.value;
    values.words = result.words;
    selectedWord = -1;
    before = null;
    if (result.lost) warning.textContent = result.lost + " changed or ambiguous word annotation(s) were cleared. Review the affected words.";
    renderButtons();
    renderEditor();
    changed();
  };
  renderButtons();
  renderEditor();
}

function listeningFields(parent) {
  choices(parent, "How much of the censored word can you still hear?", "residue", RESIDUE);
  choices(parent, "Were neighboring words damaged?", "neighbor_damage", DAMAGE);
  notes(parent, "note", "Notes (optional — clicks, unnatural transitions, questionable target)", 300);
}

function renderFields() {
  $("fields").replaceChildren();
  $("boundary-study-fields").hidden = current.session.kind !== "boundary-study";
  $("assisted-diagnostic-fields").hidden = current.session.kind !== "assisted-diagnostic";
  if (current.session.kind === "boundary-study") boundaryStudyFields();
  else if (current.session.kind === "assisted-diagnostic") assistedDiagnosticFields();
  else if (current.session.kind === "annotation") annotationFields($("fields"));
  else listeningFields($("fields"));
  setControls();
}

function assistedDiagnosticFields() {
  $("assisted-source").textContent = current.proposal.source;
  $("assisted-skip-reason").value = current.values.skip_reason || "";
  $("assisted-skip-reason").onchange = event => {
    current.values.skip_reason = event.target.value || null;
    changed();
  };
  const list = $("assisted-words");
  list.replaceChildren();
  current.proposal.words.forEach((proposal, index) => {
    const correction = current.values.corrections[index];
    const fieldset = node("fieldset", "", "assisted-word");
    fieldset.append(node("legend", "Word " + (index + 1)));
    fieldset.append(node("p",
      "Model draft: “" + proposal.word + "” · " +
      (proposal.start === null ? "untimed" :
        proposal.start.toFixed(3) + "–" + proposal.end.toFixed(3) + " s"),
      "hint"));
    const textLabel = node("label", "Reviewed word");
    const text = node("input");
    text.value = correction.text;
    text.oninput = () => { correction.text = text.value; changed(); };
    textLabel.append(text);
    fieldset.append(textLabel);
    for (const edge of ["start", "end"]) {
      const label = node("label", "Reviewed " + edge + " (seconds)");
      const input = node("input");
      input.type = "number";
      input.min = "0";
      input.max = String(current.duration);
      input.step = "0.001";
      input.value = correction[edge] ?? "";
      input.dataset.edge = edge + "-value";
      input.oninput = () => {
        const value = input.value === "" ? null : Number(input.value);
        correction[edge] = value;
        current.assistedWords[index][edge] = value;
        changed();
        player.update();
      };
      label.append(input);
      const controls = node("div", "", "actions");
      const selectMarker = button("Select " + edge + " marker", () => player.selectAssistedBoundary(index, edge));
      selectMarker.id = "assisted-" + index + "-" + edge + "-select";
      const earlier = button(edge + " −10 ms", () => {
          player.selectAssistedBoundary(index, edge);
          player.nudgeAssistedBoundary(-0.01);
        });
      earlier.id = "assisted-" + index + "-" + edge + "-earlier";
      const later = button(edge + " +10 ms", () => {
          player.selectAssistedBoundary(index, edge);
          player.nudgeAssistedBoundary(0.01);
        });
      later.id = "assisted-" + index + "-" + edge + "-later";
      controls.append(selectMarker, earlier, later);
      fieldset.append(label, controls);
    }
    const replay = button("Replay reviewed word", () => {
      player.selectAssistedBoundary(index, "start");
      player.playRegion(false, "original");
    });
    replay.id = "assisted-" + index + "-replay";
    fieldset.append(replay);
    list.append(fieldset);
  });
}

function boundaryStudyFields() {
  const words = $("boundary-words");
  words.replaceChildren();
  $("skip-reason").value = current.values.skip_reason || "";
  $("skip-reason").onchange = event => {
    current.values.skip_reason = event.target.value || null;
    changed();
  };
  for (const name of ["left", "target", "right"]) {
    const word = current.values[name];
    const section = node("fieldset");
    section.append(node("legend", name === "left" ? "Immediate left word" :
      name === "right" ? "Immediate right word" : "One target word"));
    if (name !== "target") {
      const state = node("select");
      for (const [value, label] of [["marked", "Word present"], ["absent", "No neighboring word"], ["uncertain", "Neighbor uncertain"]]) {
        const option = node("option", label);
        option.value = value;
        state.append(option);
      }
      state.value = word.state;
      state.onchange = () => {
        word.state = state.value;
        if (state.value !== "marked") Object.assign(word, {text: "", start: null, end: null});
        changed(); renderFields();
      };
      section.append(state);
    }
    if (word.state === "marked") {
      const label = node("label", "Word heard");
      const text = node("input");
      text.value = word.text;
      text.oninput = () => { word.text = text.value; changed(); };
      label.append(text);
      section.append(label);
      const assignment = button("Use waveform selection for " + name, () => {
        if (!player.selection || player.selection.end <= player.selection.start) return;
        word.start = player.selection.start;
        word.end = player.selection.end;
        changed(); renderFields();
      });
      section.append(assignment);
      const marks = node("p", word.start === null ? "No start/end marks assigned." :
        "Start " + word.start.toFixed(3) + " s · End " + word.end.toFixed(3) + " s", "hint");
      section.append(marks);
    }
    words.append(section);
  }
}

$("dashboard-button").onclick = dashboard;
$("previous").onclick = () => openItem(current.session, current.index - 1);
$("next").onclick = () => openItem(current.session, current.index + 1);
$("save").onclick = () => explicitSave("draft");
$("skip").onclick = () => explicitSave("skipped", true);
$("complete").onclick = () => explicitSave("complete", true);
$("edit-completed").onclick = async () => {
  await explicitSave("draft");
  recoverBackups();
};
$("copy-draft").onclick = async () => {
  try {
    await navigator.clipboard.writeText(JSON.stringify(current.values, null, 2));
    errorAt("validation-error", "Local draft copied. Keep it private.");
  } catch {
    errorAt("validation-error", "Could not copy the draft. Keep this tab open and retry saving.");
  }
};
$("reload-item").onclick = async () => {
  if (busy || pending || !current) return;
  if (!confirm("Reload the saved version? Unsaved changes in this tab will be discarded. Copy the draft first if needed.")) return;
  const {session, index} = current;
  await openItem(session, index, {discard: true});
};
window.addEventListener("beforeunload", event => {
  if (dirty || pending) {
    event.preventDefault();
    event.returnValue = "";
  }
});
document.addEventListener("keydown", event => {
  if (!current || busy || event.ctrlKey || event.metaKey || event.altKey ||
      event.target.closest("input, textarea, select, button, [contenteditable], summary")) return;
  const key = event.key.toLowerCase();
  let action;
  if (key === " ") action = () => player.toggle();
  else if (key === "arrowleft") action = () => player.jump(-2);
  else if (key === "arrowright") action = () => player.jump(2);
  else if (key === "[") action = () => openItem(current.session, current.index - 1);
  else if (key === "]") action = () => openItem(current.session, current.index + 1);
  else if (key === "s" && editable()) action = () => explicitSave("draft");
  else if (key === "enter" && editable()) action = () => explicitSave("complete", true);
  else if (current.session.kind === "listening") {
    if (key === "o") action = () => player.switchTo("original");
    else if (key === "v") action = () => player.switchTo("censored");
    else if (editable() && /^[1-6]$/.test(key)) action = () => {
      current.values.residue = RESIDUE[Number(key) - 1][0];
      changed(); renderFields();
    };
    else if (editable() && /^[a-e]$/.test(key)) action = () => {
      current.values.neighbor_damage = DAMAGE[key.charCodeAt(0) - 97][0];
      changed(); renderFields();
    };
  }
  if (action) { event.preventDefault(); action(); }
});
dashboard();
