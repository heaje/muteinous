# Workflow service

[`src/muteinous/workflow`](../src/muteinous/workflow) is the application
composition used by the diagnostic CLI and intended for the desktop application
later. It owns session settings, saved-result access and queued work. Pure policy
and evaluation remain in `core`.

Scanning, speech analysis, archive-key checks, and previews use the shared
read-only verified-original view after Apply; see
[installation and restore](installation.md#scanning-and-preview-after-apply).

`WorkflowService.open(folder)` creates a `GameSession` for a selected
installation. `scan`, `review`, `judge` and `set_choices` are serialized per
service. Settings are re-read by `scan`, `review` and `judge`; the effective
settings include global settings and per-game settings keyed by
`session.content_id`. Speech models are collected before the judge loads, and
speech models and the judge are never held together.
A session exposes these operations:

- `scan(...)` is the only operation that scans, and it is always explicitly
  requested. It verifies source content through the scan and speech jobs,
  reuses eligible saved results, and publishes available results. An archive
  key is requested only through the optional `request_key` callback.
- `review(...)` builds a read-only view from saved results. It does not scan,
  read source files, infer, require installed models, or write anything. It
  returns `None` when no usable saved results exist. It reports unreadable or
  out-of-date results as problems. Saved scan results and the scan inside the
  speech bundle are trusted only when their reader revision matches; only
  current speech assessments are used. It recalculates filtering from saved
  evidence and current settings, lists contextual words still needing the judge
  in `pending`, and compares with recorded required edits without writing. A
  word, preset or region change leaves contextual words pending; audio-only
  setting changes reuse decisions.
- `judge(...)` explicitly runs the context judge over saved scan and speech
  evidence and publishes judge decisions only. It never writes a required-edit
  record.
- `set_choices(review, choices)` applies contextual choices to a review without
  inference. It keeps the reviewed configuration and requires durable saved
  results; an outdated review is refused.
- `originals(review, scratch_root)` opens verified original audio for preview
  consumers.

Operations report typed progress and result events to an observer, including
job progress, scan/speech completion, judge availability, applied choices and
problems. Scan, judge and queued work accept cooperative cancellation; a
completed cancellation raises `WorkflowCancelled`.

Durable saved results are supported only when the app root is on a local fixed
NTFS drive on Windows. On other systems the service can run without durable
results.

## Prepare step

`GameSession.prepare(review, exclude=..., cancelled=...)` turns a reviewed scope
into staged censored WAV files and an install plan. It does not install
anything; the plan is applied with `Installer.apply`.

- Scope: `scope_of(review, exclude)` lists the lines that would change, the
  lines that block, and warnings. A line blocks when it has not been analyzed,
  is unaligned or undecided, or would change and is not a loose, uncompressed
  PCM WAV. Any blocking line refuses preparation (`LINES_BLOCKED`) until it is
  resolved or left out.
  Language that is unverified, or that language rules leave out, is a warning
  and does not block.
- Leaving lines out: pass their segment IDs as `exclude` before preparing. An
  excluded line is not written or planned, and its file is not changed.
- Refusals: expected conditions return a `PrepareRefusal` with a typed
  `RefusalKind`, not an exception. These include a stale review (`STALE`), a
  game that changed (`GAME_CHANGED`), an installation that must be restored
  first (`RESTORE_FIRST`), not enough free space (`NOT_ENOUGH_SPACE`), and a line
  that could not be written (`LINE_FAILED`, with the line and a `LineFailure`
  cause). Nothing is staged until the review has been checked against the
  current settings, scan and game. Preparation never changes the game files; if
  a line fails, the staged work is removed. Cancellation raises
  `WorkflowCancelled`.
- Staged files: a successful call returns a `PreparedInstall`. Its staged files
  live under the application data folder until it is closed (`close()` or a
  `with` block). Abandoned staging is removed by the next preparation.
- Before Apply: call `session.check_prepared(prepared)` immediately before
  `Installer.apply`. An empty tuple means the plan is still current; otherwise it
  returns the stale reasons or a `PrepareRefusal`. `check_prepared` compares game
  files by size and modification time; `Installer.apply` additionally verifies
  the content of every file the plan replaces.

Limits: only loose, uncompressed PCM WAV files and silence censorship are
prepared. There is no command or user interface for this step yet.
