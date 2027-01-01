# Developer diagnostic command

From a checkout after `task setup`, run:

```powershell
.venv\Scripts\python.exe -m muteinous.cli.diagnose <folder>
```

This developer-only command scans one existing folder, analyzes speech, assesses language, lists word matches using saved settings, asks the context judge about them, plans audio edits and reports filtering coverage. If the scan finds sounds, both pinned speech artifacts—the Parakeet TDT 0.6B v2 int8 recognizer and wav2vec2-base-960h ONNX aligner—must be installed and active under the models root. The default speech gate is a no-op and requires no model. A folder with no sounds needs no speech models. The pinned Phi-4-mini context judge ([setup states](context-judge.md#model-adapters-and-setup)) must also be installed and active there, even when there are no sounds or matches (D176). Use the [download command](download-command.md) to install and select the models, and optionally vgmstream r2168 at `tools/vgmstream/r2168/` under the tools root (Windows x64 only) to decode Wwise, FMOD, FSB, ISACT, and SEAD audio.

By default, settings are stored under `%LOCALAPPDATA%\Muteinous` on Windows (falling back to `~/AppData/Local/Muteinous`), `~/Library/Application Support/Muteinous` on macOS, or `$XDG_DATA_HOME/muteinous` (falling back to `~/.local/share/muteinous`) elsewhere. The files are `censorship-settings.json`, `performance-settings.json`, and `limit-settings.json`; user-supplied pak and IoStore keys are stored in `archive-keys.json` in the same app data root.

Options: `--app-root DIR` selects settings; `--models-root DIR` selects installed models; `--tools-root DIR` selects vgmstream; and `--previews DIR` writes previews only to that folder. Preview files contain original game audio. The destination must be outside the scanned folder. Both model and tool roots default to the application root. Settings/model roots inside the selected folder are refused. Job progress is written to stderr.

Exit status is 0 when inspection steps complete (individual scan or speech failures and unresolved words are reported); 1 when a step cannot run, a job does not complete, a requested preview or result cannot be saved, a requested choice ID is unknown, or the choices file is unreadable; 2 for malformed or conflicting choice IDs, choices on an unsupported system, bad arguments, unsafe roots or preview destinations, or refused settings; and 130 on cancellation.

KEY-derived names, when available, are printed as `Sound <segment id>: name=<name>`.

## Saved results

Saved results require a supported local app-root volume. Windows allows local
fixed NTFS only; UNC/network, removable, exFAT, FAT32, and ReFS are refused.
Linux requires ext4 on a non-removable disk (including disks under LUKS, LVM,
or RAID), without `nobarrier` or `barrier=0`; detection needs `/proc` and
`/sys`. tmpfs, XFS, btrfs, ZFS, ext2/3, FAT/exFAT, NTFS, FUSE, network, and
overlay filesystems are refused. macOS requires local, non-removable APFS;
HFS+, FAT/exFAT, NTFS, and network volumes are refused. XFS, btrfs, and HFS+
are refused because they are untested, not because they are known unsafe.
When refused, results are not saved, the diagnostic says why, and `--censor`,
`--keep`, and `--reset` are refused with exit status 2.

The command saves scan results, speech results, judge decisions, the last complete required-edit record and contextual choices. Saved scans contain sound identifiers and source fingerprints. Result bundles are under `<app root>/results`; choices are in `<app root>/contextual-overrides.json`. **Saved speech results contain recognized dialogue (transcripts), so do not publish the results folder.** To discard saved results and choices, delete both paths above; this affects every scanned folder using that app root.

Each run requests a scan. Saved scan results are reused only after source content is verified; otherwise the scan reads current source content. The scan result is saved when possible and listed in `Saved this run`. Unreadable saved scan results trigger a rescan; scan results that cannot be saved are reported. Saved speech is reused only with a matching analysis signature, reader revision, fresh metadata and re-verified source fingerprints. The scan bundled with speech must also have the current reader revision. A decoded-sample change that leaves metadata unchanged is detected when the reader revision or speech preparation identity (`PREPARATION_IDENTITY`) is bumped. Judge decisions follow their existing filtering signature, fingerprint and input-hash rules. Required-edit records are compared and reported, but nothing marks installed content outdated because there is no installation step.

The folder's provisional content ID is random and retained per normalized folder path. It is not derived from the folder's contents or path, and different folders do not share it. Moving or renaming a folder loses access to its saved results and choices. Do not run two instances with choice options against one app root at once: the choices file has a single writer.

Loading settings can create or update files in the app root: on first run, `censorship-settings.json` is created with default settings and `performance-settings.json` with detected recommendations; loading a schema-1 censorship file migrates and rewrites it. Existing performance settings, including developer overrides, are only read, and refused files are not overwritten. A missing `limit-settings.json` uses in-memory defaults and is not created; an existing valid file is only read. Unreadable saved speech, filtering or edit results are reported, recomputed and replaced; an unreadable choices file is never overwritten.

## Censor and keep choices

Run the diagnostic once and copy the `choice=` value from the match line you want to change. Then run it again with that ID:

```powershell
.venv\Scripts\python.exe -m muteinous.cli.diagnose <folder> --censor 012345abcdef
```

Use `--keep ID` instead to keep the match, or `--reset ID` to remove a saved choice. Each option is repeatable. Malformed or conflicting IDs exit 2; an unknown ID exits 1. Reset can remove a record without speech or judge results, but the overall run still exits 1 if the required judge is unavailable. Choices whose sound, transcript or word settings changed remain stored but are listed as not applied, and can be removed with `--reset`. Applied choices affect this run's plans, previews and coverage. Per-game censorship settings are applied and printed as a `Per-game settings:` line when configured.

The command does not read native text or download or activate models. Use the [download command](download-command.md) to install and select models and vgmstream. Output contains local paths and recognized words; do not publish it. See [speech recognition](speech-recognition.md) for model and analysis details.

## Edit plans, previews and coverage

When speech analysis ran and the judge answered, each sound with a word match gets an `Audio plan <segment id>: <status>` line. `ready` lists cut times in seconds. `blocked` lists each affected word as `judgment-unresolved` (the judge did not answer) or `unaligned` (the word has no timing). Other statuses are `disabled` (audio filtering is off), `no-edit` (no audio edit is needed), `skipped-incomplete-isolation` (the target cannot be safely isolated), and `rate-too-low-for-beep` (the configured beep cannot render at this sample rate). Plans use saved censorship settings; the default audio style is silence.

Previews are written only with `--previews DIR`: at most five suggested original/censored pairs, plus at most five original-only sounds whose censored audio is unavailable. Files are named `preview-NN-original.wav` and, for pairs, `preview-NN-censored.wav`. They contain original game audio; do not publish them.

Coverage dimensions are counted separately with their own denominators. Matched and judged counts are words; other counts refer to sounds or assets. These current-run counts do not claim that all profanity was found or removed.

## Context judge answers

Speech analysis finishes and its models are released before the judge loads; they are not held together. Each match line shows one of:

- `censor, confidence N` or `keep, confidence N`: the judge's answer and its confidence in that answer. `, low confidence` marks a confidence below 0.5, for checking; it does not change the answer.
- `censor without the judge`: the word is always censored.
- `unresolved: reason`: the judge could not answer. No censor or keep value is given.
- `not judged (excluded by language)`: the word is outside the English parts that may be filtered (D174).

If the judge is missing, corrupt or incompatible, the command says so, shows each match with only `needs context decision` or `no context decision needed`, and exits with status 1. A model that passes verification but cannot load is reported only when a word first needs judging.

## Encrypted pak and IoStore keys

When a scan reports a pak or IoStore key problem, `muteinous.cli.diagnose`
offers a hidden key prompt only when standard input is a terminal. It makes up to three
attempts; pressing Enter skips key entry. A malformed input prints “That entry
is not a valid archive key.” A validly encoded key that decrypts none of the
affected archives prints “This key decrypted none of the archives; encryption
may be unsupported or unverifiable.” EOF or Ctrl+C at the prompt also skips.
Without a terminal, no prompt is shown; diagnose says to run interactively.

Enter a 256-bit AES key as 64 hexadecimal characters (an optional `0x` prefix
is accepted) or base64. Pak and IoStore data use AES-256 ECB. A key is stored
only if it decrypts checkable content. It is stored in plain text in the per-user
`archive-keys.json` file, associated with the installation folder path; it is
not encrypted at rest. Moving an installation requires entering the key again.
Only one key per installation is supported. There is no command-line key
option or environment variable.

Keys are not included in logs, errors, scan results, exports or command lines.
Muteinous does not ship, look up or download keys. A `key_required` failure
means no applicable key is available; `key_incorrect` means a supplied key
could not be validated, which is indistinguishable from modified data or an
unsupported encryption scheme. A pak with any encrypted content reuses earlier
scan results only when the current key is verified; after removing a key, a
rescan will not reuse its earlier results. If saving a verified key fails,
diagnose reports that it could not be saved but continues that run's scan with
the entered key.
To remove stored keys, delete `archive-keys.json` from the app data root; this
removes keys for all installations in that file. See the [IoStore guide](unreal-iostore-reading.md#encrypted-containers-404)
for its verification limits and unsupported cases.
