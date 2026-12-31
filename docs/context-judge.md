# Context-judge contract

## Entry point

Build segments with `native_text_segment` or `speech_segment`, then call
`classify_occurrences(provider, segments, cancelled)`. The core contracts are
`JudgeProvider`, `ContextJudge`, `JudgeIdentity`, `JudgeRequest`, and the
`Unconditional`, `ModelDecision`, and `Unresolved` outcomes.

## Required-model gate

`classify_occurrences` requires a verified, available, compatible judge before
processing anything, including empty input or input with no contextual
candidates. Missing, declined, corrupt, or incompatible setup raises a blocker;
there is no substitute, fallback, or model-free filtering. Loading may be
deferred to inference. The caller handles D174 language eligibility and removes
excluded occurrences before classification.

## Model adapters and setup

`ManagedJudgeProvider` ([`context_judge.py`](../src/muteinous/infrastructure/inference/context_judge.py)) implements both `JudgeProvider` and the `ContextJudge` it hands out. It takes a `ModelStore` and a `JudgeAdapter`, which is a pinned `ModelManifest`, a `JudgeIdentity` known without loading, and a loader returning a `ContextJudge`. Everything specific to one model (files, prompt, threshold, answer rule and runtime code) is in that model's adapter; [`phi4_mini.py`](../src/muteinous/infrastructure/inference/phi4_mini.py) is the only one. Adding or swapping a model means adding an adapter and giving it to the provider; filtering code does not change. There is no registry or user choice of model, and one model is active per role.

Acquisition uses the existing `ModelStore`: exact-set download approval, pinned size and SHA-256 verification, separate activation approval and offline reuse. Use the [download command](download-command.md) to install and select models. `require_judge` never downloads or activates. For Phi-4-mini the files are `model.onnx`, `model.onnx.data` and `tokenizer.json` (4,924,216,277 bytes).

`require_judge` raises a setup blocker:

| State | When |
| --- | --- |
| `MISSING` | No model is selected for the role, or the selected model's folder is absent. |
| `CORRUPT` | The selection record is unreadable, or the installed files fail verification. |
| `INCOMPATIBLE` | Another model or revision is selected, or a verified model cannot load when inference is needed. |

`DECLINED` cannot be seen on disk: a declined download shows as `MISSING`, and a setup flow (#102, #122) would report `DECLINED` itself. `MemoryError` is not converted. Each availability check re-checks the selection, file list and sizes; content hashes are checked once per `ModelStore` instance. `require_judge` verifies availability without loading. The model loads at the first occurrence that needs inference—not for empty input, unconditional matches, or decisions all supplied by reuse. A verified model that cannot load is reported as `INCOMPATIBLE` only when something needs judging. `release()` waits for inference to finish and drops the loaded judge; callers must keep judging out of speech analysis.

One check on one Windows PC (2026-12-29, pinned Phi-4-mini files, CPU, one synthetic occurrence, two load and release cycles in one process): after `require_judge` and an empty classification the process working set was 0.03 GiB; after judging it was 3.84 GiB; after `release()` it was 0.07 GiB. Committed private memory was 4.15–4.16 GiB while loaded and 0.77 GiB after each release, up from 0.02 GiB before the first load; it did not grow in the second cycle, and what holds it was not investigated. Linux and macOS memory release is not measured.

## Phi-4-mini adapter

- Runtime: plain ONNX Runtime with the CPU execution provider, without ONNX Runtime GenAI. The fixed prompt prefix is run once and reused.
- Identity: prompt `censor-yes-no` version `issue-93-v3-app-1`, answer rule `yes-no-first-token-softmax`, decision threshold 0.15.
- Without neighbouring dialogue or a speaker, the prompt text is the research prompt `issue-93-v3`. Preceding and following dialogue lines are added only when present; that form has not been evaluated.
- `<|` in game text is replaced with `< |` so that it cannot add chat control tokens.
- The maintainer chose a low-confidence limit of 0.5 on 2026-12-29 ([#102](https://github.com/heaje/muteinous/issues/102)): a decision is flagged when the confidence in the chosen answer is below 0.5. Flagging does not change what is censored. It is the default of `phi4_mini_adapter` and has not been qualified.

## Judge input

Each contextual occurrence is sent once. The judge receives its exact
occurrence identity, categories, bounded sentence context, and marked target.
Text marks use the matched target span. Audio marks widen to recognized
space-delimited word boundaries, then exclude surrounding non-letter/number/
mark punctuation. The context is limited to the containing sentence(s) and
bounded to 400 characters unless the mark itself is longer. Speaker is passed
only when trustworthy. Preceding/following dialogue is passed only when the
caller has reliably established the relationship, truncated to 200 characters;
the core never infers relationships from order.

## Decision and outcomes

The judge returns probability `p` that the marked unit should be censored.
`censor` is `p >= decision_threshold`. Confidence is the probability assigned
to that chosen answer (`p` for censor, `1-p` for keep); it can be below 0.5 when
the threshold differs from 0.5. Alignment quality does not affect confidence.
`low_confidence_below` determines whether the valid best guess is flagged; it
does not turn the decision into an unresolved result.

- `Unconditional`: deterministic censor; never sent to the judge.
- `ModelDecision`: valid censor/keep decision with confidence and flag; see the [contextual override guide](contextual-overrides.md) for the separate user-choice contract.
- `Unresolved`: failed/unavailable inference or invalid probability; contains
  no censor value and blocks preparation of that occurrence.

Consumers require an edit for `Unconditional` or `ModelDecision(censor=True)`,
none for a keep decision, and block preparation for `Unresolved`. Only
`ModelDecision` is overridable under #98; see the [contextual override guide](contextual-overrides.md).

## Filtering-input signature

The filtering-input signature is implemented in
[`results.py`](../src/muteinous/core/filtering/results.py). It includes every
`JudgeIdentity` field (including `low_confidence_below`), `JUDGE_INPUT_IDENTITY`,
`MATCH_RULES_IDENTITY`, catalog ID/version/content hash, and the effective
policy fingerprint. The matching-rule identity is bumped when matching code can
change occurrences, targets, or classifications for the same inputs. The
[filtering result bundle guide](filtering-results.md) describes the full
signature, exclusions, and reuse contract.

`classify_occurrences` accepts an optional `reuse` callback for matching saved model decisions; the required-judge gate and cancellation checks still apply.

One run of the diagnostic command on one Windows PC (2026-12-29, five synthetic voice clips, pinned speech and judge files, CPU): the recognizer and aligner objects were already gone when the judge loader was called, and process private memory was 1.93 GB with the speech models built, 0.86 GB just before the judge loaded and 4.50 GB just after. A throwaway observer outside the repository took these readings. They do not qualify any decision or any other PC.

## Not integrated or verified

The [developer diagnostic command](diagnostic-command.md) uses the [workflow service](workflow-service.md) for judge work (#102); the desktop application and a setup flow do not exist (#102, #122). The maintainer decided speech models must be released before the judge loads, and the judge must not load during speech analysis, on every PC ([#110 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-do-not-hold-speech-and-judge-models-together-110)). The workflow service collects the speech pipeline before loading the judge and releases the judge at the end of every judge job. Phi-4-mini is provisionally adopted ([decision record](context-model-decision.md)); its adapter has been run on one Windows PC ([runtime qualification](context-model-decision.md#runtime-qualification-242)), which does not qualify its decisions. State mapping, integrity failure and offline reuse are tested with controlled inference; the four states were not provoked with the real model. Not verified: the 400/200 bounds or sentence splitting (unqualified; abbreviations can over-split); the prompt with speaker or neighbouring dialogue against real data; judge behaviour with multiword marks (#108 untested); the low-confidence limit 0.5 is not qualified; whether 0.15 suits real game text; judge role versus always-censor (#109); physical 8 GB PC memory pressure, cold-disk loads, slow CPU or Linux/macOS (#110; see [combined speech and judge memory evidence](context-judge-memory.md)).

See the [filtering decisions](architecture/decisions-filtering.md) and
[code organization](architecture/code-organization.md).
