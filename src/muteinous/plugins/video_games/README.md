# Video-game plugin

The video-game plugin is responsible for finding installed games and, eventually, understanding their files so Muteinous can work with their audio and text. It uses information from game launchers and the files themselves rather than a maintained list of supported game titles.

Today, this package implements installation discovery, a small optional file-format check, and installation-wide scans for standalone AST, PCM and compressed WAV, standalone MP3, WAVC-wrapped Interplay ACM, Ogg Vorbis/Opus, and Wwise WEM in loose files, banks, and packages, supported audio entries in ZIP archives, plus XACT, FSB, FMOD, ISACT and SEAD banks. Audio format detection uses file content first and suffix as fallback. Separate explicitly submitted local speech-analysis jobs and validated scan/speech bundle persistence with restart/reuse are implemented for supported occurrences; see [speech recognition](../../../../docs/speech-recognition.md) and [persistence](../../../../docs/scanning.md#explicit-persistence-and-restart-55). See [Ogg and WAVC reading](../../../../docs/ogg-wavc-scanning.md), [MP3 and compressed WAV](../../../../docs/mp3-adpcm-reading.md), [Wwise reading](../../../../docs/wwise-reading.md), [XWB reading](../../../../docs/xwb-reading.md), [ZIP reading](../../../../docs/zip-reading.md), and [FMOD, FSB, ISACT and SEAD reading](../../../../docs/fmod-isact-sead-reading.md) for format behavior and limits. Real scan restart/reuse was checked in #103. Real speech restart/reuse was accepted from one bounded, aggregate-only Windows run, closing [#159](https://github.com/heaje/muteinous/issues/159) on 2026-12-19; that run does not establish atomic source snapshots, power-loss durability, broad game coverage or human-reference qualification ([evidence and limits](../../../../docs/verification-evidence.md#issue-159)). Automatic comprehensive speech assessment, filtering, other native audio formats, reconstruction and installation of modified files remain outside implemented scope.

VPK directory archives are also read for supported audio entries, with sibling
chunk dependencies verified during scans and speech analysis. Generic Unreal
`.pak` archives are independently read for supported audio entries; patch-pak
overrides and deletion records are not combined across archives. See the [VPK
reading guide](../../../../docs/vpk-reading.md) and [Unreal pak reading
guide](../../../../docs/unreal-pak-reading.md). Synthetic tests do not
establish behavior on real archives.

Supported VPK audio can also be censored during CLI preparation. A shared
`custom/*` route adds a file under `custom/muteinous/`; absent that, a clean
earlier plain-folder route adds the file directly under that folder. If neither
route is available and clean, the affected VPK is rewritten. See the
[VPK writing guide](../../../../docs/vpk-reading.md#writing-censored-audio-back).
No real archive has been tested or game acceptance confirmed.

CLI preparation can censor silence in loose mono or stereo Ogg Vorbis files
without re-encoding. Inline Vorbis in uncompressed UE3 packages can also be
censored: same-offset, same-length sound replacements are checked in a staged
package, and the original package is saved for Restore. Compressed packages,
uncoupled identical sound copies, or any unreadable or potentially
audio-bearing unreadable Unreal package block all UE3 lines. UE4 `.pak` supports
loose `.ogg` entries, cooked inline-Ogg `SoundWave` files, and eligible SEAD HCA
sounds. IoStore and P3A
Vorbis remain unwritable; direct ZIP and VPK Vorbis entries are supported
through their existing archive routes. Synthetic tests only; no
game acceptance, including package-hash behavior, is verified. See the
[Ogg writing guide](../../../../docs/ogg-wavc-scanning.md#writing-censored-ogg-vorbis)
and [UE3 writing guide](../../../../docs/unreal-package-reading.md#writing-censored-audio-back).

UE4 `.pak` preparation supports loose `.ogg` entries and cooked `SoundWave`
files with inline Ogg. It adds a sibling `_muteinous_999_P.pak` and leaves
source paks unchanged; Restore removes the added mod pak. Signed paks and
encrypted entries still block; encrypted indexes also block, except for SEAD
sounds when the user supplies the archive key (the mod pak is then unencrypted).
Unsafe copies or version conflicts, unreadable or possibly-audio entries, and
IoStore block every pak line. This can make a whole game's lines
unwritable. Other pak audio, including Opus and non-SEAD bank formats, is
unsupported. Patch-pak override,
legacy-version compatibility, unsigned-pak acceptance, and game acceptance are
unverified; tests use synthetic paks only. See the
[UE4 pak writing guide](../../../../docs/unreal-pak-reading.md#writing-censored-audio-back).

P3A archives are read in place and supported audio entries, including banks,
are passed to existing readers; nested archives are refused. See the
[P3A reading guide](../../../../docs/p3a-reading.md). No app screen uses this
reader yet; eligible direct P3A Ogg Opus entries can also be censored through an
added mod archive, with loader acceptance still unverified.

Staged vgmstream banks reuse the first decode for counting when that sound is
needed and batch bounded sequential sound ranges where possible. Failures and
incomplete batches retain the individual-sound fallback; see the
[bank-reading guide](../../../../docs/fmod-isact-sead-reading.md).

UE3 package `SoundNodeWave` PC audio is read in place when supported, and
chained Wwise streams are listed as separate sounds. See the [UE3 package
guide](../../../../docs/unreal-package-reading.md) and [Wwise reading and
writing guide](../../../../docs/wwise-reading.md). CLI preparation can censor
already-uncompressed 16-bit PCM Wwise media; other encodings and archive copies
remain refused, and `other-copy` or `unchecked-copies` can block lines. See the
[Wwise writing section](../../../../docs/wwise-reading.md#writing-censored-audio-back).
No app screen uses these readers yet.

CLI preparation can also censor eligible loose XACT wave-bank entries stored
as PCM 8/16-bit or Microsoft ADPCM. Loose-bank duplicate copies must all be
selected; unreadable or recognized archive/bundle content blocks XWB lines.
There is no mod route, and game acceptance is unverified. See the
[XWB writing guide](../../../../docs/xwb-reading.md#writing-censored-audio-back).

CLI preparation also supports experimental in-place silence censorship of
eligible SEAD HCA sounds in loose banks and Unreal pak entries. Loose banks use
the shared installer and Restore; pak entries go in a sibling mod pak, leaving
source paks unchanged. Unsupported codecs/layouts, unsafe copies, and
unsearchable archives are refused. No game has been confirmed to accept
Muteinous output. See the [SEAD writing guide](../../../../docs/fmod-isact-sead-reading.md#writing-censored-audio-back).

CRAF archives are searched in place for SEAD banks; see the
[CRAF reading guide](../../../../docs/craf-reading.md). No app screen uses this
reader yet.

FBQ archives are read in place and supported audio entries, including banks,
are passed to existing readers; nested archives are refused. See the
[FBQ reading guide](../../../../docs/fbq-reading.md). No app screen uses this
reader yet.

Headerless Opus packet clips and detected mono/stereo IMA ADPCM are read from
recognized loose files by byte offset. ADPCM counts toward read coverage and
the existing mostly-unread report. Varied unread packet chains, complete
variant clips, aligned short clips of at least three packets with a read-clip
TOC byte, and recognized files with less than half of their bytes covered
by Opus clips, ADPCM sounds and padding are reported as scan failures. See the
[Opus packet reading guide](../../../../docs/opus-packet-reading.md) and the
[ADPCM reading guide](../../../../docs/xbox-adpcm-reading.md). No app screen
uses this reader.

Unreal IoStore `.utoc` indexes and `.ucas` partitions are also read for
supported audio entries. Chunks without directory paths are ignored, and
containers without a file-name index produce quiet skipped notes; encrypted
IoStore containers with no file-name index, newer versions, and cross-partition
chunks remain unsupported. Encrypted IoStore containers with an index can use
the per-installation key; see the [IoStore reading guide](../../../../docs/unreal-iostore-reading.md#encrypted-containers-404).
Encrypted pak indexes and entries use the same stored key; see the [pak reading guide](../../../../docs/unreal-pak-reading.md). See the
[IoStore reading guide](../../../../docs/unreal-iostore-reading.md) and the
[#352 reporting amendment](../../../../docs/architecture/decisions-amendments-december.md#amendment-2026-12-29-quiet-skipped-notes-for-two-expected-unreal-cases-352).
`.sab` files recognized as `YS7_SAI` tables also get a quiet skipped note. No
user interface uses these readers; `muteinous diagnose` prints skipped notes.

## Finding games

| Source | Windows | Linux | macOS |
| --- | --- | --- | --- |
| Steam | Implemented | Implemented | Implemented |
| Epic Games Launcher | Implemented | Unavailable | Implemented |
| GOG | Implemented | Implemented (GOG's own installers in the default folder only) | Unavailable |
| Manually selected folder | Implemented | Implemented | Implemented |

The table describes implemented discovery methods, not verified game compatibility. Automatic discovery has simulated-launcher coverage. Linux and macOS discovery is tested only with synthetic records; no real Linux or macOS launcher has been checked. During [#79's limited real Windows validation](../../../../docs/wav-scanning.md#real-installation-validation-2026-11-30-local-only), discovery matched four maintainer-confirmed original roots in one Steam library to launcher records (0.02 s). A later read-only validation on one Windows machine (2026-12-09, [#103 evidence](https://github.com/heaje/muteinous/issues/103#issuecomment-7574858101)) found Steam (43), GOG (2) and, after the current-launcher support in [#137](https://github.com/heaje/muteinous/issues/137), Epic (2) candidates from actual registry and launcher records with no issues. Automatic discovery refuses UNC paths and mapped network drives under [#139](https://github.com/heaje/muteinous/issues/139); manual selection remains available. Linux and macOS network mounts are not detected.

Manual folder selection works without a launcher, so users can locate games that automatic discovery misses.

### How automatic discovery works

1. Ask each built-in store provider for installation locations using the current operating system's launcher information.
2. Check the reported directories and collect their names, locations and sources.
3. On Windows, refuse UNC paths and mapped network drives, including candidate paths whose links target network locations. Link targets are read without following links and checked before walking farther. Then combine remaining installation candidates when their resolved directories match. Steam library folders are also matched by resolved directory, so different spellings of the same library are recognized as one. If a folder cannot be resolved, compare its recorded spelling exactly, without case folding; an unresolvable stale entry stays a separate candidate. Linux and macOS network mounts are not detected.
4. Return the candidates along with any problems encountered.

A **candidate** is a possible game installation. An available candidate has an existing directory; it is not necessarily complete, playable or compatible with Muteinous. A recorded installation folder that is missing or inaccessible may be returned as a candidate with `missing` or `inaccessible` availability. However, automatic discovery reports an issue and omits the candidate if it cannot safely inspect a path component before resolving the folder.

Not having a launcher installed is normal for supported automatic sources and does not add a discovery issue. For example, an absent Epic metadata folder, GOG registry key or default Linux folder, or Steam root or library list produces no issue. A stale Steam registry value pointing to a missing root is treated the same way. A store without a supported source on the current platform reports a single “unavailable” issue; manual folder selection still works.

An issue means discovery found launcher data that needs attention: unreadable or malformed metadata, invalid paths, oversized values, or a refused network location. This includes a Steam library listed in Steam's library list whose folder is gone (for example, on an unplugged local drive). An Epic installation marked incomplete by its launcher is also reported.

Discovery reads launcher information, not game content. It does not start the launcher or change any files. A separate, explicit user action is needed for scanning; it is documented in [installation scanning](../../../../docs/scanning.md).

### Where installation information comes from

Launchers keep small records of installed games. Each provider understands its own launcher's record format and locations.

| Store | Windows | Linux | macOS |
| --- | --- | --- | --- |
| Steam | Registry and conventional Program Files locations; library lists (`libraryfolders.vdf`) and records (`appmanifest_*.acf`). | `~/.local/share/Steam`, `~/.steam` roots, `~/snap/steam/common/.local/share/Steam`, `~/.snap/data/steam/common/.local/share/Steam`, and `~/.var/app/com.valvesoftware.Steam/.local/share/Steam`; same library lists and records. | `~/Library/Application Support/Steam`; same library lists and records. |
| Epic | Registry `AppDataPath` (HKCU then HKLM); if absent, legacy ProgramData folder; reads legacy `.item` and current `installations.jsonl`. | Unavailable; third-party launchers are not read. | Legacy `~/Library/Application Support/Epic/EpicGamesLauncher/Data` and current `~/Library/Application Support/com.epicgames.eglv2`. |
| GOG | Paths and display names from the Windows Registry under `Software\GOG.com\Games`. | Direct children of `~/GOG Games` with `gameinfo`; default folder only. | Unavailable. |

Steam checks the current-user `SteamPath` and machine-wide `InstallPath` values, and looks for its library list in `config/` before falling back to `steamapps/` if the first file is absent. Both modern and older library-list layouts are supported.

The Windows Registry is a database of system and application settings. Steam, Epic, and GOG discovery check both 32-bit and 64-bit registry views, using the current-user and machine-wide sections where applicable. These are best-effort searches, not a guarantee that all launcher versions register installations this way.

## A lightweight look at game files

After finding a candidate, the caller can optionally run a **probe**: a quick look at a small sample of files. This is separate from discovery, and is not a full scan.

The current probe checks for the four-byte `STRM` signature, a possible indication of the AST audio format. Finding it is a reason to investigate further, not proof that Muteinous can read or modify the file. Not finding it does not prove that the game contains no AST files.

### Example

These Python functions are intended for developers integrating the plugin, not a finished user interface.

```python
from pathlib import Path

from muteinous.plugins.video_games.discovery import (
    discover_installations,
    probe_installation,
    select_folder,
)

result = discover_installations()
for candidate in result.candidates:
    print(candidate.name, candidate.path, candidate.availability)
for issue in result.issues:
    print(issue)

# Alternatively, choose a folder directly.
manual = select_folder(Path.home() / "My Game")
for candidate in manual.candidates:
    if candidate.availability == "available":
        probe = probe_installation(candidate)
        print(probe.ast_signature, probe.truncated)
```

A result's `issues` describes problems encountered. A true `truncated` flag indicates that limits or skipped work left the result incomplete; a false flag is not a guarantee of exhaustive coverage.

## Code organization

| File or package | Responsibility |
| --- | --- |
| [`discovery/service.py`](discovery/service.py) | Coordinates discovery and manual folder selection. |
| [`discovery/models.py`](discovery/models.py) | Defines candidates, results and cancellation types. |
| [`discovery/context.py`](discovery/context.py) | Keeps track of candidates, duplicate paths, errors, cancellation and shared resource limits for one discovery operation. |
| [`discovery/providers/`](discovery/providers/) | Contains the Steam, Epic and GOG implementations and their common interface. |
| [`discovery/probe.py`](discovery/probe.py) | Performs the optional, store-independent file check. |
| [`discovery/_registry.py`](discovery/_registry.py) | Tracks registry reads against the discovery operation's limits. |
| [`formats/audio/wem.py`](formats/audio/wem.py) | Reads loose Wwise WEM and media in Wwise banks/packages through the optional vgmstream decoder. |
| [`formats/audio/xwb.py`](formats/audio/xwb.py) | Lists and decodes Microsoft XACT wave-bank entries with PyAV. |
| [`formats/containers/xwb.py`](formats/containers/xwb.py) | Parses bounded XACT wave-bank tables. |
| [`formats/audio/fsb.py`](formats/audio/fsb.py) | Locates FSB and FMOD bank subsongs for vgmstream. |
| [`formats/audio/isb.py`](formats/audio/isb.py) | Stages ISACT banks for vgmstream. |
| [`formats/audio/sead.py`](formats/audio/sead.py) | Locates and stages supported SEAD banks for vgmstream. |
| [`formats/audio/vpk.py`](formats/audio/vpk.py) | Claims and reads audio entries from VPK directories and sibling volumes. |
| [`formats/containers/vpk.py`](formats/containers/vpk.py) | Parses bounded VPK directory trees without extracting files. |
| [`formats/containers/zip_writer.py`](formats/containers/zip_writer.py) | Rebuilds ZIP archives with censored audio entries. |
| [`scanning/volumes.py`](scanning/volumes.py) | Opens numbered sibling volumes through stable source checks. |

Two reusable modules live outside the plugin: [`environment.py`](../../infrastructure/platform/environment.py) identifies the current OS, [`windows_registry.py`](../../infrastructure/platform/windows_registry.py) reads bounded text values from the Windows Registry, and [`windows_drives.py`](../../infrastructure/platform/windows_drives.py) identifies mapped network drives. Windows-only adapters are imported only on Windows by discovery.

### Adding another store

Each store owns its metadata formats and platform-specific locations. The coordinator does not need to know how a store finds its games.

- Implement the small [`InstallationProvider`](discovery/providers/base.py) interface and its `discover(state)` method.
- Use the shared discovery context to report installations, errors and resource consumption. Keep Windows-specific behavior inside the provider's Windows path and report unsupported platforms without stopping other providers.
- Register the provider in [`providers/__init__.py`](discovery/providers/__init__.py) and add tests using small, artificial launcher records.

Providers can accept alternate metadata sources for testing. Split platform-specific code into additional modules only when the implementation becomes complex enough to benefit from it. There is no separate external store-plugin API.

## Safety and responsiveness

Finding games should be inexpensive and should leave the original installation untouched. Neither discovery nor the probe writes to games or launcher metadata, hashes or decodes game content, or runs speech recognition. On Windows, automatic launcher-derived discovery refuses UNC and mapped network locations before filesystem probes, including best-effort checks of link targets along candidate paths; Linux and macOS network mounts are not detected. Users may still manually select a network folder. On one machine, read-only verification on 2026-12-10 found mapped Z: reported DRIVE_REMOTE (4) and fixed C: reported 3. The maintainer mapped Z:; network traffic was not captured, so this is not proof of no server contact.

The following are provisional limits, chosen to keep browsing lightweight rather than to define game compatibility. They will be revisited using measurements from real installations.

| Operation | Current limit |
| --- | --- |
| Discovery entries and records | 4,096 across all providers |
| Individual metadata file | 1 MiB |
| Individual registry value | 64 KiB |
| Total metadata read | 16 MiB across all providers |
| Probe | 128 entries, in the root and up to two subdirectory levels |
| Probe file read | Four bytes per ordinary file |

File reads may request one additional byte to detect overflow, including one possible final byte beyond the aggregate budget. Directory enumeration may obtain one extra entry to detect truncation. Registry reads use a fixed-size buffer; oversized values are rejected rather than retried with a larger allocation, unsupported value types are rejected, and failures with an unknown transfer size count against the budget.

Metadata files and their immediate parent directories must be ordinary filesystem objects. Invalid paths, explicit parent traversal and Windows device or reserved names are refused. The probe skips symbolic links, Windows reparse points (such as junctions) and special files, including a linked probe root.

The two discovery entry points, `discover_installations()` and `select_folder()`, and the `probe_installation()` probe accept a cancellation callback. Cancellation stops between bounded operations and raises `DiscoveryCancelled` instead of returning a partial result. A blocked operating-system call cannot be interrupted by this mechanism.

## Known limitations

- Nonstandard launcher locations may be missed, including Epic's relocated PCB-mode metadata.
- Link-target checks are best-effort and do not eliminate check/open races. Network drives/mounts are still not detected on Linux and macOS (the Windows refusal does not apply there).
- Unreadable reparse points, such as cloud-file placeholders, are not classified as links.
- The file checks do not guarantee protection against every ancestor link or a file changing between inspection and opening. Operating-system read-ahead is outside the application's byte limits.
- #103 added read-only Windows Steam, GOG and current-launcher Epic evidence after #79. Other machines, launcher versions, installation layouts and profiles remain unverified; see #103's closure for cases the maintainer elected not to pursue.
- Custom GOG install folders on Linux, and games installed by third-party launchers, are not found; choose the folder. Steam's own tools (runtimes, compatibility tools) are listed like other installations, since filtering them would need a title list (D132). Linux and macOS discovery is tested only with synthetic records; no real launcher there has been checked.
- Installing stays Windows only. Explicit installation scanning is documented in [installation scanning](../../../../docs/scanning.md); local real WAV scans and CPU speech runs provide limited evidence, not broad game coverage or human-verified recognition/timing; see [#103](https://github.com/heaje/muteinous/issues/103) and [#104](https://github.com/heaje/muteinous/issues/104).

## Testing

The [discovery tests](../../../../tests/unit/plugins/video_games/test_discovery.py) create small synthetic launcher records and game directories instead of relying on actual games. They cover parsing, path checks, duplicate candidates, cancellation, read-only behavior, limits and probing.

Windows tests simulate registry views, drive-type responses and the responses of the native Windows Registry API, including Steam's conventional Program Files fallback. UNC and mapped-drive refusal is tested without accessing network locations. The bounded reader is tested with in-memory data, including missing, oversized and malformed values. Tests must never create, modify or delete actual Windows Registry keys or values, even temporarily.

From the repository root, after following the [development setup](../../../../docs/development.md):

```powershell
task.cmd test -- tests/unit/plugins/video_games/test_discovery.py
```

On Linux or macOS, run only the portable tests:

```sh
task test -- -m portable tests/unit/plugins/video_games/test_discovery.py
```

See the [testing guide](../../../../docs/testing.md) for the full validation procedure. Revision-specific results and outstanding verification are recorded in [issue #51](https://github.com/heaje/muteinous/issues/51) and [PR #57](https://github.com/heaje/muteinous/pull/57).

## Further reading

- [Project architecture and decisions](../../../../docs/architecture/decisions.md) (especially D132, D133, D137 and D138): the rationale for generic discovery, provisional evidence and explicit scanning.
- [Steam client data format](https://reverseengineering.wiki/index.php/Format:Steam_client_data_files) and [SKIF library discovery implementation](https://github.com/SpecialKO/SKIF/blob/master/src/stores/Steam/steam_library.cpp): Steam manifest and library-list formats and locations.
- [Observed launcher metadata layouts](https://github.com/VantaCode420/SmartHdrManager/blob/main/Library.cs): examples of Steam and GOG registry information and Epic manifest fields.
- [Epic's launcher documentation](https://dev.epicgames.com/documentation/en-us/unreal-engine/multiple-launcher-unreal-engine-installs): normal and relocated metadata locations.
- [Steam locations on Linux and macOS](https://github.com/WilliamVenner/steamlocate-rs/tree/HEAD/src/locate) and [Linux locations and Flatpak mapping](https://github.com/Matoking/protontricks/blob/master/src/protontricks/steam.py).
- [Legacy Epic macOS folders](https://github.com/FriendsOfGalaxy/galaxy-integration-epic/blob/master/src/consts.py) and a [user report of current macOS `installations.jsonl`](https://forums.unrealengine.com/t/2884076).
- [GOG default Linux folder](https://support.gog.com/hc/en-us/articles/213148105-How-do-I-download-my-purchased-items) and the [`gameinfo` file](https://wiki.gnome.org/Design(2f)Playground(2f)Games(2f)GOGGames.html).
- [Microsoft's RegQueryValueExW documentation](https://learn.microsoft.com/windows/win32/api/winreg/nf-winreg-regqueryvalueexw): the native API used for fixed-buffer registry reads.
