# Human-reference speech qualification harness

Local tools for Issue #104; application code must not import this directory.
All audio, manifests, annotations, transcripts, hypotheses, and per-clip outputs
must stay outside the repository. Only maintainer-approved aggregates may be
published. The sampler, runner, scorer, and listening-cut preparation/summary
tools have been used on private pilot data; aggregates remain unpublished and
pilot listening judgments are provisional because an inverted pre-cut fade
defect could have affected them. Impact on existing judgments is unknown.
The #162 local interface is described in the [usage guide](interface-usage.md); implementation and acceptance evidence are tracked in [PR #166](https://github.com/heaje/muteinous/pull/166).

The workflow below assumes private directories outside the repository and
already-installed models. Replace placeholders with authorized paths; do not
put private paths in published material. Any run on private audio requires
explicit maintainer authorization.

Interface-managed annotation/judgment paths are coordinated with their
state root's `.writer.lock`; standalone historical directories are not. A
standalone input may be read-only and does not acquire or create a lockfile.
Standalone inputs are not coordinated with external writers that do not use
this interface lock; no universal locking guarantee is implied. Replay `prepare` (with `--annotations`
and `--paired-with`) and held-out `summarize` of a replayed sample also lock the
managed annotation roots of the predecessor and its recorded replay ancestors;
standalone ancestor directories are not locked.

## PowerShell workflow

### 1. Build a private sample

Run the sampler on one or more labeled WAV roots. Labels are opaque identifiers,
not public title names. `--group-depth` (default `1`) uses that many directory
components below each root as the folder group; `0` groups the whole root.
Allocation balances root representation subject to availability, then stratifies by folder and duration. Use multiple separately authorized games with opaque root labels. Review game-level and acoustic/content diversity privately. The sampler has no quotas of its own; the protocol sets the study's root and clip counts.

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\sample.py --root A=<private-root>\audio-a --root B=<private-root>\audio-b --out <private-root>\pilot --count <count> --seed <seed> --group-depth 1
```

To construct a pilot disjoint from a separately selected held-out set, pass its
manifest with `--exclude-manifest`; exclusions apply by source path and content
hash. The sampler writes a private manifest and copied clips.

### 2. Annotation files

Use the local interface to create one schema 2 `<clip_id>.json` file per clip in the private session annotations directory. The example and fields below describe historical schema 1, still accepted by the loader. Schema 2 replaces integer `speaker_count` with `speaker` (`one`, `multiple`, `unknown`, or null) and boolean overlap with `yes`, `no`, `unknown`, or null. For completed speech both classifications and language are required; for non-speech these are null and a sound kind is required. Drafts may have unanswered fields. The UI adds natural `transcript` and `ui_skipped` fields; skipped records are drafts.

```json
{
  "schema": 1,
  "clip_id": "c0001",
  "status": "complete",
  "content": "speech",
  "language": "english",
  "non_speech_kind": null,
  "speaker_count": 1,
  "overlap": false,
  "overlap_spans": [],
  "quality_note": "",
  "words": [
    {
      "text": "example",
      "start": null,
      "end": null,
      "uncertain": false,
      "filler": false,
      "alternatives": []
    }
  ],
  "annotated_at": "2026-12-11T12:00:00Z"
}
```

For historical schema 1, `schema` is integer `1`; IDs match `c` followed by at least four digits and
must match the manifest. `status` is `draft` or `complete`; `content` is
`speech` or `non-speech`; `language` is null or `english`, `unsupported`,
`mixed`, or `unknown`; `non_speech_kind` is null or `silence`, `effect`,
`music`, `vocal-effort`, `ambience`, or `other`. `speaker_count` is a nonnegative integer (zero for non-speech and positive for speech). `overlap` is boolean; each overlap span has finite,
non-boolean `start` and `end` values satisfying `0 <= start < end <= clip
duration`, plus boolean `intelligible`. `words` is a list of objects with
nonempty string `text`, boolean `uncertain` and `filler`, and string-list
`alternatives`. `start` and `end` may both be omitted or null; otherwise they
must be finite non-boolean numbers satisfying `0 <= start < end <= clip
duration`. `annotated_at` is a nonempty string and `quality_note` is a string.
Complete English speech annotations require at least one transcript word;
complete non-speech annotations require a non-speech kind. See
[`schema.py`](schema.py) for the authoritative validation contract. Times are
clip-relative seconds. Keep annotation files and the source manifest private.

### 3. Run hypotheses only when authorized

Both modes use installed local models; the runner does not download models.
`--annotations` is required only in reference-aligned mode. When supplied in
ASR mode, it is used to bind the run to the current annotations.
`--aligner-backend` selects `wav2vec2` (the unchanged default) or `nemo_int8`.
The NeMo research candidate reads its local files from `--nemo-dir`; that option
is required with `--aligner-backend nemo_int8`. Both choices keep Parakeet as
the ASR recognizer. Reference-aligned mode normalizes reference words using the
selected aligner's normalization, and `run.json` records the selected backend
and the constructed aligner identity.

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\run_hypotheses.py --models-root <installed-models> --manifest <private-root>\pilot\manifest.json --clips-dir <private-root>\pilot\clips --annotations <private-root>\pilot\annotations --out <private-root>\pilot\asr --mode asr --threads 1 --workers 1
```

For the local NeMo CTC INT8 research candidate, add
`--aligner-backend nemo_int8 --nemo-dir <installed-nemo-candidate>`.

Reference-aligned mode aligns completed English reference transcripts rather
than recognizing audio:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\run_hypotheses.py --models-root <installed-models> --manifest <private-root>\pilot\manifest.json --clips-dir <private-root>\pilot\clips --annotations <private-root>\pilot\annotations --out <private-root>\pilot\reference-aligned --mode reference-aligned --threads 1 --workers 1
```

Keep `hypotheses.jsonl` and `run.json` private.

Before writing any run output, the runner hashes every manifest clip in
`--clips-dir` and aborts on any mismatch with the manifest's `source_sha256`;
a failed preflight writes no `hypotheses.jsonl` or `run.json`. Each clip is also
hashed again before it is decoded; a clip whose audio differs from the manifest
at that check is written as an unbound `failed` record with
`source-identity-mismatch`. This recheck is not a guarantee: a modification
between that hash and the separate decode is not guaranteed to be caught, and
standalone inputs are not coordinated with external writers (see the top of this
README). Stage timings (`recognition_seconds`,
`alignment_seconds`) sum only completed stage calls within a clip. A stage that
did not run, or whose only call raised, is `null`, not zero. A failed record
keeps any stage time from calls that completed before the failure. Scoring
counts failed records in resource timing, so those kept durations can enter the
stage medians; the medians skip `null` values.

### 4. Score and inspect aggregates

Scoring reads completed annotations and hypotheses and emits aggregate JSON and
optional Markdown. Use `pilot` or `held-out` for `--label`.

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\score.py --manifest <private-root>\pilot\manifest.json --annotations <private-root>\pilot\annotations --hypotheses <private-root>\pilot\asr\hypotheses.jsonl --label pilot --protocol-revision <revision> --out <private-root>\pilot\aggregate.json
```

The privacy backstop is deliberately narrow, not a comprehensive scanner.
Inspect aggregates before publication and publish only with maintainer
approval. Optional word-boundary timing is reported only for clips where every
non-uncertain reference word is timed; otherwise clips increment
`timing_not_annotated`.

Scorer aggregates carry `schema: 2`. Schema 2 corrects the meaning of some
fields: `insertions` is alignment-only, and `not-assessed` records are excluded
from the non-speech, unsupported-language, and silence-recall denominators. Schema
1 and schema 2 values for those corrected fields are not field-for-field
comparable without re-scoring; distinguish aggregates by their `schema` value and
do not re-label historical schema 1 files. Other fields are not covered by this
note.

`metrics.sensitivity_wer` is a separate descriptive aggregate; headline `metrics.wer`
is unchanged. It covers every complete English speech clip with an ASR-mode record.
`speech-recognized` and `no-speech-recognized` use the headline alignment. A
`gate-skipped`, `silent` or `failed` result counts as deletions of each certain
reference word, and its hypothesis words must be empty. Uncertain words are excluded
from the denominator, and `rate` is null when that denominator is zero. `not-assessed`
clips (over the clip limit) are explicitly not scored. `excluded` counts, without
scoring, English speech clips with no hypothesis (`missing_hypothesis`),
reference-aligned records (`reference_aligned`), not-assessed clips
(`not_assessed`), and non-speech or non-English clips (`non_speech_or_non_english`).
`n_clips`, `clips_by_kind` and `small_n` (`n_clips` below 5) describe the scored clips.
For complete English speech clips in ASR mode only, a kind outside the ASR contract, or a `gate-skipped`, `silent` or `failed` record carrying words, fails the run; other records are not checked by this block.
The block has no pass/fail or uncertainty fields.

`metrics.sensitivity_wer` is an additive field within schema 2. Aggregates written
before it was added carry `schema: 2` but no `sensitivity_wer` key, so consumers
must check that the key is present before reading it. Its absence means the block
was not computed; it does not mean a zero rate.

Held-out ASR scoring fails closed. A held-out run is ASR when its bound `run.json`
states `mode: "asr"`, or, when that key is absent, when its hypotheses file is not
entirely `reference-aligned`. The primary held-out hypotheses file is refused with a `ValueError` when it mixes modes, regardless of run metadata, so that rule only classifies homogeneous files; the `--hypotheses-b` comparison file is not covered by this check. In an ASR held-out run, a complete English speech clip
of 120 seconds or less with no hypothesis record stops scoring with a `ValueError`
that names no clip, and no aggregate is written. A held-out run without a `mode` key
and without any records cannot be classified from its records, so it is refused when
any eligible clip exists. Clips over 120 seconds, non-English and non-speech clips,
pilot runs, and reference-aligned held-out runs still count missing records
descriptively in `missing_hypothesis`.

### 5. Prepare and summarize listening cuts

`listen_cuts.py prepare` creates private original/cut audio and `items.json`.
`prepare` refuses an output directory that already contains any entry, including
`items.json`, a `judgments` directory, `audio`, unrelated files, and empty
subdirectories. A missing output directory is created; an existing empty one is
accepted.
Use a new empty hypothesis output directory for each run and new, distinct scorer aggregate files for each calculation. The scorer refuses paths inside its inputs or existing output files.

The local interface consumes prepared items/audio and writes judgment files in separate session output directories. `listen_cuts.py summarize` reads these using `--judgments-dir` and emits aggregate-only rates.

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\listen_cuts.py prepare --manifest <private-root>\pilot\manifest.json --clips-dir <private-root>\pilot\clips --hypotheses <private-root>\pilot\asr\hypotheses.jsonl --annotations <private-root>\pilot\annotations --mode asr --out <private-root>\pilot\asr\cuts --seed <seed>
```

#### Research-only production-equivalent renderer (opt-in)

`--cut-renderer legacy` is the default. Its cut waveform and WAV format are
unchanged: the margin-extended interval is silenced and a 5 ms linear ramp lies
outside it. The in-memory buffering is not unchanged: every renderer, and
verification, now builds the complete cut WAV in memory (see the "Memory:" paragraph below).
`--cut-renderer production-censor-blocks` is an explicit research option that renders each cut
through the production `censor_blocks` in `src/muteinous/core/audio/pcm.py`;
no production code is changed. Its fixed parameters are:

- `--head-ms 80 --tail-ms 80`, required; any other margin is refused before
  output is written. These are production `AudioSettings` defaults, not
  recommendations; #124 owned margin policy until its research ended on 2026-12-22.
- `before` and `after` of 80 ms, `fade` of 8 ms, `curve` `cosine`, and 4096-frame
  (`BLOCK_FRAMES`) blocks, with one target per cut.

The target and its 80 ms padding are silenced except that the outer 8 ms of each
padding is a cosine fade from original audio to silence (and back), so the fades
lie inside the padding. `cut_start` and `cut_end` are the outer bounds of that
padding, clamped to the clip. Accepted WAV input is the PCM the harness already
reads: uncompressed (`NONE`) samples of 1 to 4 bytes, that is unsigned 8-bit and
16-, 24- and 32-bit integer, mono or multichannel, interleaved. Other WAV
formats, including float, are refused by the reader, so this harness does not
exercise float representations.

Production items record the renderer as a top-level `cut_renderer` object in
`items.json`: `name` (`production-censor-blocks`), `before_ms` 80, `after_ms` 80,
`fade_ms` 8, `curve` `cosine`, `block_frames` 4096, and `pcm_module_sha256`, the
SHA-256 of the `pcm.py` bytes read at preparation. An item without
`cut_renderer` is legacy, so existing and legacy items keep their recorded
metadata shape and cut bytes. A
`cut_renderer` on a schema 1 file, or one whose fields differ from these values,
is refused when the file loads.

The separate opt-in `neighbor-bounded-tail` arm also requires
`--head-ms 80 --tail-ms 80`, plus an explicit `--guard-ms`; its `--max-extra-ms`
defaults to 60. It keeps the 80 ms head and uses the rule `tail =
max(0, min(80 ms + max-extra, next-start - guard - target-end))` for a valid,
non-overlapping immediate successor. The last word gets the full 80 ms plus the
extra cap; untimed, invalid, touching, or overlapping successors get the 80 ms
baseline. A tight valid gap may shorten the tail to zero. The recorded rule
version and per-item applied tail, rule class, and clip-edge clamp marker are
verified on re-render. It can replay the same selected targets from a
production-renderer set; other renderer transitions remain refused. This is
research-only and does not change production.

The opt-in `neighbor-bounded-head-tail` renderer reuses the same bounded-tail
rule and `censor_blocks` path, and adds a mirror-image bounded head. It requires
`--head-ms 80 --tail-ms 80` and an explicit `--guard-ms` (there is no guard
default); `--max-extra-ms` remains the tail cap X, default 60, and the new
`--max-head-extra-ms` is the head cap Z, default 60. For target start `ts`, end
`te`, previous end `pe`, next start `ns`, and guard `g`, the head is `80 + Z`
for the first word; otherwise, a timed valid immediate predecessor with
`pe < ts` gives `max(0, min(80 + Z, ts − g − pe))`. An untimed, invalid,
touching, or overlapping immediate predecessor gives 80 ms; it is never skipped.
The tail is unchanged: the last word gets `80 + X`; otherwise a timed valid
immediate successor with `ns > te` gives `max(0, min(80 + X, ns − g − te))`,
and an untimed, invalid, touching, or overlapping successor gets 80 ms.
The target interval is never shortened. Clip-edge clamping remains the
production renderer's behavior, and the fade remains 8 ms cosine through
`censor_blocks`.

Its `cut_renderer` metadata records the renderer name, `before_ms` 80,
`max_extra_ms`, `max_head_extra_ms`, `guard_ms`, fade/curve/block settings,
`rule` (`bounded-head-tail v1`), and `pcm_module_sha256`. Each item keeps the
existing `tail_ms`, `tail_class`, and `tail_clamped` fields and adds `head_ms`
and `head_class` (`head-first-word`, `head-bounded-shortened`,
`head-bounded-baseline-range`, `head-bounded-extended`,
`head-previous-untimed`, or `head-previous-invalid`). Loads validate the head
class against its applied value, just as for the tail. Replay to this renderer
is permitted from production or `neighbor-bounded-tail`, with identical target
intervals; other renderer transitions remain refused. `verify-renders` verifies
both applied margins and the complete rendered WAV bytes.

This arm is research-only, changes no default or production behavior, and has
produced no evidence.

A replay (`--paired-with`) must use the same renderer, including the recorded
`pcm_module_sha256`, as its predecessor; a mismatch is refused at `prepare`. A
held-out summary of a replay also checks that the recorded predecessor carries
the same renderer. Aggregates add `markers.cut_renderer` only for production
items; legacy aggregates carry no marker and keep their existing fields.

Renderer equality is enforced only along a `--paired-with` replay chain.
Independently prepared runs are not compared by the interface or by `summarize`:
two separate `prepare` runs, including one legacy and one production run, can
both be loaded and judged, and the interface has no renderer check. This is a
documented boundary, not an enforced one. Single-run #104 sessions do not mix
renderers, and no interface behaviour changes with this renderer.

To re-render a prepared set from its local originals and recorded parameters:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\listen_cuts.py verify-renders --items-dir <private-root>\pilot\cuts
```

This prints `{"items_verified": N}`. For each item it checks the original's
hash against `original_sha256`, the stored `audio/<item_id>_cut.wav` against
`cut_sha256`, and then re-renders the cut in memory from the original and the
recorded parameters. The re-rendered bytes must equal the stored cut, and its
interval must equal `cut_start`, `cut_end` and `clip_duration`. Any mismatch
fails the run. The re-render writes no file, not even a temporary one, and the
command does not read judgments.

The comparison is of full WAV file bytes, headers included, not only of PCM
samples. The RIFF and `fmt`/`data` headers are written by the runtime's Python
`wave` module. A reproduction therefore depends on a compatible Python and
`wave` implementation as well as the same PCM. A mismatch on another runtime can
occur with identical samples, so it does not by itself show that the audio
differs. The `pcm_module_sha256` digest identifies only the `pcm.py` file; it does
not establish the Python, `wave`, or platform environment.

Memory: rendering and verification buffer whole clips in memory. The legacy
renderer already held the full clip and a `bytearray` copy of it; the change adds
a complete cut WAV built in a `BytesIO` and returned as bytes, so every
renderer now also holds that WAV copy. Verification holds the original, the
stored cut and the re-rendered WAV together, per item. The production path adds
further copies: the block slices, the joined `censor_blocks` output, and the
`BytesIO.getvalue()` copy. Block-sized processing applies per block inside
`censor_blocks`, not per call; each call still holds the whole clip. `prepare`
also holds the original and decoded bytes of every selected clip in
`audio_by_clip` before rendering, so its memory grows with the selected clip set.
Verification processes one item at a time. No peak has been measured, and no
memory bound is implied.

Limits: the production path is covered only by synthetic tests. It has not been
validated on real audio, and it is not held-out evidence. Using it for
qualification requires the frozen criteria and maintainer authorization. It
measures cut usability for one target at a time, not boundary accuracy.
`pcm_module_sha256` identifies the `pcm.py` file used; it does not establish the
Python, `wave`, or platform environment. Verification uses the local original
audio and does not establish that the original is the authorized source.

New `items.json` uses schema 2 and includes `dataset_id`, `hypotheses_id`, `run_metadata_id` (SHA-256 fingerprints, the last null if absent), and per-target `sequence_id`, `original_sha256` and `cut_sha256` content fingerprints. The historical schema 1 fields are `run_id` (a generated
run identifier), `mode` (`asr` or `reference-aligned`), `head_ms` and `tail_ms`
(integer cut margins in milliseconds), `seed` (integer sampling seed),
`min_letters` (integer target-selection threshold), `english_annotations`
(boolean, written as `true`), and `items` (a list). Each item has `item_id`
(generated ID), `clip_id` (source manifest clip ID), `word_index` (integer
index in the hypothesis word list), `word` (target text), `start` and `end`
(target times in seconds), `cut_start` and `cut_end` (actual silenced interval
in seconds after margins are applied), and `clip_duration` (audio duration in
seconds).

Each item has audio files `audio/<item_id>_cut.wav` and
`audio/<item_id>_orig.wav`. The local interface shows the original waveform only, not predicted or actual cut intervals, and conceals model identities. Silence itself is inherently audible. Do not inspect underlying private run mappings while judging.

For example, one complete synthetic `items.json` item and its top-level
container could be:

```json
{
  "schema": 1,
  "run_id": "synthetic-run-001",
  "mode": "asr",
  "head_ms": 0,
  "tail_ms": 0,
  "seed": 7,
  "min_letters": 3,
  "english_annotations": true,
  "items": [
    {
      "item_id": "i0001",
      "clip_id": "c0001",
      "word_index": 0,
      "word": "quux",
      "start": 0.5,
      "end": 0.9,
      "cut_start": 0.5,
      "cut_end": 0.9,
      "clip_duration": 2.0
    }
  ]
}
```

Historical schema 1 judgments may reside at `<items-dir>/judgments/<item_id>.json`. Required fields are
`schema` (integer `1`), `item_id` (must name an item and match the filename),
`residue` (`none`, `start`, `end`, `both`, or `most`), `neighbor_damage`
(`no`, `before`, `after`, or `both`), `note` (string of at most 300 characters),
and `judged_at` (string; no timestamp format is enforced). `run_id` is optional;
if present it may be null or must equal the `run_id` in `items.json`. Schema 2 requires a matching nonempty run ID, `status` (`draft` or `complete`), allows `unknown` independently for each answer and null in drafts. `human_boundary` is null or an ordered finite start/end pair within the clip, not model-derived.

Example synthetic judgment:

```json
{
  "schema": 1,
  "item_id": "i0001",
  "residue": "none",
  "neighbor_damage": "no",
  "note": "",
  "judged_at": "synthetic-time",
  "run_id": "synthetic-run-001"
}
```

Held-out summaries require current prepared-item identities and run-bound schema 2 judgments. Supply `--manifest`, `--hypotheses`, and `--annotations` to revalidate all preparation inputs at consumption; repeat `--paired-hypotheses` in the original argument order when applicable. Aggregate output files must be disjoint from input and judgment directories. Invalid JSON, invalid fields, unknown or duplicate item IDs, filename/ID
mismatches, or a nonmatching `run_id` make `summarize` fail closed; it does not
skip the bad judgment. A historical schema 1 judgment may omit `run_id`, but any stale value fails the run. Drafts are unjudged and counted separately as `n_drafts`; unrelated files that
do not end in `.json` are not read. Prepare reference-aligned items similarly,
using that run's hypotheses and output directory. Summarize:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\listen_cuts.py summarize --items-dir <private-root>\pilot\asr\cuts --label pilot --protocol-revision <revision> --out <private-root>\pilot\asr\cut-aggregate.json
```

Summaries report rates by target and clip-duration bucket with explicit denominators, uncertainty counts and small-denominator flags. Clean-cut uses completed judgments with both answers known; residue and damage use their own known-answer denominators. Empty denominators are null. Optional boundary counts are supplementary only; no private words, IDs, timings or paths are published. Listening measures cut usability, not boundary accuracy.
`markers.paired_selection_conditions_sample` is `true`, `false`, or `null`; `null` means unknown rather than false, and pilot values come from recorded, unverified provenance. See the [usage guide](interface-usage.md#existing-harness-interoperability).
`--head-ms` and `--tail-ms` are plain parameters, defaulting to zero; they are
not margin recommendations. Issue #124 owned margin policy until its research ended on 2026-12-22.

## Limits and status

No successful #104 qualification has been established. The comparative recognition, coverage and
listening criteria were frozen on 2026-12-17 in the
[protocol](../../docs/speech-qualification-protocol.md). An earlier 0 ms held-out
listening did not meet the frozen NeMo criteria
([record](../../docs/speech-boundary-research-2026-12.md)); NeMo INT8 is not adopted
(#120 closed not planned 2026-12-19). As of 2026-12-17, NeMo CTC INT8 runner
selection was unverified on real models; its current verification status is tracked
in [#104](https://github.com/heaje/muteinous/issues/104).

**Status as of 2026-12-21:** PRs #195–#199 are merged, so the amendment conditions below ("takes effect on merge", "Upon merge", "Before that merge") are satisfied. The study issue ended on 2026-12-21 as a limited scope outcome, not qualification; see the dated [protocol status](../../docs/speech-qualification-protocol.md) and [closure record](../../docs/speech-boundary-research-2026-12.md#104-limited-study-closure-2026-12-21). The paragraph below is retained as dated history; its statements that #104 remains open and that preconditions must be met before the limited study are historical.

The 2026-12-19 descriptive single-arm amendment takes effect on merge of
[PR #195](https://github.com/heaje/muteinous/pull/195). The sampler has no quotas of
its own; for that study the protocol fixes at least three eligible installed-game roots and
60 selected English speech clips. The earlier planned total of about 140 clips, which
included non-speech and unsupported-language clips, is replaced and does not apply to
the new study. No held-out selection or inference is
authorized until every section 7 precondition is met. Upon merge of the [2026-12-20 amendment](../../docs/speech-qualification-protocol.md#amendment-2026-12-20-pilot-inventory-limit), the descriptive single-arm study may contain pilot clips. Pilot overlap is unmeasured and not ruled out; if a possible overlap is later learned, it is disclosed as a limitation without changing completed data. The maintainer reported that the pilot exclusion inventory is lost, and it is not reconstructed. Before that merge, the frozen and 2026-12-19 pilot-disjointness and inventory rules apply in full. Upon merge of the [2026-12-20 boundary-margin amendment](../../docs/speech-qualification-protocol.md#amendment-2026-12-20-boundary-margin-inventory-limit), the descriptive single-arm study may proceed without the 2026-12 boundary-development and margin-development inventories; overlap with that material is unknown and unmeasured, and the sample is not demonstrably independent of it. Upon that merge, the normalized-transcript comparison is not performed for that material or for the pilot clips, so transcript-level overlap with them is also unknown and unmeasured. The used held-out pool exclusion, including its normalized-transcript check, remains required. Before that merge, those inventory, disjointness and normalized-transcript rules apply in full. #104 remains open. See PR #166 for interface verification and limitations.
