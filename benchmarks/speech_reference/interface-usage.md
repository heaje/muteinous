# Local speech-reference interface (#162)

See [the approved design](../../docs/speech-reference-interface.md) and
[qualification protocol](../../docs/speech-qualification-protocol.md).
This is research tooling, not the production app. No private data access,
model execution, acquisition or held-out run is authorized by this guide.

## Configure and launch

Use the repository's existing locked interpreter. Create a private JSON
configuration outside the repository using absolute paths, for example:

```json
{
  "schema": 1,
  "sessions": [
    {"kind": "annotation", "dataset": "C:/private-evaluation/sample"},
    {"kind": "listening", "seed": 19,
     "runs": ["C:/private-evaluation/cuts-a", "C:/private-evaluation/cuts-b"]}
  ]
}
```

The annotation dataset must contain `manifest.json` and `clips/`. Each listening
run must contain `items.json` and `audio/`. Configure only separately authorized,
already prepared inputs. Annotation-only and single-run listening configurations
are supported. Different modes use separate listening sessions.

For an independent human boundary study, configure a separate `boundary-study`
session pointing at the standard sample dataset (the directory containing
`manifest.json` and `clips/`), for example:

```json
{"kind":"boundary-study","dataset":"C:/private-evaluation/sample"}
```

Use a required dedicated state root disjoint from the dataset and from every
other interface state root. This mode presents only original audio and the
waveform; it does not read annotation or listening records. Its versioned
`boundary-study/<clip_id>.json` records are isolated from annotations, judgments,
the scorer, and listening summaries. Completed records contain one human-selected
target and independently entered left/right neighbors with optional boundaries;
neighbors may instead be explicitly absent or uncertain. Skipped records require
a reason. Do not point this mode at real private data without separate
authorization.

To prepare paired listening runs, first prepare cuts using the harness README; add repeated `--paired-hypotheses` paths for the other candidate runs to restrict initial selection to the intersection of equivalent sequences with valid target intervals. This restriction conditions the sample: selected clips are those on which all compared runs produced the same normalized full word sequence, so paired results do not represent the unrestricted clip population.
Prepare the second run using its own hypotheses, same dataset/mode and
minimum-letter setting, and `--paired-with C:/private-evaluation/cuts-a`.
Preparation refuses if selected occurrences are unavailable, original audio differs, or normalized sequences/targets differ. This conservative rule may refuse a comparison when
recognition differs; resolve target-equivalence under #104/#120 before making
paired claims. The minimum is three letters in either mode; digits and
punctuation do not count. #124 owned margin policy until its research ended on 2026-12-22. Paired runs can have different
`--head-ms` and `--tail-ms` values; each run records its margins in its
`items.json`, and differing margins alter the cuts, so compare and record them
when interpreting paired results.

From the repository root in PowerShell:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\interface.py --config C:/private-evaluation/interface.json --state C:/private-evaluation/ui-state --port 8765
```

On Linux/macOS use `.venv/bin/python benchmarks/speech_reference/interface.py`
with equivalent absolute paths. Open the printed loopback URL in the desktop
browser on the same machine. Stop the server with Ctrl+C. State must be a
dedicated directory disjoint from all configured inputs and source roots, and
outside the repository. The configuration and queue are fixed for
reproducibility; use a new state root to change sessions or inputs. Keep old
state and original files. No model acquisition, external resources or telemetry.

### Optional preview origin

The server always binds `127.0.0.1`. It accepts `localhost`, `127.0.0.1`, and
`openchamber-preview.localhost` Host and Origin values by default, at any valid
port. The optional `--allow-origin` argument is retained for compatibility but
is no longer needed:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\interface.py --config C:/private-evaluation/interface.json --state C:/private-evaluation/ui-state --port 8765 --allow-origin http://openchamber-preview.localhost:49790
```

When supplied, its value is still validated as exactly `localhost`,
`127.0.0.1`, or `openchamber-preview.localhost` with an explicit valid port,
and nothing else (no path, query, fragment, userinfo, wildcard or uppercase).
HTTP's default port 80 is accepted when omitted in Host and Origin headers.
Other Host or Origin hostnames (including deceptive suffixes) are refused.
Host and Origin headers may each use an approved loopback hostname, so a relay
that rewrites either one still works; POST saves still require an allowed Origin.
Cross-site and same-site requests are allowed only for GET/HEAD top-level
document navigations to `/`. Cross-site and same-site requests are refused for
fetches, subresources, iframes, and POSTs. Same-origin POST saves with an allowed
Origin remain accepted.

## Assisted diagnostic mode

This opt-in session kind consumes already-produced local ASR hypotheses; server
startup never runs a model. It requires matching `hypotheses.jsonl` and
`run.json` files whose dataset fingerprint and hypothesis digest match. Keep
this mode in its own configuration and dedicated state directory:

```json
{
  "schema": 1,
  "sessions": [{
    "kind": "assisted-diagnostic",
    "dataset": "C:/private-study/dataset",
    "hypotheses": "C:/private-study/asr/hypotheses.jsonl",
    "run_metadata": "C:/private-study/asr/run.json"
  }]
}
```

The UI identifies suggested starting positions as visible, the aligner identity
as concealed, and final marks as the reviewer's decision. Reviewers may replace
all words and boundaries. Proposals and human corrections are stored
separately; model identity and proposal digests stay private and are not shown
to reviewers. This mode does not
alter model-free annotation or the model-blind listening queue. The interface
does not decide whether these records satisfy any qualification gate; the frozen
protocol and any separate methodological decision govern that use.

## Annotate and listen

Use the dashboard to resume a session, filter by status or uncertainty, or
open an individual item. In annotation, listen, classify, type applicable
English speech naturally, and click words to mark uncertainty/filler flags and
alternatives independently. If a transcript edit makes a prior word identity
ambiguous, its annotations are cleared with a warning; review affected words.

For listening, choose original or censored at the same position or play both
sequentially. The target is visible; the original waveform can be zoomed,
panned, clicked to seek, or dragged to select and replay/loop a region. Optional
human boundary controls are hidden initially, and never required. Use selection
to establish marks, drag to adjust, replay, reset or remove them. Never inspect
private model mapping or aggregate performance while judging.

## Save, resume and recover

Wait for **Saved locally** before closing a tab. Autosave is a draft, not
completion; **Save draft and skip** stays a draft. To correct a completed item,
click **Edit completed item**: this durably invalidates the earlier complete
result before editing. Complete the corrected item again when ready.
While restoring is blocked for a completed item, a recovery copy whose values differ from the saved item is retained; restoring it requires an explicit **Edit completed item** first, which durably reopens the item as a draft.

Pending changes trigger a browser close warning when supported. Until the server
acknowledges the draft, each page load keeps its unsaved answers in a
browser-profile-local recovery copy, keyed to the state, session and item plus a
fresh key for that page load. The copy records the saved revision it was made
from. Reopen the same origin (including port) and choose the item to list its
copies from every page load for that item. Each copy can be copied, restored as a
draft, or discarded. Copies are not removed automatically, except that a page
load's own copy is removed once its values are saved to the server, and is hidden
while it matches the loaded item. Restoring publishes the copy through the server
and removes it only after the server accepts it. Discarding asks for confirmation;
the confirmation warns that another open tab or window may have written the copy.
A stale revision never silently overwrites newer work, and invalid answers are
refused before replacing the saved answers in the workspace. An unreadable copy
can be discarded with **Discard unreadable copy**.

Recovery copies are stored in this browser profile’s local storage for this origin.
Explicitly restoring one sends its values to the server for validation and saving. Browser storage can be unavailable or
cleared, and the server is authoritative for saved answers. Use a trusted private
profile.

Failed saves block navigation; retry, copy the unsaved draft privately or
explicitly reload saved answers. One server per state root is enforced; tabs
use revision checks. Item, waveform, audio and write requests are also bound to a persistent opaque state identity so an old tab cannot address a different state directory after restart. Do not edit files externally while the server is running.
Back up private state and inputs locally when stopped.

Readers of recognized interface-managed annotations and judgments use the
state root's same `.writer.lock` as the interface. Standalone historical
directories remain readable without lock creation; they are not coordinated
with external writers that do not use the interface lock. Replay `prepare` (with
`--annotations` and `--paired-with`) and held-out `summarize` of a replayed
sample also lock the managed annotation roots of the predecessor and its recorded
replay ancestors; standalone ancestor directories are not locked.

## Existing harness interoperability

For the first configured annotation session, pass
`--annotations C:/private-evaluation/ui-state/session-1/annotations`
to the scorer; the runner requires `--annotations` only for reference-aligned
mode. Historical schema 1 records remain readable by
the scorer/runner and old schema 1 judgments by the summarizer for pilot use.
New annotations and hypotheses bind their clip identity to the canonical
manifest fingerprint and the manifest audio hash. The runner refuses mismatched
audio before inference, binds reference-aligned outputs to the exact annotation
record, and binds run metadata to its hypothesis file. A held-out scorer run
requires these bindings and the matching `--run-json`; held-out listening
summaries require preparation from verified bound evidence. Unbound historical
inputs remain pilot-only, and conflicting bindings are refused even for pilot
use. Keep the canonical private manifest and run metadata with each run; a
corrected reference annotation requires regenerated reference-aligned evidence. They are
not automatically imported or overwritten by a new interface session.
Held-out summaries require current `--manifest`, `--hypotheses`, and
`--annotations` inputs; repeat `--paired-hypotheses` in original argument
order where applicable. Runner stage timings are `null` for stages that did not
complete, and scorer resource medians skip them; see the
[harness README](README.md#3-run-hypotheses-only-when-authorized).
Single-run legacy listening requires a complete valid manifest satisfying the minimum letters; mixed runs and held-out summaries require schema 2 identity and paired targets where applicable. Current copied audio is checked against content fingerprints on access. Historical schema 1 pilot summary remains supported; held-out summaries also require run-bound schema 2 judgments. No historical records are rewritten.

The second configured session routes judgments by original run order.
Summarize each separately, for example:

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\listen_cuts.py summarize --items-dir C:/private-evaluation/cuts-a --judgments-dir C:/private-evaluation/ui-state/session-2/run-1/judgments --label pilot --protocol-revision <revision> --out C:/private-evaluation/aggregate-a.json
```

Repeat for cuts-b/run-2. Aggregate output files must be outside the input and judgment directories and distinct from one another. Do not publish private mappings, words, timing marks,
paths or per-item results. Unknown responses are counted explicitly, and
drafts are excluded from each metric. Optional human marks are selective
diagnostic evidence, not millisecond accuracy qualification.

The summary `markers.paired_selection_conditions_sample` field records whether a
prepared sample was restricted to clips with the same normalized full word
sequence across compared runs. `true` means recorded counterpart conditioning,
or conditioning inherited through a recorded replay chain. `false` means the
recorded selection and replay chain record no conditioning. `null` means
unknown, not false: older or malformed pilot provenance may lack the recorded
fields needed to determine the value, so do not read it as an unrestricted sample. Pilot summaries report
recorded, unverified provenance; held-out summaries require the lineage fields
and validate the full replay ancestry, with original samples carrying null
lineage.

## Technical verification

`task speech-reference-check` exercises private-data-free contract tests. It
runs locally only; CI does not run it. The browser verifier is also manual, not
a CI check. It requires installed Node 22+, a Chromium-family browser,
and an installed local speech generator (Windows System.Speech or eSpeak):

```powershell
.venv\Scripts\python.exe benchmarks\speech_reference\verify_browser.py --browser 'C:/Program Files/Google/Chrome/Application/chrome.exe'
```

Repeat `--browser` for each available browser. The verifier generates speech
in a temporary directory and uses synthetic edit times to check interaction
and real media-clock progress. This is not a practice mode, a cut-quality test or a human-audible fidelity test. A separate deterministic tone measures output frequency at 1x and 2x speed; that check does not establish perceptual speech fidelity. It does
not download anything. PR #166 records actual execution and limitations;
maintainer acceptance remains separate.
