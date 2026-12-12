// Preserve annotations only for occurrences whose identity survives the edit.
const WORD = /[\p{L}\p{N}]+(?:['’\-][\p{L}\p{N}]+)*/gu;

export function tokenize(text) {
  return Array.from(text.matchAll(WORD), match => ({
    text: match[0], start: match.index, end: match.index + match[0].length,
  }));
}

function blank(text) {
  return {text, start: null, end: null, uncertain: false, filler: false, alternatives: []};
}

function annotated(word) {
  return word && (word.uncertain || word.filler || word.alternatives.length || word.start !== null);
}

function validSplice(oldText, newText, start, end) {
  const newEnd = end + newText.length - oldText.length;
  return start >= 0 && end >= start && end <= oldText.length && newEnd >= start &&
    oldText.slice(0, start) === newText.slice(0, start) &&
    oldText.slice(end) === newText.slice(newEnd);
}

function splices(oldText, newText, hint) {
  const delta = newText.length - oldText.length;
  if (hint) {
    let {start, end, type} = hint;
    if (start === end && delta < 0) {
      if (type.endsWith("Backward")) start += delta;
      else if (type.endsWith("Forward")) end -= delta;
      else start = -1;
    }
    if (!type.startsWith("history") && validSplice(oldText, newText, start, end)) {
      return [[start, end]];
    }
  }
  // Minimal single-splice candidates. If a repeated occurrence makes the
  // edit ambiguous, retain only mappings common to every possible splice.
  const limit = Math.min(oldText.length, newText.length);
  let prefix = 0, suffix = 0;
  while (prefix < limit && oldText[prefix] === newText[prefix]) prefix++;
  while (suffix < limit && oldText[oldText.length - suffix - 1] === newText[newText.length - suffix - 1]) suffix++;
  const shared = Math.min(limit, prefix + suffix);
  const candidates = [];
  for (let start = Math.max(0, shared - suffix); start <= Math.min(prefix, shared); start++) {
    candidates.push([start, oldText.length - (shared - start)]);
  }
  return candidates;
}

function mapping(oldTokens, newTokens, start, end, delta) {
  const positions = new Map(newTokens.map((word, index) => [word.start + ":" + word.end, index]));
  const result = new Map();
  for (const [index, word] of oldTokens.entries()) {
    let offset;
    if (word.end <= start) offset = 0;
    else if (word.start >= end) offset = delta;
    else continue;
    const match = positions.get((word.start + offset) + ":" + (word.end + offset));
    if (match !== undefined && newTokens[match].text === word.text) result.set(index, match);
  }
  // Case-only corrections, or straight/curly apostrophe substitutions, are
  // the same word when the edited token is uniquely identified by the splice.
  const oldChanged = oldTokens.map((word, index) => ({word, index}))
    .filter(({word}) => word.start < end && word.end > start);
  const newChanged = newTokens.map((word, index) => ({word, index}))
    .filter(({word}) => word.start < end + delta && word.end > start);
  const key = text => text.toLowerCase().replaceAll("’", "'");
  if (oldChanged.length === 1 && newChanged.length === 1 &&
      key(oldChanged[0].word.text) === key(newChanged[0].word.text)) {
    result.set(oldChanged[0].index, newChanged[0].index);
  }
  return result;
}

export function reconcile(oldText, newText, words, hint = null) {
  if (oldText === newText) return {words, lost: 0};
  const oldTokens = tokenize(oldText), newTokens = tokenize(newText);
  const candidates = splices(oldText, newText, hint);
  const delta = newText.length - oldText.length;
  let stable = null;
  for (const [start, end] of candidates) {
    const candidate = mapping(oldTokens, newTokens, start, end, delta);
    if (stable === null) stable = candidate;
    else for (const [oldIndex, newIndex] of stable) {
      if (candidate.get(oldIndex) !== newIndex) stable.delete(oldIndex);
    }
    if (!stable.size) break;
  }
  const next = newTokens.map(word => blank(word.text));
  const retained = new Set();
  for (const [oldIndex, newIndex] of stable || []) {
    const record = words[oldIndex];
    if (!record || record.text !== oldTokens[oldIndex].text) continue;
    next[newIndex] = {...record, text: newTokens[newIndex].text};
    retained.add(oldIndex);
  }
  return {
    words: next,
    lost: words.filter((word, index) => annotated(word) && !retained.has(index)).length,
  };
}
