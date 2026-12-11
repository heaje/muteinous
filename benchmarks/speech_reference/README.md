# Human-reference speech qualification harness

Local tools for Issue #104; application code must not import this directory.
All audio, manifests, annotations, transcripts, hypotheses, and per-clip outputs
must stay outside the repository. Only maintainer-approved aggregates may be
published. The sampler, annotation page, hypothesis runner, and scorer have been
run once on a private pilot; its aggregates are unpublished. Two private
listening pilot sets were prepared and judged; their aggregate summaries remain
private and unpublished. Review found an inverted pre-cut fade in generated
pilot cuts, capable of producing clicks and potentially affecting judgments.
The code fix was reviewed, but impact on existing judgments is unknown; they
remain provisional and have not been rerun.

The workflow below assumes private directories outside the repository and
already-installed models. Replace `<private-root>` and other placeholders with
your authorized paths; do not put private paths in published material.

## PowerShell workflow

### 1. Build a private sample

Run the sampler on one or more labeled WAV roots. Labels are opaque identifiers,
not public title names. `--group-depth` (default `1`) uses that many directory
components below each root as the folder group; `0` groups the whole root
together. Sampling is seeded and stratifies by folder group and duration bucket
(`<1`, `1-3`, `3-10`, `>=10` seconds) only. Content strata such as speech,
overlap, and language come from annotation labels, not the sampler.

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\sample.py --root A=<private-root>\audio-a --root B=<private-root>\audio-b --out <private-root>\pilot --count 60 --seed 1 --group-depth 1
```

To construct a pilot disjoint from a separately selected held-out set, pass its
manifest with `--exclude-manifest`; repeat the option for multiple manifests.
Exclusions apply by root label plus relative path and by source content hash.
For example:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\sample.py --root A=<private-root>\audio-a --out <private-root>\pilot --count 60 --seed 1 --group-depth 1 --exclude-manifest <private-root>\held-out\manifest.json
```

The sampler copies selected WAVs to `clips\` and writes `manifest.json` under
the output directory. Keep both private.

### 2. Annotate without model output

Start a localhost annotation session; it prints a private session URL and opens
it in the browser. `--no-browser` suppresses automatic opening and `--port`
selects a port (default `0`, an available port):

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\annotate.py --manifest <private-root>\pilot\manifest.json --clips-dir <private-root>\pilot\clips --annotations <private-root>\pilot\annotations
```

The page shows the opaque clip ID and position/completion count, audio playback,
clip labels (content, language, non-speech kind, speaker count, overlap, quality
note), overlap spans, and transcript/word rows. Listen and transcribe blind: do
not inspect model output; type what is heard verbatim and spell numbers out.
Transcript and clip labels are required; word times are optional and may be
skipped. The **Show timing tools (optional)** checkbox is off by default and is
not persisted. When enabled, timing tools include word-time fields and buttons,
waveform boundary marks/dragging, playback controls, looping, zoom, and
shortcuts: Space plays/pauses, `[` and `]` set the selected word's start/end to
the playhead, and Left/Right nudge its start/end by 1 ms (hold Shift for 10 ms).

Edits to an unfinished clip autosave as drafts; a clip already marked complete
re-saves as complete and falls back to draft, with a footer message, if an edit
makes it invalid. **Save draft** also saves a draft. Drafts can be incomplete.
**Mark complete** validates the annotation (including required speech/non-speech
labels and, for English speech, transcript rows); word times are not required.
Invalid entries remain unsaved and show an error. Existing valid annotations
resume when the session is reopened. **Next unfinished** navigates among clips
not marked complete. Annotation files are one `<clip_id>.json` each, stored in
the private annotations directory.

Write each spoken word as its own row. Hyphenated compounds such as
“well-known” are one row because the recognizer emits them as one word; phrases
the recognizer splits into two words, such as “New York” or “forty two”, should
be two rows. Each word row must contain at least one letter or digit;
punctuation-only rows are rejected for complete English annotations.

### 3. Run hypotheses only when authorized

Both modes use the installed local pipeline and models only; the runner does
not download models. Running against private audio requires explicit maintainer
authorization. Output must remain private.

ASR mode recognizes audio and aligns its recognized words:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\run_hypotheses.py --models-root <installed-models> --manifest <private-root>\pilot\manifest.json --clips-dir <private-root>\pilot\clips --annotations <private-root>\pilot\annotations --out <private-root>\pilot\asr --mode asr --threads 1 --workers 1
```

Both modes require `--annotations` containing completed English targets; the
reference-aligned mode aligns the human reference transcript instead of
recognizing audio:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\run_hypotheses.py --models-root <installed-models> --manifest <private-root>\pilot\manifest.json --clips-dir <private-root>\pilot\clips --annotations <private-root>\pilot\annotations --out <private-root>\pilot\reference-aligned --mode reference-aligned --threads 1 --workers 1
```

`--threads` and `--workers` must be positive. In reference-aligned mode only
complete English speech annotations are run; non-English and non-speech clips
are skipped. The runner defaults to one worker (not the production default).
Each output directory contains private `hypotheses.jsonl` and `run.json`.
Hypothesis JSONL records include `schema`, `clip_id`, `mode`,
`assessment_kind`, `transcript`, `words` (word/start/end), `bounded_output`,
`duration_seconds`, `recognition_seconds`, `alignment_seconds`, and
`elapsed_seconds`; failed clip records also include `failure_code`. `run.json`
records mode, resources, worker/thread settings, platform, preparation identity,
and pinned model identities from the pipeline, but not model file hashes.

### 4. Score and inspect aggregates

Choose `pilot` or `held-out` for `--label`. Scoring needs completed annotations
and a hypotheses JSONL; optional run metadata and a second hypothesis file can
also be supplied. The JSON and optional Markdown outputs are aggregate reports,
not per-clip output:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\score.py --manifest <private-root>\pilot\manifest.json --annotations <private-root>\pilot\annotations --hypotheses <private-root>\pilot\asr\hypotheses.jsonl --run-json <private-root>\pilot\asr\run.json --label pilot --protocol-revision <revision> --out <private-root>\pilot\aggregate.json --markdown <private-root>\pilot\aggregate.md
```

The privacy backstop is deliberately narrow, not a comprehensive scanner.
Inspect every aggregate before publication and publish only with maintainer
approval. See [`schema.py`](schema.py) for exact manifest and annotation
validation. Manifests contain schema/seed/time, root labels and paths, and clip
IDs, source paths and hashes, durations, audio properties, and folder groups.
Annotations contain schema/clip ID/status, content/language/non-speech labels,
speaker/overlap labels and spans, quality note, words and their timings/flags/
alternatives, and annotation time.

The scorer reports word-boundary timing only for clips where every
non-uncertain reference word is timed; clips otherwise increment
`timing_not_annotated`. If no timing reference is annotated, the timing section
states `no human timing reference annotated`. This optional report is not the
primary timing-quality assessment.

Use protocol revisions matching `^[A-Za-z0-9._+-]{1,64}$` for
`--protocol-revision`.

### 5. Assess cut usability by listening

After running `run_hypotheses.py`, prepare a private listening set outside the
repository. The prepare command creates silenced-cut and original WAVs plus
`items.json`; optional `--head-ms` and `--tail-ms` are plain nonnegative
parameters, both defaulting to zero. They are recorded in the private output;
they are not margin recommendations. For ASR mode:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\listen_cuts.py prepare --manifest <private-root>\pilot\manifest.json --clips-dir <private-root>\pilot\clips --hypotheses <private-root>\pilot\asr\hypotheses.jsonl --annotations <private-root>\pilot\annotations --mode asr --out <private-root>\pilot\asr\cuts --seed 1
```

Only completed English speech targets are eligible. `--annotations` is optional;
when supplied it must name an existing directory and supplies the private human
transcript shown as context for eligible clips. Clips with a missing, invalid,
draft, non-speech, or non-English annotation are skipped and counted, not fatal.
In reference-aligned mode, reference words also provide human text. Without annotations, only the
target word is shown and repeated words can be ambiguous. `items.json` records the run ID, and prepare refuses to
reuse a directory containing judgments, preventing stale judgments from being
carried into a new run. For reference-aligned mode, use that run's hypotheses:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\listen_cuts.py prepare --manifest <private-root>\pilot\manifest.json --clips-dir <private-root>\pilot\clips --hypotheses <private-root>\pilot\reference-aligned\hypotheses.jsonl --annotations <private-root>\pilot\annotations --mode reference-aligned --out <private-root>\pilot\reference-aligned\cuts --seed 1
```

Judge the prepared items in the localhost-only browser page. First mark the
target's start and end on an original-clip waveform (markers begin unset); the
human transcript context is shown without positioning/highlighting the target.
Use zoom buttons or the wheel, **Pan left/right** buttons or Shift+wheel to pan,
click to set the playhead, drag markers, play the whole original or selection,
and optionally loop the selection. `[` and `]` set start/end to the playhead;
Left/Right nudge the selected marker by 1 ms (Shift: 10 ms). Space replays the
last playback, including a marked selection. The cut version
and judgment radios stay locked until saving a mark or choosing **Can't tell /
skip**; original playback remains available. Choose skip when a mark is not
possible.
Marks save atomically under `<items-dir>\marks\<item>.json`; judgments save under
`<items-dir>\judgments\<item>.json`. Both remain private and include run
identity. The server withholds model/cut times from item API responses and blocks
cut-audio requests until a mark or skip is saved. The WAV files themselves remain
on disk in the private directory, so blinding is partly procedural. Then judge
target residue (`none`, `start`, `end`, `both`, `most`) and
neighbor damage (`no`, `before`, `after`, `both`). **Play cut version** and
**Play original** each play once; 1=cut and 2=original.

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\judge.py --items-dir <private-root>\pilot\asr\cuts
```

Then emit the privacy-preserving aggregate:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\listen_cuts.py summarize --items-dir <private-root>\pilot\asr\cuts --label pilot --protocol-revision <revision> --out <private-root>\pilot\asr\cut-aggregate.json
```

Summarize the reference-aligned set the same way, using its items directory and
output path. Summaries report clean-cut, residual-word, and neighbor-damage
rates, plus marked/skipped/unmarked counts and by-bucket median/p90 start margin
needed, end margin needed, extra cut audio, coverage shares, and `small_n` flags.
Extra cut audio is the silenced cut interval outside the human mark. “Covers human
within tolerance” compares the bare model span to the mark; “fully covered at
prepared margins” compares the actual prepared cut interval (clipped to the clip)
to the mark. `--tolerance-ms` sets the coverage tolerance (default 10 ms).
Judgment/mark consistency counts distinguish judgments without marks, non-skipped
marks without judgments, and skipped marks without judgments. Aggregates contain
no words, IDs, clip names, paths, or per-item values. Judgments remain provisional
from one annotator. This overlaps
the #124 listening protocol; #124 owns margin/cap choices and edit policy. The
tool does not set margins, caps, or edit policy.
With very few marked targets the median/p90 equals individual values; publish
such aggregates only with the maintainer's approval.

### Scoring scope and interpretation

Recognition metrics (WER, exact-line rate, and fully-missed English lines) use
only complete annotations for English speech clips whose ASR-mode hypothesis
was assessed `speech-recognized` or `no-speech-recognized`. Timing uses those
eligible ASR records and reference-aligned records; reference-aligned records
contribute timing only, not recognition metrics. Other outcomes—including
`not-assessed`, `failed`, `silent`, and `gate-skipped`—are counted under
`recognition_excluded` only when they are
complete English-speech clips in ASR mode that produced no recognition result;
they are never silently counted as deletions. Non-speech, unsupported-language,
and reference-aligned outcomes have their own counters. Check the excluded
count to see how many English clips produced no recognition result. Non-speech
and unsupported/mixed/unknown-language clips report clip and hypothesis-word
counts (insertions), not WER. A zero reference-word denominator produces a
null rate. Clips whose audio cannot be read are recorded as `failed`.

Uncertain words are counted (total and number matched) and excluded from the
WER denominator and proper-noun error rate; they do not have a separate error
rate. Reference-aligned clips over the aligner's limit are `not-assessed` and
reported in coverage, not as timing errors. Timing is computed on
edit-matched reference words only: deleted, inserted, and substituted words
are excluded from boundary metrics. Matched words with null hypothesis times
use a fixed uniform fallback.

References and hypotheses use casefolded alphanumeric tokens, allowing an
internal apostrophe; punctuation and underscores are discarded. Word tokens
are compared as whole token lists, with declared name alternatives allowed.
Digits are not expanded: a digit-string hypothesis against a spelled-out
reference is an error, a known v1 limitation. The wav2vec2 aligner vocabulary
rejects accented characters, so reference-aligned mode may fail on clips with
accented reference words, including proper names.

Reported measurable strata are English speech; clean single speaker (English
speech, one speaker, no overlap); overlap; multi-speaker; bark (under 1 second);
long (at least 10 seconds); over 120 seconds; unsupported/mixed/unknown
language; non-speech by kind; and `has-alternatives`. The last is only a proxy
for proper names and also includes any spelling variant. Vocal effort in speech
and sound under speech are not measurable in v1: the annotation schema has no
field for them (`vocal-effort` is available only as a non-speech kind). The
sampler cannot guarantee content-stratum coverage; check coverage after
annotation and use targeted resampling or a schema extension before held-out
scoring if needed.

## Limits and tests

This is a single-annotator protocol with no retest. Optional manually entered
word times, if collected, are report-only and provisional; listening judgments
are also from one annotator. SAPI fixtures are not human reference.

Run the harness unit tests with:

```powershell
.venv\Scripts\python.exe -m unittest discover -s benchmarks/speech_reference
```

## Unverified

The annotation JavaScript has no automated tests. The coordinator exercised it manually in one embedded browser panel (Chromium-based) against synthetic tone clips, after two independent-review/fix rounds, and observed: transcript entry and word rows; start/end typing; Mark complete with server validation errors shown; non-speech completion; autosave ordering (a later autosave no longer overwrites 'complete'); uncertain/filler flags, +/- ms nudges and 'Start = playhead' persisting after an autosave; draft autosave with a half-set word (the lone edge stays on screen and is omitted from the saved draft, with a footer note) while Mark complete still reports unpaired timings. Not exercised: actual audio output/playback, waveform marker dragging, loop/zoom, the transcript re-split (LCS) behavior, the non-speech confirmation dialog, overlap-span editing, keyboard shortcuts, other browsers, narrow windows, and real (non-synthetic) audio. The page is not claimed verified beyond that.

The listening judging page's JavaScript is not covered by automated tests. The
coordinator exercised it in one embedded Chromium panel with synthetic tones:
click to set playhead, `[` and `]`, 1 ms and 10 ms nudges, marker drag, zoom,
pan, save mark, skip, cut-playback and judgment unlock, save-and-next through
the last item, and summarize numbers hand-checked against ground truth. Not
exercised: real audio playback, any real clips, touch/pen, other browsers, loop
and Play selection output audibility, Space replay after a selection, or narrow
windows. Two private listening pilot sets were prepared and judged, but
aggregate summaries remain private and unpublished. A reviewed fix corrected
an inverted pre-cut fade capable of producing clicks and potentially affecting
judgments; impact on existing judgments is unknown, and they remain provisional
and have not been rerun. No held-out qualification has occurred.

For a browser panel that reroutes localhost through a preview proxy, the server's Host check (127.0.0.1:<port> or localhost:<port>) will reject proxied Host headers by design; use a normal browser at the printed URL.
- `run_hypotheses.py` has been run once against installed models and private
  pilot audio; no results are published.
- Linux and macOS are untested.
