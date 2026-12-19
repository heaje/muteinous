const $ = id => document.getElementById(id);

function clock(seconds) {
  const ms = Math.max(0, Math.round((seconds || 0) * 1000));
  return Math.floor(ms / 60000) + ":" + String(Math.floor(ms / 1000) % 60).padStart(2, "0") +
    "." + String(ms % 1000).padStart(3, "0");
}

function clamp(value, low, high) {
  return Math.min(high, Math.max(low, value));
}

export class Player {
  constructor(onBoundary) {
    this.onBoundary = onBoundary;
    this.audios = {original: new Audio(), censored: new Audio()};
    this.variant = "original";
    this.duration = 0;
    this.start = 0;
    this.end = 0;
    this.selection = null;
    this.boundary = null;
    this.boundaryVisible = false;
    this.editable = true;
    this.data = [];
    this.operation = 0;
    this.pendingMove = null;
    this.generation = 0;
    this.held = false;
    this.compare = false;
    this.region = null;
    this.waveRequest = null;
    this.drag = null;
    this.base = null;
    this.assistedWords = null;
    this.onAssistedChange = null;
    this.assistedSelection = null;
    this.canvas = $("wave");
    this.context = this.canvas.getContext("2d");
    for (const [variant, audio] of Object.entries(this.audios)) {
      audio.preload = "metadata";
      audio.preservesPitch = true;
      audio.webkitPreservesPitch = true;
      audio.addEventListener("timeupdate", () => {
        if (this.variant === variant) this.tick();
      });
      for (const event of ["play", "pause", "seeked", "loadedmetadata"]) {
        audio.addEventListener(event, () => {
          if (this.variant === variant) this.update();
        });
      }
      audio.addEventListener("ended", () => this.ended(variant));
      audio.addEventListener("error", () => {
        if (this.base && this.variant === variant) this.error("Could not play this audio file.");
      });
    }
    $("play").onclick = () => this.toggle();
    $("restart").onclick = () => { this.cancelModes(); this.seek(0); };
    $("back").onclick = () => this.jump(-2);
    $("forward").onclick = () => this.jump(2);
    $("seek").oninput = event => {
      this.cancelModes();
      this.seek(Number(event.target.value));
    };
    $("volume").oninput = event => {
      for (const audio of Object.values(this.audios)) audio.volume = Number(event.target.value);
    };
    $("speed").onchange = event => {
      for (const audio of Object.values(this.audios)) {
        audio.defaultPlaybackRate = Number(event.target.value);
        audio.playbackRate = Number(event.target.value);
        audio.preservesPitch = true;
      }
    };
    $("original").onclick = () => this.switchTo("original");
    $("censored").onclick = () => this.switchTo("censored");
    $("compare").onclick = () => this.playComparison();
    $("zoom-in").onclick = () => this.zoom(0.5);
    $("zoom-out").onclick = () => this.zoom(2);
    $("fit").onclick = () => this.viewport(0, this.duration);
    $("pan").oninput = event => {
      const start = Number(event.target.value);
      this.viewport(start, start + this.end - this.start);
    };
    $("region-play").onclick = () => this.playRegion(false);
    $("region-loop").onclick = () => {
      if (this.region?.loop) {
        this.cancelModes();
        if (this.pendingMove) {
          this.move(this.variant, this.pendingMove.position, false, ++this.operation);
        } else {
          this.operation++;
          this.audio.pause();
          this.update();
        }
      } else this.playRegion(true);
    };
    $("region-clear").onclick = () => {
      this.cancelModes(); this.selection = null; this.update();
    };
    $("selection-start-earlier").onclick = () => this.nudgeSelection("start", -0.01);
    $("selection-start-later").onclick = () => this.nudgeSelection("start", 0.01);
    $("selection-end-earlier").onclick = () => this.nudgeSelection("end", -0.01);
    $("selection-end-later").onclick = () => this.nudgeSelection("end", 0.01);
    $("boundary-toggle").onclick = () => {
      this.boundaryVisible = !this.boundaryVisible;
      $("boundary-controls").hidden = !this.boundaryVisible;
      $("boundary-toggle").setAttribute("aria-expanded", this.boundaryVisible);
      if (this.boundaryVisible) this.switchTo("original");
      this.update();
    };
    $("boundary-use").onclick = () => {
      if (this.selection && this.editable) {
        this.changeBoundary({...this.selection});
      }
    };
    $("boundary-play").onclick = () => {
      if (this.boundary) {
        this.selection = {...this.boundary};
        this.playRegion(false, "original");
      }
    };
    $("boundary-reset").onclick = () => {
      if (this.boundary && this.editable) {
        this.selection = null;
        this.changeBoundary(this.initialBoundary ? {...this.initialBoundary} : null);
      }
    };
    $("boundary-remove").onclick = () => {
      if (this.editable) {
        this.changeBoundary(null);
      }
    };
    this.canvas.onpointerdown = event => this.pointerDown(event);
    this.canvas.onpointermove = event => this.pointerMove(event);
    this.canvas.onpointerup = event => this.pointerUp(event);
    this.canvas.onpointercancel = () => {
      if (this.drag?.marker) this.boundary = this.drag.before;
      if (this.drag?.selectionEdge) this.selection = this.drag.beforeSelection;
      if (this.drag?.assistedBoundary) {
        const {wordIndex} = this.drag.assistedBoundary;
        this.assistedWords[wordIndex] = this.drag.beforeAssistedWord;
        this.onAssistedChange?.(wordIndex, {...this.drag.beforeAssistedWord});
      }
      this.drag = null;
      this.update();
    };
    new ResizeObserver(() => this.draw()).observe(this.canvas);
    const animate = () => {
      if (this.base && !this.audio.paused) this.tick();
      requestAnimationFrame(animate);
    };
    requestAnimationFrame(animate);
  }

  get audio() { return this.audios[this.variant]; }

  error(message = "") {
    $("audio-error").textContent = message;
    $("audio-error").hidden = !message;
  }

  stop() {
    this.operation++;
    this.pendingMove = null;
    this.generation++;
    this.cancelModes();
    this.base = null;
    this.waveRequest?.abort();
    for (const audio of Object.values(this.audios)) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    }
  }

  load(base, index, duration, listening, boundary, boundaryStudy = false) {
    this.stop();
    this.base = base;
    this.index = index;
    this.duration = duration;
    this.variant = "original";
    this.start = 0; this.end = duration;
    this.selection = null;
    this.boundary = boundary ? {...boundary} : null;
    this.initialBoundary = boundary ? {...boundary} : null;
    this.boundaryVisible = false;
    this.drag = null;
    this.data = [];
    this.listening = listening;
    this.boundaryStudy = boundaryStudy;
    this.assistedWords = null;
    this.onAssistedChange = null;
    this.assistedSelection = null;
    this.error();
    $("comparison-controls").hidden = !listening;
    $("boundary-section").hidden = !listening;
    $("audio-label").textContent = "Original audio";
    $("boundary-controls").hidden = true;
    $("boundary-toggle").setAttribute("aria-expanded", "false");
    this.audios.original.src = base + "/audio/" + index + "/original";
    if (listening) this.audios.censored.src = base + "/audio/" + index + "/censored";
    for (const audio of Object.values(this.audios)) {
      audio.volume = Number($("volume").value);
      audio.defaultPlaybackRate = Number($("speed").value);
      audio.playbackRate = Number($("speed").value);
      audio.preservesPitch = true;
    }
    this.viewport(0, duration);
    this.update();
  }

  loadAssistedWords(words, onChange) {
    this.assistedWords = words;
    this.onAssistedChange = onChange;
    this.assistedSelection = null;
    this.update();
  }

  selectAssistedBoundary(wordIndex, edge) {
    if (!this.assistedWords || !this.assistedWords[wordIndex]) return;
    this.assistedSelection = {wordIndex, edge};
    const word = this.assistedWords[wordIndex];
    if (word.start !== null && word.end !== null) {
      this.selection = {start: word.start, end: word.end};
    }
    this.update();
  }

  nudgeAssistedBoundary(delta) {
    const selected = this.assistedSelection;
    if (!selected || !this.editable || !this.assistedWords) return;
    const word = this.assistedWords[selected.wordIndex];
    if (!word || word.start === null || word.end === null) return;
    const gap = Math.min(0.001, word.end - word.start);
    if (selected.edge === "start") {
      word.start = clamp(word.start + delta, 0, word.end - gap);
    } else {
      word.end = clamp(word.end + delta, word.start + gap, this.duration);
    }
    this.selection = {start: word.start, end: word.end};
    this.onAssistedChange?.(selected.wordIndex, {...word});
    this.update();
  }

  // Navigation intent: silence the current item and refuse playback starts
  // until the caller releases the hold (the item may stay loaded if the
  // navigation is refused).
  hold() {
    this.held = true;
    this.operation++;
    this.pendingMove = null;
    this.cancelModes();
    for (const audio of Object.values(this.audios)) audio.pause();
    this.update();
  }

  release() {
    this.held = false;
    if (this.base) this.update();
  }

  setEditable(editable) {
    this.editable = editable;
    this.update();
  }

  cancelModes() {
    this.compare = false;
    this.region = null;
    $("region-loop").setAttribute("aria-pressed", "false");
  }

  nudgeSelection(edge, delta) {
    if (!this.boundaryStudy || !this.selection || !this.editable) return;
    const before = this.selection;
    const gap = Math.min(0.001, before.end - before.start);
    const next = {...before};
    if (edge === "start") {
      next.start = clamp(before.start + delta, 0, before.end - gap);
    } else {
      next.end = clamp(before.end + delta, before.start + gap, this.duration);
    }
    if (!(next.start < next.end)) return;
    if (this.region || this.compare || !this.audio.paused) {
      this.operation++;
      this.pendingMove = null;
      this.audio.pause();
      this.cancelModes();
    }
    this.selection = next;
    this.update();
  }

  async ready(audio, operation) {
    if (audio.error) throw new Error("Audio unavailable");
    if (audio.readyState >= 1) return operation === this.operation;
    await new Promise((resolve, reject) => {
      const done = () => { cleanup(); resolve(); };
      const failed = () => { cleanup(); reject(new Error("Audio unavailable")); };
      const cleanup = () => {
        clearTimeout(timeout);
        audio.removeEventListener("loadedmetadata", done);
        audio.removeEventListener("error", failed);
      };
      const timeout = setTimeout(failed, 10000);
      audio.addEventListener("loadedmetadata", done, {once: true});
      audio.addEventListener("error", failed, {once: true});
    });
    return operation === this.operation;
  }

  async move(variant, position, play, operation) {
    this.pendingMove = {position: clamp(position, 0, this.duration), play};
    try {
      for (const audio of Object.values(this.audios)) audio.pause();
      this.variant = variant;
      this.error();
      this.update();
      const audio = this.audio;
      if (!await this.ready(audio, operation) || operation !== this.operation) return;
      this.pendingMove = null;
      audio.currentTime = clamp(position, 0, Number.isFinite(audio.duration) ? audio.duration : this.duration);
      if (play) await audio.play();
      if (operation === this.operation) this.update();
    } catch {
      if (operation === this.operation) {
        this.pendingMove = null;
        this.error("Playback failed. Try playing the audio again.");
        this.update();
      }
    }
  }

  async switchTo(variant) {
    if (!this.base || this.held || (!this.listening && variant === "censored")) return;
    if (variant === this.variant) return;
    const position = this.pendingMove?.position ?? this.audio.currentTime;
    const playing = this.pendingMove?.play ?? !this.audio.paused;
    this.cancelModes();
    await this.move(variant, position, playing, ++this.operation);
  }

  async toggle() {
    if (!this.base || this.held) return;
    if (this.pendingMove?.play) {
      this.cancelModes();
      await this.move(this.variant, this.pendingMove.position, false, ++this.operation);
      return;
    }
    if (!this.audio.paused) {
      this.operation++;
      this.pendingMove = null;
      this.audio.pause();
      this.cancelModes();
      this.update();
      return;
    }
    const operation = ++this.operation;
    this.cancelModes();
    await this.move(this.variant, this.pendingMove?.position ?? (this.audio.ended ? 0 : this.audio.currentTime), true, operation);
  }

  seek(position) {
    if (!this.base) return;
    if (this.pendingMove) {
      this.move(this.variant, position, this.pendingMove.play, ++this.operation);
    } else if (this.audio.readyState >= 1) {
      try {
        this.audio.currentTime = clamp(position, 0, this.duration);
        this.update();
      } catch { this.error("Could not seek in this audio."); }
    } else {
      this.move(this.variant, position, false, ++this.operation);
    }
  }

  jump(delta) {
    this.cancelModes();
    this.seek((this.pendingMove?.position ?? this.audio.currentTime) + delta);
  }

  async playComparison() {
    if (!this.listening || !this.base || this.held) return;
    this.cancelModes();
    this.compare = true;
    await this.move("original", 0, true, ++this.operation);
  }

  ended(variant) {
    if (!this.base || this.held || variant !== this.variant) return;
    if (this.region?.loop) {
      this.seek(this.region.start);
      this.audio.play().catch(() => this.error("Could not loop the selection."));
    } else if (this.compare && variant === "original") {
      this.move("censored", 0, true, ++this.operation);
    } else {
      this.cancelModes();
      this.update();
    }
  }

  async playRegion(loop, variant = this.variant) {
    if (!this.selection || !this.base || this.held) return;
    this.cancelModes();
    this.region = {...this.selection, loop};
    $("region-loop").setAttribute("aria-pressed", loop);
    await this.move(variant, this.region.start, true, ++this.operation);
  }

  tick() {
    const t = this.audio.currentTime;
    if (this.region && !this.audio.paused && t >= this.region.end) {
      if (this.region.loop) this.seek(this.region.start);
      else {
        this.audio.pause();
        this.seek(this.region.end);
        this.cancelModes();
      }
    }
    this.update();
  }

  zoom(factor) {
    if (!this.duration) return;
    const width = clamp((this.end - this.start) * factor, Math.min(0.05, this.duration), this.duration);
    const center = this.audio.currentTime >= this.start && this.audio.currentTime <= this.end
      ? this.audio.currentTime : (this.start + this.end) / 2;
    const start = clamp(center - width / 2, 0, this.duration - width);
    this.viewport(start, start + width);
  }

  viewport(start, end) {
    this.start = start;
    this.end = end;
    const width = end - start;
    $("pan-label").hidden = width >= this.duration - 0.00001;
    $("pan").max = Math.max(0, this.duration - width);
    $("pan").value = start;
    this.data = [];
    this.draw();
    this.waveRequest?.abort();
    if (!this.base || !(end > start)) return;
    const controller = new AbortController();
    this.waveRequest = controller;
    const generation = this.generation;
    const params = new URLSearchParams({start, end, bins: 1200});
    fetch(this.base + "/wave/" + this.index + "?" + params, {signal: controller.signal})
      .then(response => {
        if (!response.ok) throw new Error("waveform");
        return response.json();
      })
      .then(data => {
        if (generation === this.generation && this.waveRequest === controller) {
          this.data = data; this.draw();
        }
      })
      .catch(error => {
        if (error.name !== "AbortError" && generation === this.generation && this.waveRequest === controller)
          this.error("Could not load the original waveform. Audio playback may still work.");
      });
  }

  x(time) { return (time - this.start) / (this.end - this.start) * this.canvas.clientWidth; }

  timeAt(event) {
    const rect = this.canvas.getBoundingClientRect();
    return clamp(this.start + clamp((event.clientX - rect.left) / rect.width, 0, 1) * (this.end - this.start), 0, this.duration);
  }

  pointerDown(event) {
    if (!this.duration || event.button !== 0) return;
    const time = this.timeAt(event);
    const x = this.x(time);
    let selectionEdge = null;
    let assistedBoundary = null;
    if (this.assistedWords && this.editable) {
      let nearest = 12;
      this.assistedWords.forEach((word, wordIndex) => {
        if (word.start === null || word.end === null) return;
        for (const edge of ["start", "end"]) {
          const distance = Math.abs(this.x(word[edge]) - x);
          if (distance < nearest) {
            nearest = distance;
            assistedBoundary = {wordIndex, edge};
          }
        }
      });
    }
    if (this.boundaryStudy && this.editable && this.selection) {
      const distances = ["start", "end"].map(edge => [edge, Math.abs(this.x(this.selection[edge]) - x)]);
      distances.sort((a, b) => a[1] - b[1]);
      if (distances[0][1] < 12) selectionEdge = distances[0][0];
    }
    let marker = null;
    if (!selectionEdge && this.boundary && this.boundaryVisible && this.editable) {
      const distances = ["start", "end"].map(edge => [edge, Math.abs(this.x(this.boundary[edge]) - x)]);
      distances.sort((a, b) => a[1] - b[1]);
      if (distances[0][1] < 12) marker = distances[0][0];
    }
    this.drag = {
      time, x, marker, selectionEdge, assistedBoundary,
      before: this.boundary ? {...this.boundary} : null,
      beforeSelection: this.selection ? {...this.selection} : null,
      beforeAssistedWord: assistedBoundary && this.assistedWords
        ? {...this.assistedWords[assistedBoundary.wordIndex]} : null,
    };
    this.canvas.setPointerCapture(event.pointerId);
  }

  pointerMove(event) {
    if (!this.drag) return;
    const t = this.timeAt(event);
    if (this.drag.marker) {
      const gap = Math.min(0.001, this.duration / 2);
      const draft = {...this.drag.before};
      if (this.drag.marker === "start") draft.start = clamp(t, 0, draft.end - gap);
      else draft.end = clamp(t, draft.start + gap, this.duration);
      this.boundary = draft;
    } else if (this.drag.assistedBoundary) {
      const {wordIndex, edge} = this.drag.assistedBoundary;
      const word = this.assistedWords[wordIndex];
      const gap = Math.min(0.001, word.end - word.start);
      if (edge === "start") word.start = clamp(t, 0, word.end - gap);
      else word.end = clamp(t, word.start + gap, this.duration);
      this.assistedSelection = {wordIndex, edge};
      this.selection = {start: word.start, end: word.end};
      this.onAssistedChange?.(wordIndex, {...word});
    } else if (this.drag.selectionEdge) {
      const draft = {...this.drag.beforeSelection};
      const gap = Math.min(0.001, draft.end - draft.start);
      if (this.drag.selectionEdge === "start") {
        draft.start = clamp(t, 0, draft.end - gap);
      } else {
        draft.end = clamp(t, draft.start + gap, this.duration);
      }
      this.selection = draft;
    } else if (Math.abs(this.x(t) - this.drag.x) >= 4) {
      this.selection = {start: Math.min(t, this.drag.time), end: Math.max(t, this.drag.time)};
    }
    this.update();
  }

  pointerUp(event) {
    if (!this.drag) return;
    const drag = this.drag;
    this.pointerMove(event);
    this.drag = null;
    if (drag.marker) {
      if (this.boundary) this.changeBoundary({...this.boundary});
    } else if (drag.assistedBoundary) {
      this.update();
    } else if (drag.selectionEdge) {
      // Fine-editing a selection does not assign it to a word.
      this.update();
    } else {
      this.cancelModes();
      const time = this.timeAt(event);
      if (Math.abs(this.x(time) - drag.x) < 4) this.seek(time);
    }
    this.update();
  }

  changeBoundary(value) {
    this.boundary = value;
    this.onBoundary(value);
    this.update();
  }

  update() {
    const t = this.pendingMove?.position ?? (this.audio.currentTime || 0);
    $("position").textContent = clock(t);
    $("duration").textContent = clock(this.duration);
    $("seek").max = this.duration;
    $("seek").value = t;
    $("play").textContent = (this.pendingMove?.play ?? !this.audio.paused) ? "Pause" : "Play";
    $("audio-label").textContent = (this.variant === "original" ? "Original" : "Censored") + " audio · original waveform";
    $("original").setAttribute("aria-pressed", this.variant === "original");
    $("censored").setAttribute("aria-pressed", this.variant === "censored");
    const selection = this.selection && this.selection.end > this.selection.start;
    for (const id of ["region-play", "region-loop", "region-clear"]) $(id).disabled = !selection;
    $("selection-label").textContent = selection
      ? "Selection: " + clock(this.selection.start) + " – " + clock(this.selection.end)
      : "Drag across the original waveform to select a region.";
    $("boundary-use").disabled = !selection || !this.editable;
    $("boundary-play").disabled = !this.boundary;
    $("boundary-reset").disabled = !this.boundary || !this.editable;
    $("boundary-remove").disabled = !this.boundary || !this.editable;
    $("boundary-label").textContent = this.boundary
      ? "Human estimate: " + clock(this.boundary.start) + " – " + clock(this.boundary.end)
      : "No human marks";
    $("selection-edge-controls").hidden = !this.boundaryStudy || !selection;
    for (const id of [
      "selection-start-earlier", "selection-start-later",
      "selection-end-earlier", "selection-end-later",
    ]) $(id).disabled = !selection || !this.editable;
    this.draw();
  }

  draw() {
    const canvas = this.canvas, ctx = this.context;
    const width = canvas.clientWidth, height = canvas.clientHeight;
    if (!width || !height || !ctx) return;
    const ratio = devicePixelRatio || 1;
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio); canvas.height = Math.round(height * ratio);
    }
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const style = getComputedStyle(canvas);
    const color = name => style.getPropertyValue(name).trim();
    ctx.strokeStyle = color("--line");
    ctx.beginPath(); ctx.moveTo(0, height / 2); ctx.lineTo(width, height / 2); ctx.stroke();
    if (this.data.length) {
      ctx.strokeStyle = color("--wave");
      ctx.lineWidth = Math.max(1, width / this.data.length);
      ctx.beginPath();
      this.data.forEach(([low, high], index) => {
        const x = (index + 0.5) * width / this.data.length;
        ctx.moveTo(x, height / 2 - high * height * .48);
        ctx.lineTo(x, height / 2 - low * height * .48);
      });
      ctx.stroke();
    }
    if (this.selection && this.end > this.start) {
      ctx.fillStyle = color("--selection");
      ctx.fillRect(this.x(this.selection.start), 0, this.x(this.selection.end) - this.x(this.selection.start), height);
      if (this.boundaryStudy) {
        ctx.strokeStyle = color("--accent");
        ctx.lineWidth = 3;
        for (const edge of ["start", "end"]) {
          const x = this.x(this.selection[edge]);
          ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke();
          ctx.fillRect(x - 5, 0, 10, 12);
        }
      }
    }
    if (this.assistedWords) {
      ctx.lineWidth = 2;
      this.assistedWords.forEach((word, wordIndex) => {
        if (word.start === null || word.end === null) return;
        for (const edge of ["start", "end"]) {
          const x = this.x(word[edge]);
          const selected = this.assistedSelection?.wordIndex === wordIndex &&
            this.assistedSelection?.edge === edge;
          ctx.strokeStyle = selected ? color("--marker") : color("--accent");
          ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke();
          ctx.fillStyle = selected ? color("--marker") : color("--accent");
          ctx.fillRect(x - 4, 0, 8, 10);
        }
      });
    }
    if (this.boundaryVisible && this.boundary && this.end > this.start) {
      ctx.strokeStyle = color("--marker");
      ctx.lineWidth = 3;
      for (const edge of ["start", "end"]) {
        const x = this.x(this.boundary[edge]);
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke();
        ctx.fillStyle = color("--marker"); ctx.fillRect(x - 5, 0, 10, 12);
      }
    }
    if (this.end > this.start) {
      ctx.strokeStyle = color("--playhead");
      ctx.lineWidth = 2;
      const x = this.x(this.pendingMove?.position ?? this.audio.currentTime);
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke();
    }
  }
}
