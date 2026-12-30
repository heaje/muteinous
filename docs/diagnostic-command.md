# Developer diagnostic command

From a checkout after `task setup`, run:

```powershell
.venv\Scripts\python.exe -m muteinous.cli.diagnose <folder>
```

This developer-only command scans one existing folder, analyzes speech, assesses language, and lists word matches using saved settings. If the scan finds sounds, both pinned speech artifacts—the Parakeet TDT 0.6B v2 int8 recognizer and wav2vec2-base-960h ONNX aligner—must be installed and active under the models root. The default speech gate is a no-op and requires no model. A folder with no sounds needs no speech models. The command does not download or activate models; there is no user-facing installation flow yet. Optionally install vgmstream r2168 at `tools/vgmstream/r2168/` under the tools root (Windows x64 only) to decode Wwise, FMOD, FSB, ISACT, and SEAD audio.

By default, settings are stored under `%LOCALAPPDATA%\Muteinous` on Windows (falling back to `~/AppData/Local/Muteinous`), `~/Library/Application Support/Muteinous` on macOS, or `$XDG_DATA_HOME/muteinous` (falling back to `~/.local/share/muteinous`) elsewhere. The files are `censorship-settings.json`, `performance-settings.json`, and `limit-settings.json`; user-supplied pak keys are stored in `archive-keys.json` in the same app data root.

Options: `--app-root DIR` selects settings; `--models-root DIR` selects installed models; and `--tools-root DIR` selects vgmstream. Both model and tool roots default to the application root. Settings/model roots inside the selected folder are refused. Job progress is written to stderr.

Exit status is 0 when inspection steps complete (individual scan or speech failures are reported), 1 when a step cannot run or a job does not complete, 2 for bad arguments, unsafe roots, or refused settings, and 130 on cancellation.

The command does not save scan, speech, match, or filtering results. Loading settings can create or update files in the app root: on first run, `censorship-settings.json` is created with default settings and `performance-settings.json` with detected recommendations; loading a schema-1 censorship file migrates and rewrites it. Existing performance settings, including developer overrides, are only read, and refused files are not overwritten. A missing `limit-settings.json` uses in-memory defaults and is not created; an existing valid file is only read. The command does not perform filtering, edits, previews, overrides, coverage-service work, per-content settings, native-text reading, game writes, downloads, model activation, or context-model setup. Filtering is explicitly reported incomplete because no context model is set up (D176); results remain diagnostic only. Output contains local paths and recognized words; do not publish it. See [speech recognition](speech-recognition.md) for model and analysis details.

## Encrypted pak keys

When a scan reports a pak key problem, `muteinous.cli.diagnose` offers a hidden
key prompt only when standard input is a terminal. It makes up to three
attempts; pressing Enter skips key entry. A malformed input prints “That entry
is not a valid archive key.” A validly encoded key that decrypts none of the
affected archives prints “This key decrypted none of the archives; encryption
may be unsupported or unverifiable.” EOF or Ctrl+C at the prompt also skips.
Without a terminal, no prompt is shown; diagnose says to run interactively.

Enter a 256-bit AES key as 64 hexadecimal characters (an optional `0x` prefix
is accepted) or base64; pak data uses AES-256 ECB. A key is stored only if it
decrypts checkable content. It is stored in plain text in the per-user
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
removes keys for all installations in that file. Encrypted IoStore remains
unsupported.
