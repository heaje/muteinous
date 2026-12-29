# Developer diagnostic command

From a checkout after `task setup`, run:

```powershell
.venv\Scripts\python.exe -m muteinous.cli.diagnose <folder>
```

This developer-only command scans one existing folder, analyzes speech, assesses language, and lists word matches using saved settings. If the scan finds sounds, both pinned speech artifacts—the Parakeet TDT 0.6B v2 int8 recognizer and wav2vec2-base-960h ONNX aligner—must be installed and active under the models root. The default speech gate is a no-op and requires no model. A folder with no sounds needs no speech models. The command does not download or activate models; there is no user-facing installation flow yet. Optionally install vgmstream r2168 at `tools/vgmstream/r2168/` under the tools root (Windows x64 only) to decode Wwise, FMOD, FSB, ISACT, and SEAD audio.

By default, settings are stored under `%LOCALAPPDATA%\Muteinous` on Windows (falling back to `~/AppData/Local/Muteinous`), `~/Library/Application Support/Muteinous` on macOS, or `$XDG_DATA_HOME/muteinous` (falling back to `~/.local/share/muteinous`) elsewhere. The files are `censorship-settings.json`, `performance-settings.json`, and `limit-settings.json`.

Options: `--app-root DIR` selects settings; `--models-root DIR` selects installed models; and `--tools-root DIR` selects vgmstream. Both model and tool roots default to the application root. Settings/model roots inside the selected folder are refused. Job progress is written to stderr.

Exit status is 0 when inspection steps complete (individual scan or speech failures are reported), 1 when a step cannot run or a job does not complete, 2 for bad arguments, unsafe roots, or refused settings, and 130 on cancellation.

The command does not save scan, speech, match, or filtering results. Loading settings can create or update files in the app root: on first run, `censorship-settings.json` is created with default settings and `performance-settings.json` with detected recommendations; loading a schema-1 censorship file migrates and rewrites it. Existing performance settings, including developer overrides, are only read, and refused files are not overwritten. A missing `limit-settings.json` uses in-memory defaults and is not created; an existing valid file is only read. The command does not perform filtering, edits, previews, overrides, coverage-service work, per-content settings, native-text reading, game writes, downloads, model activation, or context-model setup. Filtering is explicitly reported incomplete because no context model is set up (D176); results remain diagnostic only. Output contains local paths and recognized words; do not publish it. See [speech recognition](speech-recognition.md) for model and analysis details.
