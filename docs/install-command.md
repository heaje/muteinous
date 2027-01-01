# Developer installation command

The install command uses saved scan and speech results. Scan first with
[`diagnose`](diagnostic-command.md); install does not scan or run the judge.

```powershell
.venv\Scripts\python.exe -m muteinous.cli.diagnose <folder>
.venv\Scripts\python.exe -m muteinous.cli.install plan <folder>
.venv\Scripts\python.exe -m muteinous.cli.install apply <folder>
.venv\Scripts\python.exe -m muteinous.cli.install verify <folder>
.venv\Scripts\python.exe -m muteinous.cli.install restore <folder>
```

Use `--app-root`, `--models-root` or `--tools-root` to select roots. Their
defaults are the same as `diagnose`. The `censorship-settings.json` file is in
the app root and is created by the first `diagnose` run. To add a custom word,
add an entry to the existing `global.custom_entries` list, for example:

```json
"custom_entries": [{"entry_id": "custom.example", "text": "lighthouse"}]
```

Keep the surrounding settings in the file. Run `diagnose` again after editing
the list.

`plan` makes no changes and stages no files. It lists proposed changes and
their time ranges, chosen lines with nothing to censor, blocking lines and
reasons, excluded lines, warnings and partial coverage. Speech recognition can
miss words. Select lines with repeatable `--only SEL` and `--leave-out SEL`;
`SEL` is a printed line ID or a path inside the folder. Path matching ignores
case and backslashes. `--leave-out` wins if a line is also selected by
`--only`. `--leave-out-blocked` excludes blocking lines. Unknown selectors are
errors.
Both `plan` and `apply` refuse and ask for a new diagnose scan when the saved
scan's recorded game-file inventory shows a speech-capable file was added,
changed, or removed. This is the same metadata comparison used by `verify`.
Changes that keep a file's size and time, links and junctions, and unrelated
files such as text/configuration are not detected. Saves, logs, settings, and
files belonging to an active Muteinous installation are ignored. Container
rules and exceptions are the same as in the `verify` paragraph below. A scan
without a complete file record also requires a new scan.
Restore can change file times, so diagnose again after restore.

`apply` requires an interactive terminal. It refuses an existing installation,
shows a summary, prepares and displays staged files, checks the game, and asks
you to type `apply`. It can then ask two separate confirmations: one if
anti-cheat is possible, and one for unproven game loading. Type `accept` for
each prompt. The unproven-loading confirmation is always asked because every
prepared plan is experimental. The command checks the prepared plan again
before writing.

`verify` is read-only: it does not scan or infer. It reports installation state,
recorded scope and file states, then compares saved settings and required edits
and checks game-file metadata for speech-relevant changes since the saved scan.
It reports stale settings/edits, changed speech-capable files, or why the result
cannot be shown to be current; a file whose size or time changed is reported
even if its contents are identical. New/changed containers over 64 MiB,
volume-based containers, and name-referencing containers are reported even when
they hold no speech. A container is ignored only when it is 64 MiB or smaller,
neither volume-based nor name-referencing, and lists no sound. It ignores saves,
logs, settings, and other files no supported format recognizes. It cannot
detect changes that keep a file's
size and time, files behind links or junctions, changes to other files such as
text or configuration, or whether the game still loads the censored files.
Missing scan-time file records require scanning again with diagnose. Nothing
marks installed content automatically; plan/apply only refuse outdated evidence,
and verify reports outdated installed content. To update, restore, scan again,
and apply again. Nothing changes by itself. Tests use synthetic fixtures only;
no real game installation is verified.

`restore` shows what it will restore and waits for `restore`. If some files
were changed by another program or have no saved original, the default is to
refuse. `--leave-changed` restores the other files and leaves those files
untouched. Scan again before the next apply: restore does not keep file times.

Only silence in loose PCM/ADPCM WAV, loose Ogg Vorbis, loose Ogg Opus, and MP3;
inline Vorbis in uncompressed UE3 packages and UE4 `.pak` files; supported
direct ZIP/VPK audio entries, Ogg Vorbis included; eligible P3A Ogg Opus entries
using the recognized added-mod route or safe
archive-rewrite fallback; and already-uncompressed 16-bit PCM Wwise media can
be installed. P3A rewrite saves the original before replacement
and Restore returns it byte for byte. See the
[P3A writing guide](p3a-reading.md#writing-censored-sounds) for routing,
conflicts, rewrite limits, and unverified behavior. See
[ZIP writing](zip-reading.md#writing-censored-audio-back) and
[VPK writing](vpk-reading.md#writing-censored-audio-back) for archive behavior
and [Wwise writing](wwise-reading.md#writing-censored-audio-back) for Wwise
behavior and limits. Wwise lines can also be blocked as `other-copy` or
`unchecked-copies`; see the Wwise guide. Only the censored parts change; ADPCM blocks and MP3 frames around cuts
are re-encoded once because they are lossy. MP3 headers/side information and
reservoir bytes holding audio change only around cuts; frame sizes remain fixed
and other bytes are preserved. The MP3 LAME tag's music checksum is recomputed when the
source checksum is valid; otherwise, the tag is left unchanged.
Unsupported WAV encodings, MP3 inside WAV, subsounds, and styles other than
silence are refused.
UE3 writing replaces the package with its original saved for Restore; the
whole package is staged, so required disk space follows package size. A
compressed package, an identical sound copy that cannot be changed with it, or
any unreadable or potentially audio-bearing unreadable Unreal package blocks
every UE3 line. See the
[UE3 writing guide](unreal-package-reading.md#writing-censored-audio-back).
UE4 writing adds a sibling mod pak and leaves source paks unchanged; Restore
removes that mod pak. Signed paks and encrypted entries, unsafe copies or version
conflicts, unreadable paks or possibly-audio entries, and IoStore block every
pak line; encrypted indexes block except for SEAD when the user supplies the key.
These conditions can make a whole game's lines unwritable. Supported pak writing
includes loose `.ogg` entries, cooked inline-Ogg `SoundWave` files, and eligible
HCA sounds in SEAD banks.
See the [UE4 pak writing guide](unreal-pak-reading.md#writing-censored-audio-back).
Scanning and speech analysis always cover the whole folder; selection does not
limit scanning to chosen files. This command has only been tested with
synthetic files. No real game audio, listening test, or game acceptance has
been verified. There is no user interface.

Exit status: 0 means the operation completed; 1 means refused, blocked,
declined, failed or needs attention; 2 means bad arguments, unknown selector,
unsafe roots, refused settings or no terminal; 130 means Ctrl+C.
