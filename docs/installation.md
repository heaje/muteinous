# Installation and restore

Apply saves a verified copy of each file it replaces before writing the
installation. Saved originals and a manifest are kept in the application data
folder, under an installation-specific folder. The version-2 manifest records
managed files and directories and the install scope: excluded line IDs, lines
scanned and changed, excluded lines that would have changed, excluded blocking
counts by reason, language coverage counts, and unreadable-file counts. It
stores no words or dialogue. Partial coverage is derived from the scope.
Version 1 is not supported; no released command wrote that version.

Close the game and anything that updates it, such as its launcher, before
apply or restore. Each file is checked immediately before replacement, but
another program could still write in the instant between that check and the
replacement.

Restore removes installed files and puts verified saved originals back. It
does not overwrite files that have changed since apply. By default, changed or
missing files block restore before any further game files are changed. Choose
to leave changed files alone only when that is intentional; restore then
handles other files and reports what it left untouched. A missing or invalid
saved original is never replaced with guessed data.

If apply or restore is interrupted or reports a failure, do not delete the
installation data or its saved originals. Close the game, then run Restore
again; the manifest keeps enough state for recovery. If Restore reports changed
files, inspect and resolve those files before trying again. Keep the saved
originals until restore is complete.

For a change involving multiple files, all files are prepared and checked before
installation begins. If installation then fails partway through, the
installation is marked incomplete; Restore returns every file. There is no
automatic rollback.

## Scanning and preview after Apply

Scans and previews read verified saved originals for replaced files, so their
results remain based on pre-Apply content. Files added by Muteinous are ignored
as game content. Changed, missing or unverifiable files block reading; Restore
may leave changed files in place if that is intentional. An incomplete
installation must be restored before retrying. For an overlapping folder, open
the folder that was installed rather than restoring the other installation.

While an installation is active, do not move or copy the game folder to manage
it from a new location. The installation is tracked by its folder path; move
the folder back before restoring.

Restore preserves file contents, not timestamps, access-control lists, or
other filesystem metadata.

## Installation checks

Apply and restore block when the game is running or its state is unknown.
Both also block on an unsupported system or drive and files or parent folders
that need administrator rights, are read-only, or are in use. Apply blocks if
any game folder cannot be read. Restore blocks only when a destination it needs
to change, its parent, or a recorded created directory cannot be read. An
unrelated unreadable folder does not block restore. A game folder that needs
administrator rights stops with a message. Muteinous does not raise its own
rights.

An install plan is produced by the workflow's prepare step (see
[workflow service](workflow-service.md#prepare-step)). Its `scanned` stamp is the
game stamp taken when the scan ran, so Apply compares the game with that scan-time
stamp rather than with a fresh one.

Silence censorship can be prepared for loose PCM/ADPCM WAV, loose Ogg Vorbis,
loose Ogg Opus and MP3; inline Ogg Vorbis in uncompressed UE3 packages and UE4
`.pak` files; supported direct ZIP/VPK audio entries, Ogg Vorbis included;
eligible direct P3A Ogg Opus entries; already-uncompressed 16-bit PCM Wwise
media; experimental compressed Wwise Vorbis when explicitly enabled; and loose
XACT wave-bank entries
stored as PCM 8/16-bit or Microsoft ADPCM. XWB writing changes selected wave
bytes in place at the same bank size; other bank data is preserved and staged
output is checked. XWB lines are blocked if identical stored-format copies in
loose banks are not all selected. Copy checking is incomplete, blocking all
XWB lines, for an unreadable file, a bank whose tables cannot be read, a
truncated entry table, a big-endian bank, a PCM or ADPCM entry pointing outside
the bank, or a recognized archive/bundle. Every other nonempty entry is compared
by its stored format, length, and bytes whether or not it can be decoded. Partly
overlapping entries are refused. See the [XWB writing guide](xwb-reading.md#writing-censored-audio-back)
for its limits. The shared installer saves the original before replacement;
these plans remain experimental because game acceptance is unverified.
Compressed Wwise Vorbis is disabled by default and is supported only for the
current little-endian RIFF packet layout. `--experimental-wwise-vorbis` enables
it for plan and apply; it preserves codec and size by silencing packet contents
in place, without re-encoding or PCM conversion. Staged bytes are independently
checked, and complete copies require before/after vgmstream decoding; without
vgmstream the line is refused. Prefetch copies are byte-checked only. Older or
other packet layouts, equal block sizes, RIFX, and other codecs are refused.
`--ignore-unsearched-archives` is an implementation option for the planned
test, following a test-plan note on [#469](https://github.com/heaje/muteinous/issues/469#issuecomment-8258806971);
it permits that test to proceed despite recognized archives/bundles not being
searched for copies, warning that the game may still play an unchanged copy;
unreadable or broken files still block. Normal refusal remains the default; no
user-facing rule for unsearchable copies has been decided, and the installer's
separate confirmation for unproven loading still applies. The
maintainer's decision is to try in-place silencing, not codec replacement;
game acceptance is unverified, and changing real game files for a test still
needs separate approval. See the [Wwise writing guide](wwise-reading.md#writing-censored-audio-back).
SEAD HCA writing is experimental and limited to eligible loose `.sab`/`.mab`
banks and supported Unreal pak entries. Loose banks are saved and replaced in
place through the shared installer; Restore puts them back. Pak sources are
unchanged; a sibling mod pak carries the changed entry. Unsafe copies,
unreadable files or archives that could hide a bank, and loose banks alongside
a pak or recognized archive block affected lines. CRAF, IoStore, ZIP, VPK, P3A
and other non-pak archive-contained SEAD banks are not writable. See the
[SEAD writing guide](fmod-isact-sead-reading.md#writing-censored-audio-back).
UE3 package writing replaces the package with its original saved for Restore;
the whole package is staged, so disk space follows package size. A compressed
package, an identical sound copy that cannot be changed with it, or any
unreadable or potentially audio-bearing unreadable Unreal package blocks every
UE3 line in the folder. UE4 `.pak` writing adds a sibling mod pak; source paks
are unchanged, and Restore removes the added pak. Signed paks and encrypted
entries, unsafe copies or version conflicts, unreadable paks/possibly-audio
entries, or IoStore block every pak line; encrypted indexes block except for
SEAD when the user supplies the key. These conditions can make a whole game's
lines unwritable. Supported pak writing includes `.ogg` entries, cooked
inline-Ogg `SoundWave` files, and eligible HCA sounds in SEAD banks. See the
[UE3 writing guide](unreal-package-reading.md#writing-censored-audio-back) and
[UE4 pak writing guide](unreal-pak-reading.md#writing-censored-audio-back).

Apply also blocks when files changed since the scan. It asks for confirmation
when it finds anti-cheat components or cannot prove that the game loads changed
files. Verify and the restore preview warn when files changed since
installation. Restore only changes files that still contain Muteinous's
installed content.

Running detection uses the location of running programs, so a game run by a
program outside its folder is not recognised. Anti-cheat installed only
server-side or elsewhere is not recognised, so no warning is not proof that
there is no anti-cheat. Update detection uses program files and scanned source
file sizes and times, and content fingerprints for replaced files. The first
version supports Windows games on local NTFS drives only. Installing into a
game remains Windows-only: Linux/macOS running-game checks (#475) are not
implemented, so apply and restore are refused there regardless of filesystem.
Saved originals and the manifest use the volume rule in the
[storage foundation](storage-foundation.md#filesystem-and-concurrency-limits).
Tests exercise this machinery on Linux/macOS with a stand-in game system; this
does not establish real installation support. On macOS, installer file and
folder flushes fail rather than falling back to a weaker flush, and the app
folder's parent folder is flushed.

The developer-only plan, apply, verify and restore commands are documented in
the [install command guide](install-command.md). Every prepared plan is
experimental because game loading has not been proven; Apply requires its
separate confirmation. This is not a UI, and real-game acceptance and playback
remain unverified.
