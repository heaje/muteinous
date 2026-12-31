# Preview, annotations and review actions — implementation and verification coverage

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

[Coverage rules](decision-coverage.md#updating-this-tracker) · [Canonical decisions](decisions-review.md) · [Shared evidence](decision-coverage-evidence.md)

## D146

[Canonical definition](decisions-review.md#d146--preview-actual-scanned-game-dialogue-with-suggested-and-user-selected-censored-examples)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D146 | Initial | In progress | [#250](https://github.com/heaje/muteinous/issues/250); [PR #420](https://github.com/heaje/muteinous/pull/420); [#479](https://github.com/heaje/muteinous/issues/479) | D182 specifies bounded suggestions, independent complete previews, and original-only incomplete occurrences. The pure core preview service and synthetic tests are in [preview.py](../../src/muteinous/core/preview.py) and [test_preview.py](../../tests/unit/core/test_preview.py). No application caller, runnable demonstration (#102), UI, real provider or source-byte verification, real audio/listening, model, game data or native text reader; synthetic only. 2026-12-30 reconciliation: since [PR #420] the developer diagnostic command calls this preview service and, with `--previews`, writes up to five original/censored pairs and up to five original-only sounds; this supersedes "no application caller, runnable demonstration" above. User selection of examples, a UI, real game data and listening remain unimplemented or unverified. 2026-12-30 (#479): [desktop UI design amendment](decisions-amendments-december.md#amendment-2026-12-30-desktop-ui-design-479) settles the Close calls step and optional all-found-lines list presentation; documentation only, not implemented or verified. |

## D147

[Canonical definition](decisions-review.md#d147--permit-user-confirmed-source-bound-manual-audio-censor-ranges-for-missed-speech)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D147 | Later (D159) | Deferred (D159) | — | — |

## D148

[Canonical definition](decisions-review.md#d148--support-explicit-local-exportimport-of-censorship-preferences-and-source-valid-review-decisions)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D148 | Later (D159) | Deferred (D159) | — | — |

## D149

[Canonical definition](decisions-review.md#d149--preview-imports-and-replace-matching-valid-local-choices-only-after-confirmation)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D149 | Later (D159) | Deferred (D159) | — | — |

## D150

[Canonical definition](decisions-review.md#d150--preserve-bounded-pre-import-state-and-provide-explicit-safely-revalidated-undo)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D150 | Later (D159) | Deferred (D159) | — | — |

## D151

[Canonical definition](decisions-review.md#d151--retain-one-durable-most-recent-import-undo-snapshot-with-replacement-warning)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D151 | Later (D159) | Deferred (D159) | — | — |

## D152

[Canonical definition](decisions-review.md#d152--keep-source-bound-user-transcript-corrections-as-separate-review-annotations)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D152 | Later (D159) | Deferred (D159) | — | — |

## D153

[Canonical definition](decisions-review.md#d153--flag-possible-censorship-matches-from-user-corrected-transcripts-for-review)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D153 | Later (D159) | Deferred (D159) | — | — |

## D154

[Canonical definition](decisions-review.md#d154--include-source-bound-user-corrected-transcript-annotations-in-explicit-local-exportsimports)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D154 | Later (D159) | Deferred (D159) | — | — |

## D155

[Canonical definition](decisions-review.md#d155--preserve-transcript-corrections-pending-reconfirmation-after-materially-changed-reanalysis)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D155 | Later (D159) | Deferred (D159) | — | — |

## D156

[Canonical definition](decisions-review.md#d156--support-bounded-current-session-undo-for-ordinary-review-actions)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D156 | Later (D159) | Deferred (D159) | — | — |

## D157

[Canonical definition](decisions-review.md#d157--permit-explicit-validated-bulk-changes-to-ordinary-per-occurrence-review-decisions)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D157 | Later (D159) | Deferred (D159) | — | — |

## D158

[Canonical definition](decisions-review.md#d158--support-bounded-current-session-undo-and-redo-of-validated-review-actions)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D158 | Later (D159) | Deferred (D159) | — | — |

