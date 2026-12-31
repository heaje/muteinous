# Installation and restore

Apply saves a verified copy of each file it replaces before writing the
installation. Saved originals and a manifest are kept in the application data
folder, under an installation-specific folder. The manifest records the files
and directories managed by that apply operation.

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

Running-game, game-update, and anti-cheat checks are not yet covered; they are
tracked in #453. No user-facing command is available yet; that is tracked in
#456.
