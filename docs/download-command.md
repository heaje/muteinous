# Developer download command

From a checkout after `task setup`, run:

```powershell
.venv\Scripts\python.exe -m muteinous.cli.download
```

The command reports the three required models and optional vgmstream r2168,
including their purpose, pinned version, source, licence/notes, download and
storage sizes, and current state. Listing downloads nothing.
To approve and download the listed items:

```powershell
.venv\Scripts\python.exe -m muteinous.cli.download --approve
```

One approval covers the listed items for this invocation only, including
selecting the models. Use `--no-audio-tool` to leave out vgmstream. Downloads
are staged and checked against pinned sizes and SHA-256 digests; installed
models can be reused offline. Model free space is checked up front for the
required models together. Progress is reported overall and per item; Ctrl+C
cancels.

Use `--app-root`, `--models-root` or `--tools-root` to select storage roots.
Their defaults are the same as `diagnose`.

Exit status: 0 means all required models are installed (or a listing found
nothing required missing); 1 means a required model is missing, approval was
refused, or a download or storage operation failed; 2 means unusable roots or
bad arguments; 130 means Ctrl+C.

An installed check is a quick inventory and size check. Same-size corruption is
found when that model is next verified for use. A damaged installed copy is
reported with its folder, not repaired or deleted; delete the folder yourself
and run the command again. If the model selection file, `active-models.json`,
cannot be read, every model is reported as damaged with that file's path and no
model is downloaded; delete the file and run the command again. Installed
models are kept and are selected again after approval. A different selected
revision is reported, but there is no model update or notification flow. The
optional audio tool can fail or be omitted without blocking required models;
locating an existing vgmstream copy is not offered. This command has only been
tested with synthetic
files and a fake transport; no real model or tool download was run. There is no
application screen yet: screen work is on hold pending design #485, so issue
#458 remains open.

## Using the service

The future screen can use `DownloadService.report()` to present inventory and
state, `report.approve(include_optional)` to create a one-call approval, and
`download(approval, cancelled=, progress=)` to perform the work. The typed
`Result` exposes `ready`, `outcome` and per-item `items`; this service does not
decide when to ask for approval.
