# Privacy statement

Last checked against the code: 2026-12-29. No Windows application or installer has been released yet; this statement describes the current source of the `muteinous` package in [`src/`](../src/muteinous) and must be checked again for each release.

## Summary

- Muteinous has no accounts, advertising, analytics, crash reporting or update check of its own.
- Its own code downloads models (speech recognition, alignment or context judgment) from `huggingface.co` and, optionally, the vgmstream archive from an upstream GitHub release. These downloads start only after explicit approval; GitHub may redirect the archive request to GitHub download hosts.
- Its own code does not upload game files, audio, transcripts, word lists or settings.
- It uses Microsoft's ONNX Runtime, which contains Windows telemetry. Muteinous turns it off. See [ONNX Runtime telemetry](#onnx-runtime-telemetry-on-windows).

## Model downloads

Models are not included with Muteinous. A download needs approval for one exact set of files at one pinned revision. The developer-only [download command](download-command.md) requests explicit approval before starting downloads; the [download code](../src/muteinous/infrastructure/inference/models.py) refuses to run without a matching approval. The provisionally adopted context model is about 4.9 GB, and the diagnostic command can run it after it is installed and selected. There is no application screen yet.

Approved files are requested over HTTPS from `huggingface.co`, which may redirect to Hugging Face's content delivery hosts. The request names the pinned file and identifies the client as `muteinous`. As with any web request, Hugging Face and the networks in between can see your IP address, the time and what was requested. Muteinous adds no information about your games or files. Hugging Face handles this data under its [privacy policy](https://huggingface.co/privacy).

Downloaded files are checked against pinned SHA-256 digests and then reused offline. There are no automatic model updates.

The optional vgmstream r2168 archive is downloaded from its upstream GitHub release, with GitHub download-host redirects, only after approval. The request identifies the client as `muteinous`; GitHub and the networks in between can see your IP address, the time and what was requested. Muteinous adds no information about your games or files. GitHub handles this data under the [GitHub General Privacy Statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). Its use is optional and its acquisition limits are described in the [Wwise guide](wwise-reading.md#vgmstream-acquisition).

The `tokenizers` package, which reads the context model's tokenizer file, installs `huggingface_hub` and HTTP libraries such as `httpx2` and `hf-xet`. Muteinous does not import or call them: in a check with tokenizers 1.0.1 on Windows, loading a local tokenizer file and encoding text imported none of them. Network traffic was not captured.

## ONNX Runtime telemetry on Windows

Speech analysis uses two copies of Microsoft's ONNX Runtime: the `onnxruntime` package (1.32.0) and the copy inside `sherpa-onnx-core` (ONNX Runtime 1.28.2). Both contain a Windows event tracing (ETW) telemetry provider. Muteinous turns it off: it sets an internal ONNX Runtime test setting (`ORT_RUNNING_UNIT_TESTS=1`) that stops the `onnxruntime` package from registering its provider, and calls the runtime's disable function on both copies. In a local trace on one Windows PC, speech analysis emitted no telemetry events. A diagnostic trace session that starts or changes while Muteinous is running can turn telemetry back on for the `sherpa-onnx-core` copy until Muteinous next loads a speech model. Windows can collect any events that are emitted and send them to Microsoft, depending on your Windows diagnostic data settings (**Settings > Privacy & security > Diagnostics & feedback**). Microsoft handles that data under the [Microsoft Privacy Statement](https://go.microsoft.com/fwlink/?LinkID=824704); see also ONNX Runtime's [privacy notice](https://github.com/microsoft/onnxruntime/blob/v1.32.0/docs/Privacy.md).

This comes from inspecting the pinned Windows x64 binaries and from local event traces on one Windows PC on 2026-12-23. The binaries contain the Windows telemetry provider and show no networking library or collector address. Network traffic was not captured. The test setting is internal to ONNX Runtime and a new version could silently ignore it, so it has to be re-checked at each upgrade. Muteinous also sets `ORT_DISABLE_TELEMETRY=1`, which ONNX Runtime documents for its other telemetry system; the inspected Windows binaries do not read it. The linked notice also says official releases send telemetry over HTTPS through that other system; the inspected Windows x64 binaries showed no sign of this. The notice says Linux and macOS builds do send it that way, and documents `ORT_DISABLE_TELEMETRY=1` as a way to turn it off. Other platforms were not inspected.

## Data kept on your computer

Muteinous can read game installation folders, Windows registry entries and launcher files (on Linux and macOS, files in your home folder) to find installed games, and it reads your Windows region setting to choose default censorship settings. Scan and speech analysis results (including transcripts), settings, user-supplied keys for encrypted pak and IoStore content, and downloaded models are stored locally. Keys are kept in plain text in `archive-keys.json` under the app data root, scoped to the installation folder path; they are not encrypted at rest. Keys are not included in logs, errors, scan results or exports. Muteinous does not ship, look up or download keys. Delete `archive-keys.json` from the app data root to remove its saved keys (for all installations). See [encrypted pak and IoStore keys](diagnostic-command.md#encrypted-pak-and-iostore-keys).

If you choose a folder on a network share or mapped drive, Windows reads its files over that network. On Windows, automatic game discovery skips network locations on a best-effort basis; on Linux and macOS it does not detect network mounts.

## Outside Muteinous

These are not controlled by Muteinous:

- Downloading a release from GitHub is covered by the [GitHub General Privacy Statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).
- Installing the Python package yourself makes your package installer contact its package index.
- Windows security features such as SmartScreen and Smart App Control may send information about files to Microsoft to check their reputation.

## Questions and changes

Changes to this statement are visible in the repository history. To ask a question, [open an issue](https://github.com/heaje/muteinous/issues); issues are public.
