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

Saved results require the supported local app-root volume described in the
[storage foundation](storage-foundation.md#filesystem-and-concurrency-limits).
If the volume is refused, the service can run without saving results.

## Prepare step

`GameSession.prepare(review, exclude=..., cancelled=...)` turns a reviewed scope
into staged censored loose PCM/ADPCM WAV, loose Ogg Vorbis or Ogg Opus, loose
MP3, inline Ogg Vorbis in uncompressed UE3 packages or UE4 `.pak` files,
supported direct audio entries in ZIP and VPK archives, Ogg Vorbis included,
eligible Ogg Opus entries in
P3A archives, or already-uncompressed 16-bit PCM Wwise media, and an install
plan. See [ZIP writing](zip-reading.md#writing-censored-audio-back),
[VPK writing](vpk-reading.md#writing-censored-audio-back), and
[Wwise writing](wwise-reading.md#writing-censored-audio-back).
Vorbis writing also supports inline sounds in uncompressed UE3 packages and
loose `.ogg` entries or cooked inline-Ogg `SoundWave` files in UE4 `.pak`.
Eligible HCA sounds in SEAD banks are also writable, loose or in Unreal paks.
Other `.pak` audio, IoStore, and P3A Vorbis entries remain unsupported.
Every plan is marked experimental because game loading is unproven. The
developer install command applies it only after its explicit confirmations and
final freshness check.

- Scope: `GameSession.scope(review, exclude)` exposes the lines that would
  change, lines that block, and warnings from `scope_of`. An unreadable game
  folder is reported as `FOLDER_UNREADABLE` with paths; scanning again cannot
  fix it. A line blocks when it has not been analyzed,
  is unaligned or undecided, or would change and is not a supported loose
  encoding, supported UE3/UE4 Vorbis sound, eligible SEAD HCA sound, supported direct ZIP/VPK audio entry,
  eligible P3A Ogg Opus entry, or supported Wwise PCM. P3A bank sounds and other
  encodings are refused. P3A
  entries use the added mod archive when its recognized route is usable;
  otherwise a safe archive rewrite is attempted. P3A route and conflict rules
  are described in the [P3A writing guide](p3a-reading.md#writing-censored-sounds).
  VPK entries use a
  shared `custom/*` route first, otherwise a clean earlier plain-folder route,
  and rewrite the VPK when neither loose-file route is available.
  Unclear VPK load order or a possible competing mod source blocks preparation.
  Wwise lines can be blocked as `other-copy` or `unchecked-copies`; see the
  [Wwise writing guide](wwise-reading.md#writing-censored-audio-back).
  UE3 lines are blocked if their package is compressed, an identical sound copy
  cannot be changed with it, or any Unreal package in the folder is unreadable
  or may contain audio the app cannot read. That last condition can make every
  UE3 line in a game unwritable; the refusal reason is shown.
  UE4 pak lines are blocked for signed paks, encrypted entries, and encrypted
  indexes except for SEAD when the user supplies the key; identical copies that
  cannot all be changed, another pak's different version of a file
  (including delete records), any unreadable pak or possibly-audio entry, and
  IoStore containers. Any of these folder-wide conditions can make every pak
  line unwritable; the refusal reason is shown.
  Any blocking line refuses preparation
  (`LINES_BLOCKED`) until it is resolved or left out.
  Language that is unverified, or that language rules leave out, is a warning
  and does not block.
- Leaving lines out: pass their segment IDs as `exclude` before preparing. An
  excluded line is not written or planned, and its file is not changed.
- Refusals: expected conditions return a `PrepareRefusal` with a typed
  `RefusalKind`, not an exception. These include a stale review (`STALE`), a
  game that changed (`GAME_CHANGED`), an installation that must be restored
  first (`RESTORE_FIRST`), not enough free space (`NOT_ENOUGH_SPACE`), and a line
  that could not be written (`LINE_FAILED`, with the line and a `LineFailure`
  cause). P3A conflicts are checked again immediately before apply. Nothing is
  staged until the review has been checked against the
  current settings, scan and game. Preparation never changes the game files; if
  a line fails, the staged work is removed. Cancellation raises
  `WorkflowCancelled`.
- Staged files: a successful call returns a `PreparedInstall`. Its staged files
  live under the application data folder until it is closed (`close()` or a
  `with` block). Abandoned staging is removed by the next preparation.
- P3A changes: the recognized mod route remains first choice and packs changed
  entries into a staged `mods/muteinous.p3a` (version 1200, stored entries).
  When no usable route exists, a safe rewrite of the source archive is staged
  instead. One plan may include both kinds of change. The shared installer
  saves originals before replacing them; Restore returns rewritten archives and
  removes added files and any `mods` folder created by Muteinous. See the
  [P3A writing guide](p3a-reading.md#writing-censored-sounds).
- VPK changes: a detected custom-file route adds censored files under
  `custom/muteinous/`; absent that route, a clean earlier plain-folder route
  adds files directly under that folder. Otherwise affected archives and
  required numbered volumes are rewritten. Each staged VPK is checked before install. For any
  multi-file installation, all files are prepared and checked before
  installation starts. A failure partway through installation leaves it
  marked incomplete; Restore returns every file, with no automatic rollback.
- Recorded scope: the applied version-2 manifest records excluded line IDs,
  scanned/changed counts, excluded matching and blocked counts, language
  coverage counts, and unreadable-file counts. It stores no words or dialogue;
  `partial` is derived.
- Outdated installation: `session.installed_outdated(status)` compares the
  installed manifest with saved evidence/settings and takes one read-only game
  folder survey to find changed files that could hold speech. Its frozen result
  contains stale reasons, changed paths and unknown reasons; `current` is true
  only when all are empty. It never rescans or infers. Metadata comparison
  cannot detect changes preserving size and time; links/junctions are skipped;
  other files such as text/configuration are not checked; it cannot establish
  whether the game loads censored files. New or changed audio files are always
  reported. Other containers are ignored only when they are 64 MiB or smaller,
  neither volume-based nor name-referencing, and list no sound; other new or
  changed containers are conservatively reported even if they contain no speech.
  Touching an identical file is reported. Other files are ignored only when no
  supported format recognizes them. Nothing marks installed content
  automatically. `scope` (and therefore plan), `prepare`, `check_prepared`, and
  `compare_current` also refuse with `GAME_CHANGED` when the shared speech-file
  comparison finds added, changed, or removed speech-capable files since the
  saved scan. A missing file record requires a rescan. Saves, logs, settings,
  soundless containers, and files owned by an active Muteinous installation are
  ignored. Restore returns managed files to ordinary game-file status and can
  change file times, so rescan after restore. Tests are synthetic only.
- Before Apply: call `session.check_prepared(prepared)` immediately before
  `Installer.apply`. An empty tuple means the plan is still current; otherwise it
  returns the stale reasons or a `PrepareRefusal`. The check uses one folder
  survey and the same speech-file rules as verify, comparing size and
  modification time; `Installer.apply` additionally verifies the content of
  every file the plan replaces.

Limits: loose PCM/ADPCM WAV, loose Ogg Vorbis, loose Ogg Opus, or MP3
files, inline Ogg Vorbis in uncompressed UE3 packages, loose `.ogg` entries or
cooked inline-Ogg `SoundWave` files in UE4 `.pak`, supported direct audio
entries in ZIP or VPK archives, Ogg Vorbis included, eligible HCA sounds in
SEAD banks (loose or in Unreal paks), eligible P3A Ogg Opus
entries using the mod route or safe rewrite fallback, and already-uncompressed
16-bit PCM Wwise media are prepared, and only
for silence censorship. ZIP entries use the same
writers and limits as loose files; ZIP banks, nested archives, and other
encodings are refused. VPK routes are established from game configuration;
unclear routing, conflicts, signed/unsupported archives and unreproducible
checksums are refused. P3A routing is file-based: the mod route requires
`p3a_tool.exe` and a version-1200 source archive directly in the game folder;
without a usable route, a safe rewrite may be used instead. Only censored parts
change; ADPCM blocks and MP3 frames around cuts are re-encoded once because both
formats are lossy, and nearby Opus packets are re-encoded. MP3 headers/side
information and reservoir bytes holding audio change only around cuts; frame
sizes remain fixed and other bytes are preserved. The MP3 LAME tag's music
checksum is recomputed when the source checksum is valid; otherwise, the tag is
left unchanged.
Unsupported WAV encodings, MP3 inside WAV, subsounds, and non-silence styles
are refused. Synthetic tests only: no real game audio, listening test, or game
acceptance has been verified.
