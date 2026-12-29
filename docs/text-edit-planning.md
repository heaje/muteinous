# Native text edit planning

## Entry point

For one segment's exact source-backed text, pass its judged occurrences and
language outcome to `plan_text_edits(segment_key, text, occurrences, language,
enabled=..., style=..., markup=...)`. It returns an immutable
`TextEditPlan` keyed to the segment and containing no source dialogue. Edits
use start-inclusive/end-exclusive Python code-point coordinates in that exact
text. The caller supplies structural markup spans.

Disabled filtering returns `DISABLED`. An unresolved occurrence blocks the
whole segment as `UNRESOLVED`; failed native-text language isolation returns
`NOT_ISOLATED` for the text modality. It does not by itself suppress safely
isolated audio edits for the same mixed-language segment (D55). Required targets are unconditional matches or contextual
censor decisions. Keep decisions do not require edits. Unsupported-language
targets are reported in `language_excluded`; permitted targets are edited.
`UNMASKABLE` blocks the entire segment rather than emitting partial edits.
`COMPLETE` can contain no edits.
`UNMASKABLE` occurs when a required target includes displayed text but the style
cannot mask any of it, such as a one-letter custom word under
first-letter-visible or a punctuation-only custom word. A target wholly inside
markup produces no edit and does not block the segment.

## Styles

ASTERISKS emits one `*` for each masked grapheme cluster, preserving spaces
and punctuation. FIRST_LETTER_VISIBLE leaves the first maskable cluster of
each word visible; whitespace or uncovered text separates words, while
punctuation does not. GRAWLIX cycles through `@#$%&!` and restarts on each
edit run. Markup is never edited. Grapheme handling is a standard-library
approximation of UAX #29 intended to err toward joining; it is not verified to
cover every rule or script and was not tested against Unicode's
`GraphemeBreakTest`. Selected clusters with whitespace, punctuation, or Unicode
C/Z category bases are kept.

## Implementation choices awaiting review

- A maskable “letter” is a grapheme cluster; digits and symbols are masked,
  while punctuation and spaces are kept.
- Required target edges widen outward to grapheme-cluster boundaries.
- First-letter word boundaries follow the whitespace/uncovered-text rule above.
- Grawlix characters are `@#$%&!`.
- Markup spans are supplied by the caller.
- Unresolved and unmaskable required targets block the segment.

## Not integrated or verified

Nothing in the application calls this yet (#102, #122); no reader supplies
native text or markup. Style fidelity is unqualified;
first-letter-visible and grawlix remain rejected by settings. Native-format
constraints (including whether mask characters are safe in a format) are
unverified. Language isolation here covers text targets only; a caller
combining audio and text plans must preserve D55's independent per-modality
behavior, allowing safe edits on one side when isolation fails on the other
while reporting incomplete line coverage.
