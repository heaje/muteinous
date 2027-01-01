# Installation scanning — Issue #53

This guide describes the explicit scheduled installation scan approved in the [Issue #53 decisions](architecture/decisions-amendments-m1-m2.md#approved-issue-53-implementation-decisions-2026-11-29). Supported audio formats include standalone AST, PCM and compressed WAV, standalone MP3, WAVC-wrapped and raw Interplay ACM, Ogg Vorbis/Opus, headerless Opus packet clips and detected mono/stereo IMA ADPCM in files recognized by that reader, Wwise WEM in loose files, banks, and packages, supported audio entries inside ZIP, VPK, Infinity Engine BIF, P3A, FBQ, CRAF, Unreal `.pak` and IoStore containers, plus XACT, FSB, FMOD, ISACT and SEAD banks and streamed clips from supported UnityFS bundles. For native format structure and reader evidence, see [native AST format](ast-scanning.md), [standalone PCM WAV format](wav-scanning.md), [Ogg and WAVC](ogg-wavc-scanning.md), [headerless Opus packets](opus-packet-reading.md), [IMA ADPCM reading](xbox-adpcm-reading.md), [MP3 and compressed WAV](mp3-adpcm-reading.md), [Wwise reading](wwise-reading.md), [XACT wave bank reading](xwb-reading.md), [ZIP reading](zip-reading.md), [VPK reading](vpk-reading.md), [Infinity Engine BIF and ACM](infinity-engine-reading.md), [P3A reading](p3a-reading.md), [FBQ reading](fbq-reading.md), [CRAF reading](craf-reading.md), [Unreal pak reading](unreal-pak-reading.md), [Unreal IoStore reading](unreal-iostore-reading.md), [FMOD, FSB, ISACT and SEAD reading](fmod-isact-sead-reading.md), and [Unity audio reading](unity-reading.md).

After Apply, scan reads use the shared verified-original view and ignore files
added by Muteinous; missing or unverifiable originals refuse the job. See
[installation and restore](installation.md#scanning-and-preview-after-apply).

Before heavy work, scanning reports the largest known minimum temporary copy
from candidate listings. This is a floor, not a total-use estimate, and never
blocks the scan; unknown requirements proceed. A known per-item shortfall is
recorded while other candidates continue. See
[temporary-space policy](storage-foundation.md#temporary-space-for-scan-and-speech-282).

VPK directory and referenced chunk behavior is documented in the [VPK reading
guide](vpk-reading.md). Numbered VPK volumes with their directory sibling are
not candidates of their own.

Unreal pak files are independent candidates and each is listed on its own;
cross-archive patch-pak overrides and deletion records are not applied. Pak
index and entry SHA-1 values are integrity checks, not authenticity. See the
[Unreal pak reading guide](unreal-pak-reading.md).

IoStore `.utoc` indexes use matching `.ucas` data partitions. Their chunk hashes
cover decompressed data; signature blocks are skipped, not verified. See the
[Unreal IoStore reading guide](unreal-iostore-reading.md), including its
[encrypted-container behavior](unreal-iostore-reading.md#encrypted-containers-404).
UE5 streamed Bink Audio SoundWaves in IoStore packages are scanned under their
`.uasset` identity. Listing reads only the `.uasset`; missing `.ubulk` siblings
and packages larger than 1 MiB are silently unlisted. See the
[cooked-audio limits](unreal-iostore-reading.md#cooked-soundwave-audio-254).
UE4 cooked SoundWaves and supported subclasses in legacy pak archives are
scanned under their `.uasset` or `.umap` identity, with same-stem `.uexp` and
optional `.ubulk` siblings. See
the [legacy pak cooked-audio limits](unreal-pak-reading.md#cooked-soundwave-audio-254).

Infinity Engine BIF archives are read directly from their file tables. Audio
segment IDs are `bif:<archive path>::<file index>`; nearby KEY V1 files may
provide display-only resource names without changing identity.
Compressed `BIF V1.0` and `BIFCV1.0` variants are read like plain BIF archives;
their on-disk path and identity are retained. See the
[Infinity Engine reading guide](infinity-engine-reading.md).

P3A archives are read in place, and supported entries are classified by content
then suffix and passed to existing readers. Segment IDs are
`p3a:<archive path>::<entry name>`; bank sounds add `::<bank sound key>`.
Nested archives are refused. See the [P3A reading guide](p3a-reading.md).

UE3 packages are read in place for supported wave audio and Wwise or ISACT
banks embedded in exports. Wave sounds use
`upk:<package path>::<export path>`; bank sounds include their media or sound
index. Chained Wwise files use `wwise-chain:<path>::<0-based stream number>`;
a single Wwise stream retains its ordinary WEM identity. See the
[UE3 package guide](unreal-package-reading.md) and
[Wwise reading guide](wwise-reading.md).

After all files are processed, references to audio in another file are checked
against audio actually listed, including bank exports found in scanned
packages. Unmatched sounds are reported per package as unsupported; references
are not followed or saved. Cross-referencing packages are listed again on every
rescan, while reusable sounds are not decoded again. See the
[UE3 package guide](unreal-package-reading.md).

CRAF archives are searched in place for raw or zlib-compressed SEAD banks;
segment IDs use each bank's byte position. See the
[CRAF reading guide](craf-reading.md).

FBQ archives are read in place, and supported entries are classified by content
then suffix and passed to existing readers, including Wwise banks. Segment IDs
are `fbq:<archive path>::<entry name>`; bank sounds add `::<bank sound key>`.
Nested archives are refused. See the [FBQ reading guide](fbq-reading.md).

Headerless Opus packet clips and detected mono/stereo IMA ADPCM are found only
in loose files recognized by the Opus reader. Both use byte-offset IDs; ADPCM
also counts toward read coverage and the `mostly-unread` report. The reader
searches only the data not covered by Opus clips, and its later not-read
searches skip both clip types. See the
[headerless Opus packet reading guide](opus-packet-reading.md) and the
[IMA ADPCM reader guide](xbox-adpcm-reading.md).

## Explicit scheduled scan boundary

The initial real operation is [`submit_scan`](../src/muteinous/plugins/video_games/scanning/job.py), which takes the selected original installation root, the existing caller-owned original-context check, and a `ProvisionalNamespace` defined in [`scan_persistence.py`](../src/muteinous/infrastructure/storage/scan_persistence.py). The safe walk and candidate detection live in [`inventory.py`](../src/muteinous/plugins/video_games/scanning/inventory.py); shared ordinary-path checks live in [`paths.py`](../src/muteinous/infrastructure/sources/paths.py). One safe walk enumerates ordinary directories throughout that root and classifies each ordinary file by content first, then suffix as fallback. Every ordinary file's head is read once, using the largest supported format head (currently 10,224 bytes); content signatures therefore take precedence even when a suffix suggests another format. A format may confirm a head match by reading the file, as the headerless Opus reader does with a complete clip at offset zero, two later aligned clips, or one later aligned clip plus a separate matching varied packet chain. For otherwise unclaimed loose files at least 256 MiB, it also tries that confirmation when the head check fails. Recognized files with less than half of their bytes covered by Opus clips, ADPCM sounds and padding are reported as scan failures; smaller unclaimed files do not receive the deeper confirmation. ZIP candidates are then indexed and their entries are considered as documented in the [ZIP reading guide](zip-reading.md). A head-read failure preserves a matching suffix claim for the reader to report. Links, reparse points and special objects are refused. Incomplete traversal or candidate inspection is recorded separately from asset decoding failures, and unaffected candidates continue. Enumeration runs within the shared job, checks cancellation between entries and reports progress without an invented total. Only compact path inventory and scan metadata scale with the number of candidates; file reads remain bounded. Segment IDs include the format id and relative asset path (for example, `wavc:<relative asset path>`). This is not a filesystem snapshot; ZIP entry discovery is bounded archive reading, not filesystem extraction.

`ProvisionalNamespace` allocates an opaque provisional content ID separately from the provider and source-context ID. The caller retains one allocation per verified original context for stable rescans; distinct contexts receive distinct allocations even for identical files. No compatibility is inferred from paths, titles, hashes or launcher IDs. Actual directory-entry spellings determine native relative asset IDs and format-prefixed occurrence IDs; the scanner accepts no caller-supplied asset aliases and does not collapse distinct case-sensitive names or identical audio. Renames are not remapped. Durable allocations are restored for a caller-verified original context through #55; automatic evidence-based cross-installation namespace compatibility remains outstanding. Do not combine persisted occurrences across contexts until #68 is addressed.

The queue owner runs installation scans on the one shared serial queue: one physically executing job at a time, in FIFO order, with no CPU or source-I/O reservations and no capacity overrides ([serial job amendment](architecture/decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution)). It routes `installation-scan` plans to `validate_scan_plan` with the same original check. The plan records the format IDs at submission. Dispatch is lightweight; the worker rechecks the original context before and after processing, checks ordinary path components and root containment, reads on stable opened handles, validates exact observed byte counts, checks handle/path identity, size and mtime, and rechecks path eligibility before accepting results. This rejects detectable changes, not every possible check/open or check/return race; the scan is not an atomic filesystem snapshot. The same later authoritative fingerprint gate applies to any reuse. Cancellation is cooperative between bounded operations; a blocked OS call may delay physical release. The queue prevents cancelled work from publishing a result.

Each scheduled installation scan returns one [`ScanResult`](../src/muteinous/core/scan.py) per `ProvisionalNamespace` across all supported formats. Results retain identity-only segments, separate audio metadata, dependency associations, verified source fingerprints and explicit asset failures (unsupported, malformed, inaccessible, unstable), in a source-context and content namespace. Segment IDs are `<format id>:<relative asset path>`; AST IDs are `ast:...`, WAV IDs are `wav:...`, WAVC IDs are `wavc:...`, BIF entry IDs are `bif:<archive path>::<file index>`, WEM IDs are `wem:...`, bank IDs are `bnk:...`, package IDs are `pck:...`, XWB IDs are `xwb:<asset path>::<wave index>`, and MP3 IDs are `mp3:...`. Duration is derived. The `complete` property means enumeration and all discovered candidates of the supported formats finished successfully, not that the game has no other audio or unsupported/undiscovered content. Empty successful inventories have no occurrences; a completed job with asset or enumeration failures is incomplete. Failed or cancelled jobs publish no successful scan. Valid results from unaffected candidates are retained; only fully decoded and verified assets enter the success mappings. Separate skipped notes do not make the scan incomplete, are persisted, and describe the two expected Unreal cases in the [#352 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-quiet-skipped-notes-for-two-expected-unreal-cases-352) and fitting `YS7_SAI` tables, as the maintainer decided in the [#384 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-30-quiet-skipped-notes-for-ys7_sai-tables-384): such files remain uninspected, are looked at again on every scan, and are not evidence of no speech or of filtering. Empty SEAD placeholder sounds (codec 0 with no data) are left out, not a failure or skipped note; the scan logs one DEBUG line per file in which it reads them. The application configures no logging output, so the line is not shown unless a caller enables it. An unchanged container that was read completely and gave no sounds is remembered (it is still read once to fingerprint it); volume formats and cross-reference formats are listed again. `muteinous diagnose` prints skipped notes; there is no user interface using the scan. Neither discovery nor the lightweight probe invokes scanning.

The installation scan itself performs no ASR or speech classification. A separate scheduled [speech-analysis job](speech-recognition.md) consumes a completed `ScanResult`; it does not alter the scan. This slice still provides no automatic compatibility determination across original contexts or original/backup resolution, preview, Apply, or tool acquisition. Preserve the outstanding [deferred verification obligations](../.agents/current-state.md#deferred-verification), including [#68](https://github.com/heaje/muteinous/issues/68).

## Explicit persistence and restart (#55)

The [installation persistence composition](../src/muteinous/plugins/video_games/scanning/persistence.py) owns submissions and publication on one orchestration thread. After establishing the original context, construct it with the existing queue, a ResultStore under an application-owned root with established filesystem semantics, and the caller's original-context check. On startup, the storage owner calls `cleanup_abandoned()` and inspects the report. No startup scan or inference is performed. The independent durable namespace record is restored only for the same verified context; if its validation fails, refuse rather than allocate a replacement identity silently.

- `start_scan()` captures the current selection and reads structurally validated historical evidence for the exact scan configuration. This evidence is not authoritative. The scheduled worker refreshes the candidate inventory and hashes actual applicable content. Matching dependency, format/occurrence identity and fingerprint allow prior decoded metadata to be retained only when the recorded reader revision matches; a differing or unrecorded revision causes files to be read again. Saved speech is likewise not reused across reader revisions. Missing, unreadable or unstable candidates cannot supply current evidence. Enumeration failure remains visible, independently verified results remain usable, and no absent dependency record proves independence.
- `start_scan` also takes optional language hints and portions, persisted in the scan and retained only for unchanged sources; see [persisted language evidence](language-assessment.md#persisted-evidence-and-speech-job-eligibility-179).
- After the queue accepts successful completion, `publish_scan(job)` validates and atomically commits the scan result. The owner reports storage failures separately; cancelled/failed jobs and superseded publications are refused. A later cancellation is not accepted for a completed job. For both scan and speech publication, atomic current-manifest replacement is the commit point; an interruption after replacement can leave the new selection authoritative even if the call raises. Reread `selection()` if the outcome is ambiguous (see [publication and recovery](storage-foundation.md#publication-and-recovery)).
- `start_speech(scan, plan, pipeline_factory, *, performance, ...)` requires the persisted speech worker/thread `PerformanceSettings` (see the [speech guide](speech-recognition.md#scheduled-speech-analysis-job)) and reads the current speech bundle for the exact effective analysis signature and scan configuration. The worker compares prior dependencies, audio metadata and fingerprints, then re-verifies actual source content using its existing native read path before retaining a prior assessment or word sequence. Failed/unverified assessments are not reused as successful speech. Changed signatures or dependencies cause analysis to run again when eligible. `publish_speech(job)` commits independently of the scan bundle.
- An invalid persisted payload is refused, not trusted. An explicit regeneration may use `reuse=False` and publish against the captured selection. No fallback to unreferenced bundles, automatic retries, or job resumption. No power-loss durability or filesystem snapshot guarantee is added.

The shared [scan persistence](../src/muteinous/infrastructure/storage/scan_persistence.py) and [payload validation](../src/muteinous/infrastructure/storage/scan_payloads.py) code is independent of native formats. Speech bundles include the scan evidence needed to validate the word bounds and source associations even if the current scan selection has since changed. Each scan records a reader revision; changes to reader semantics affecting reports or decoded samples advance that revision, not the scan configuration. Loading a saved scan without rescanning does not check the current revision; callers must compare `reader_revision` themselves. The author and reviewer of a reader change decide whether to raise [`READER_REVISION`](../src/muteinous/plugins/video_games/formats/audio/supported.py); nothing checks it automatically. The owner must synchronize changes in the verified original context with publication as required by ResultStore. The single-owner composition does not serialize separate processes beyond the existing manifest selection guard. No historical-bundle reclamation or cache policy is added.

## Size and time limits

The following size, decoder-time and speech-clip limits are configurable in code: a settings
store reads and writes them as `limit-settings.json`, and
`audio_formats(decoder, limits)` carries the size and decoder-time limits into both
the scan and speech jobs. The caller also passes the same loaded limits to the
speech job with `limits=`; the speech clip maximum is not carried by
`audio_formats`.
The [developer diagnostic command](diagnostic-command.md) loads the file for its scan and speech jobs. There is still no settings screen, and no other command reads the file. Values are whole numbers (bytes for sizes, seconds for time);
only values that differ from the default are stored. The file format is
`{"schema_version": 1, "limits": {"max_bank_bytes": 3221225472}}`.
An invalid file, unknown key, out-of-range value, or unknown version is refused
and never overwritten.

| Limit | Key in settings file | Default (= minimum) | Maximum | Applies to |
| --- | --- | --- | --- | --- |
| Largest single sound | `max_sound_bytes` | 512 MiB | 2 GiB | Wwise WEM media (loose and inside `.bnk`/`.pck`), each chained Wwise stream, raw ACM, UE3 package audio, plain (non-bank) audio entries inside ZIP/VPK/BIF/Unreal pak/IoStore archives, and every compressed P3A or FBQ entry, including banks. Other loose audio files have no such limit. |
| Largest sound bank | `max_bank_bytes` | 2 GiB | 4 GiB | Each FSB bank (loose `.fsb`, inside FMOD `.bank` files, and Unity clip data), each ISACT `.isb` and SEAD `.sab`/`.mab` bank including CRAF banks, non-Unity bank entries inside ZIP/VPK/Unreal pak/IoStore archives and stored P3A or FBQ entries, and the declared decompressed size of compressed Infinity Engine BIF archives. |
| Largest Unity bundle inside an archive | `max_bundle_bytes` | 8 GiB | 32 GiB | Unity bundle entries inside ZIP/VPK/P3A/FBQ/Unreal pak/IoStore archives when stored. A VPK entry cannot exceed about 4 GiB by its format. Loose bundles have no such limit. |
| Total audio per archive | `max_archive_audio_bytes` | 32 GiB | 256 GiB | Claimed audio entries, banks included, of one ZIP, VPK, BIF, P3A, FBQ, CRAF, Unreal pak, IoStore container, or UE3 package. |
| Decoder time limit per vgmstream run | `decoder_timeout_seconds` | 300 s | 3600 s | Each vgmstream run. |
| Maximum speech clip duration | `max_speech_clip_seconds` | 30 min = 1800 s | 120 min = 7200 s | Speech analysis only, not the scan. |

The decoder's 2 GiB decoded-output limit is fixed.
[`load_limits` and `save_limits`](../src/muteinous/infrastructure/persistence/limit_settings.py)
read and write the file. The result of `audio_formats(decoder, limits)` goes to both the scan and speech
jobs; the same loaded limits are also passed to the speech job as `limits=`.

Raising a limit retries skipped files on the next scan. Lowering a limit again
keeps sounds already accepted from unchanged files and archives until a full
rescan, because those sounds were read correctly. A loose file that was skipped
or failed is read again with the current limits. In an unchanged archive or bank
that had a skipped or failed item, the container is listed again, so listing
limits apply, and only items without an earlier successful result are read;
earlier successful sounds keep their results. Speech analysis reads each sound
again with the current limits, including to confirm an earlier result, so a kept
sound above the current limits is reported as a failed analysis.
UE3 packages are listed again on every rescan, so their current `max_sound_bytes`
and `max_archive_audio_bytes` limits apply.

For the speech maximum, raising it analyzes newly allowed clips and can reuse
other saved results; lowering it reports longer clips as `not-assessed`, and
raising it again analyzes them again.

Higher size limits need more temporary disk space; memory sizing does not change.
For the speech maximum, worker and in-flight rules are unchanged, but a longer
clip holds more 16 kHz audio in memory and a decoder-backed long clip needs more
temporary space.

## Adding an audio format

Implement a reader satisfying `AudioReader` that raises the shared format errors, define its `AudioFormat`, and add it to `AUDIO_FORMATS`. Add synthetic tests for its format behavior and for relevant shared scanning behavior. Support should be evidence-based per [D132–D133](architecture/decisions-discovery.md#d132--prohibit-maintained-game-specific-knowledge-in-the-codebase), with no title-specific code.

## Verification

Synthetic tests: [AST reader unit test](../tests/unit/plugins/video_games/formats/audio/test_ast.py), [WAV reader unit test](../tests/unit/plugins/video_games/formats/audio/test_wav_reader.py), [scheduled scan integration test](../tests/integration/plugins/video_games/scanning/test_scan.py) and [speech-job integration test](../tests/integration/plugins/video_games/scanning/test_speech.py), including multiple formats sharing one walk and one result. Real-installation validation uses [`scripts/validate_installation.py`](../scripts/validate_installation.py); [`scripts/verify_scan_persistence.py`](../scripts/verify_scan_persistence.py) verifies scan-only persistence across real process exits: `synthetic --work <absent or empty dir>` runs the whole contract on disposable files (restart reuse, a same-size same-mtime change, an added and a removed file, and a hard-killed staged process), and `real --root <confirmed original> --store <absent or empty dir> --out <dir> --label <opaque label>` runs publish, restart and an independent comparison read-only against one original, with `--store` and `--out` outside both the installation and the repository, and emits aggregates only. Real mode also accepts optional `--tools-root` with an already-installed vgmstream in the same layout as `validate_installation.py`; the decoder is never downloaded. A real run on an installation with no successfully scanned audio fails `nonempty_scan` because it cannot demonstrate reuse. Reuse is counted by reader opens the scan job reports; failed files, including any container with a failed sound, are retried on every scan. See [limited #79 Windows Steam/WAV/CPU speech evidence](wav-scanning.md#real-installation-validation-2026-11-30-local-only). Scan-only restart/reuse was verified on seven Steam originals on one Windows machine (2026-12-09; [#103 evidence](https://github.com/heaje/muteinous/issues/103#issuecomment-7575735733)). Real AST has no known real instance and stays synthetic-only; stale-source, added and removed checks on real installs, restart/reuse on GOG/Epic installs and cold-cache timing were not pursued ([scope note](https://github.com/heaje/muteinous/issues/103#issuecomment-7575735733)); speech restart/reuse and natural-speech quality/timing remain [#104](https://github.com/heaje/muteinous/issues/104) and [#105](https://github.com/heaje/muteinous/issues/105). Use the repository's locked Task checks and all three required PR jobs. Exact revision-specific results and independent review belong in the Issue/PR.
