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

## Not integrated or verified

Nothing in the application calls this yet (#102, #122). Phi-4-mini is
provisionally adopted ([decision record](context-model-decision.md)) but not
integrated or qualified. Not verified: any real model or prompt; real detection of the four
unavailability states, integrity verification, or offline reuse (#242; only a
fake here); the 400/200 bounds or sentence splitting (unqualified; abbreviations
can over-split); judge behavior with multiword marks (#108 untested); threshold
and low-confidence boundary values (not chosen); or judge role versus
always-censor (#109).

See the [filtering decisions](architecture/decisions-filtering.md) and
[code organization](architecture/code-organization.md).
