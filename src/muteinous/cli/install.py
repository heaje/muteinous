"""Plan, apply, verify, and restore an experimental game installation."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import assert_never

from muteinous.core.filtering.reevaluation import StaleReason
from muteinous.infrastructure.installation.errors import (
    InstallationError,
    InstallBlocked,
    RestoreBlocked,
)
from muteinous.infrastructure.installation.installer import (
    FileState,
    InstallationState,
    InstallationStatus,
    Installer,
)
from muteinous.infrastructure.installation.results import (
    BlockKind,
    ConfirmationKind,
    GuardReport,
)
from muteinous.infrastructure.installation.results import (
    WarningKind as GuardWarningKind,
)
from muteinous.infrastructure.platform.app_root import default_app_root
from muteinous.workflow.prepare import (
    LineBlock,
    PrepareRefusal,
    PrepareScope,
    RefusalKind,
    WarningKind,
    install_scope_of,
)
from muteinous.workflow.prepare_wwise import WwiseOptions
from muteinous.workflow.selection import select_lines
from muteinous.workflow.service import (
    InstalledUnknown,
    Review,
    SettingsRefused,
    UnsafeRoot,
    WorkflowCancelled,
    WorkflowService,
    roots_are_safe,
)


def _line_reason(reason: LineBlock) -> str:
    match reason:
        case LineBlock.UNALIGNED:
            return "word timing is not aligned"
        case LineBlock.UNDECIDED:
            return "a word needs a context decision"
        case LineBlock.NOT_ANALYZED:
            return "speech analysis is incomplete"
        case LineBlock.UNSUPPORTED_FORMAT:
            return "the audio is not a supported loose PCM/ADPCM WAV, Ogg Vorbis, Ogg Opus or MP3 file, an Ogg Vorbis sound in an uncompressed Unreal 3 package, an Ogg Vorbis sound in an Unreal 4 pak, supported audio directly inside a ZIP, P3A or VPK archive, a Wwise PCM/Vorbis sound, a PCM/MS ADPCM sound in a loose XACT wave bank, or an HCA sound in a loose SEAD bank or Unreal 4 pak"
        case LineBlock.WWISE_VORBIS_OFF:
            return "silencing compressed Wwise Vorbis is experimental and off; add --experimental-wwise-vorbis to try it"
        case LineBlock.OTHER_COPY:
            return "another copy of this sound in the game folder would keep the old words, or a short copy of it in a sound bank cannot be matched to one sound"
        case LineBlock.UNCHECKED_COPIES:
            return "some files in the game folder could not be checked for other copies of this sound"
        case LineBlock.ARCHIVE_UNUSABLE:
            return "the P3A archive holding the audio cannot be read, or is not a .p3a file the game would load"
        case LineBlock.MOD_CONFLICT:
            return "another archive, mod file or loose file also holds this sound, or an existing file or folder is in the way or cannot be checked"
        case LineBlock.LOAD_ORDER_UNCLEAR:
            return "the audio is inside a VPK archive and the game's own search-path files do not show clearly which files it loads first"
        case LineBlock.SIGNED:
            return "the archive holding the audio is signed or listed in a signature file, so a changed copy could not be trusted to load"
        case LineBlock.COMPRESSED_PACKAGE:
            return "the sound is in a compressed Unreal package, which cannot be changed without moving its contents"
        case LineBlock.SIGNED_PAK:
            return "the game's Unreal paks are signed, so a mod pak would be rejected"
        case LineBlock.ENCRYPTED_PAK:
            return (
                "the sound is in an encrypted Unreal pak entry, which cannot be changed"
            )
        case _:
            assert_never(reason)


def _stale_reason(reason: StaleReason) -> str:
    match reason:
        case StaleReason.SOURCE:
            return "scanned source files changed"
        case StaleReason.AUDIO_SETTINGS:
            return "audio censorship settings changed"
        case StaleReason.LANGUAGE:
            return "language rules or assessment changed"
        case StaleReason.EDITS_CHANGED:
            return "the required edits changed"
        case StaleReason.EDITS_UNKNOWN:
            return "the required edits cannot be compared"
        case _:
            assert_never(reason)


def _path_listing(paths: tuple[str, ...]) -> None:
    for path in paths[:10]:
        print(f"  {path}")
    if len(paths) > 10:
        print(f"  and {len(paths) - 10} more")


def _refusal(refusal: PrepareRefusal) -> None:
    match refusal.kind:
        case RefusalKind.NEEDS_RESCAN:
            print("Run diagnose again before planning or applying.")
        case RefusalKind.GAME_CHANGED:
            if refusal.paths:
                print(
                    "Files that could hold speech were added, changed or removed since the saved scan:"
                )
                _path_listing(refusal.paths)
                print(
                    "Run diagnose again before planning or applying. Restore also changes file times."
                )
            else:
                print(
                    f"The game changed: {refusal.detail or 'the scan no longer matches'}. Restore also changes file times, so scan again."
                )
        case RefusalKind.RESTORE_FIRST:
            print("An installation is active or incomplete. Run restore first.")
        case RefusalKind.NO_SPEECH_RESULTS:
            print("No saved speech results. Run diagnose again.")
        case RefusalKind.NOT_JUDGED:
            print(
                "Saved results do not contain a usable filtering review. Run diagnose again."
            )
        case RefusalKind.CHOICES_UNREADABLE:
            print(
                f"Saved choices cannot be read: {refusal.detail}. Repair them and run diagnose again."
            )
        case RefusalKind.AUDIO_DISABLED:
            print("Audio censorship is disabled. Enable it and run diagnose again.")
        case RefusalKind.STYLE_UNAVAILABLE:
            print(
                "The selected style is unsupported. Select silence censorship and run diagnose again."
            )
        case RefusalKind.UNKNOWN_LINE:
            print(f"Unknown line selector(s): {refusal.detail}")
        case RefusalKind.LINES_BLOCKED:
            print("These lines block installation:")
            for line in refusal.lines:
                print(
                    f"  {line.segment_id}: {', '.join(_line_reason(reason) for reason in line.reasons)}"
                )
            if refusal.paths:
                print("Could not check: " + ", ".join(refusal.paths[:10]))
            print(
                "Resolve them, use --leave-out ID or FILE, or use --leave-out-blocked."
            )
        case RefusalKind.STALE:
            print(
                "The review is out of date: "
                + ", ".join(_stale_reason(item) for item in refusal.stale)
                + ". Run diagnose again."
            )
        case RefusalKind.NOTHING_TO_CHANGE:
            print(
                "There are no censorable lines in the selected scope. Choose another line or run diagnose again."
            )
        case RefusalKind.NOT_ENOUGH_SPACE:
            print(
                f"Not enough space for preparation: {refusal.detail}. Free space and try again."
            )
        case RefusalKind.LINE_FAILED:
            print(
                f"Could not prepare line {refusal.line} ({refusal.cause}): {refusal.detail}. Check the file and run diagnose again."
            )
        case RefusalKind.STORAGE_UNAVAILABLE:
            print(
                f"Preparation storage is unavailable: {refusal.detail}. Check the app folder and try again."
            )
        case RefusalKind.FOLDER_UNREADABLE:
            print(
                f"These paths cannot be read: {', '.join(refusal.paths)}. Scanning again will not help until they can be read."
            )
        case _:
            assert_never(refusal.kind)


def _scope(review: Review, scope: PrepareScope, complete: PrepareScope) -> None:
    assert review.preview is not None
    print("Lines that will change:")
    if any(sid.startswith("p3a:") for sid in scope.changing):
        print(
            "Censored P3A sounds go into an added mod file when the game folder shows a usable mod route; otherwise the P3A archive is rewritten with only those sounds changed and its original is saved. No game has been confirmed to accept a rewritten archive or a mod file written by Muteinous."
        )
    if any(sid.startswith("zip:") for sid in scope.changing):
        print(
            "Censored sounds stored in a ZIP archive are written by rebuilding that archive with only those entries changed; the archive is replaced and its original is saved. No game has been confirmed to accept a rebuilt archive."
        )
    if any(sid.startswith("vpk:") for sid in scope.changing):
        print(
            "Censored sounds stored in a VPK archive go into an added mod folder when the game's own search-path file shows one; otherwise the archive is rewritten with only those entries changed and its original is saved. No game has been confirmed to accept either result."
        )
    if any(
        sid.startswith(("wem:", "bnk:", "pck:", "wwise-chain:"))
        and review.scan.audio[sid].native_encoding == "wwise-pcm"
        for sid in scope.changing
    ):
        print(
            "Censored Wwise PCM sounds are changed in place, and every copy found in the game folder is changed with them; each changed file's original is saved. Copies inside files of a kind Muteinous does not recognise are not found. No game has been confirmed to accept the result."
        )
    if any(
        review.scan.audio[sid].native_encoding == "wwise-vorbis"
        for sid in scope.changing
    ):
        print(
            "Compressed Wwise Vorbis sounds are silenced in place (experimental; no game has been confirmed to accept the result; a little audio around each word is also silenced)."
        )
    if any(sid.startswith("xwb:") for sid in scope.changing):
        print(
            "Censored XACT wave bank sounds are changed in place inside the bank; every identical copy found in loose wave banks in the game folder is changed with them, and each changed bank's original is saved. Copies stored differently (other encoding, loose audio files) are not found; no game has been confirmed to accept the result."
        )
    if any(
        sid.startswith(("sead:", "pak:"))
        and review.scan.audio[sid].native_encoding.startswith("sead-")
        for sid in scope.changing
    ):
        print(
            "HCA sounds in SEAD sound banks are silenced without re-encoding; identical copies found are changed with them or the line is refused; copies stored differently are not found; a little audio around each word (up to about 30 ms either side) is also silenced. EXPERIMENTAL: no game has been confirmed to accept the result."
        )
    for sid in scope.changing:
        audio = review.preview.line(sid).audio
        assert audio is not None and audio.instruction is not None
        ranges = ", ".join(
            f"{cut.start:g}-{cut.end:g}s" for cut in audio.instruction.cuts
        )
        print(f"  {sid}: {ranges}")
    if scope.blocked:
        print("Blocking lines:")
        for blocked in scope.blocked:
            print(
                f"  {blocked.segment_id}: {', '.join(_line_reason(item) for item in blocked.reasons)}; leave out with --leave-out ID or FILE, or use --leave-out-blocked"
            )
    print(f"Left out by choice: {len(scope.excluded)}")
    for sid in sorted(set(complete.changing) & scope.excluded):
        print(f"  {sid}: would otherwise be censored")
    recorded = install_scope_of(review, scope, complete)
    for reason, count in recorded.left_out_blocked:
        print(f"  left-out blocking lines, {_line_reason(LineBlock(reason))}: {count}")
    for warning in scope.warnings:
        match warning.kind:
            case WarningKind.LANGUAGE_UNVERIFIED:
                print(f"Warning: language is unverified for {', '.join(warning.ids)}")
            case WarningKind.LEFT_BY_LANGUAGE:
                print(
                    f"Warning: words were left because of language rules on {', '.join(warning.ids)}"
                )
            case WarningKind.UNREADABLE_FILES:
                print(f"Warning: unreadable files: {', '.join(warning.ids)}")
            case WarningKind.UNCHECKED_FOR_COPIES:
                print(
                    f"Warning: could not check for other copies of sounds in: {', '.join(warning.ids)}"
                )
            case _:
                assert_never(warning.kind)
    if recorded.partial:
        print("PARTIAL censorship")
    print(
        "Speech recognition can miss words; this never means the game has no other such words."
    )


def _report(report: GuardReport) -> None:
    for block in report.blocks:
        match block.kind:
            case BlockKind.UNSUPPORTED_SYSTEM:
                action = "Use a supported Windows system."
            case BlockKind.UNSUPPORTED_DRIVE:
                action = (
                    "Use a local NTFS drive."
                    if sys.platform == "win32"
                    else "Use a supported local drive."
                )
            case BlockKind.GAME_RUNNING:
                action = "Close the game and its launcher."
            case BlockKind.RUNNING_UNKNOWN:
                action = "Make sure process state can be checked, then retry."
            case BlockKind.GAME_UPDATED:
                action = "Restore and scan again before applying."
            case BlockKind.FOLDER_UNREADABLE:
                action = "Make these paths readable; scanning again will not help until then."
            case BlockKind.ADMINISTRATOR_RIGHTS:
                action = (
                    "Grant access yourself; Muteinous will not raise its own rights."
                )
            case BlockKind.FILE_READ_ONLY:
                action = "Make the files writable."
            case BlockKind.FILE_IN_USE:
                action = "Close programs using the files."
            case BlockKind.ACCESS_UNKNOWN:
                action = "Check access and retry."
            case _:
                assert_never(block.kind)
        print(
            f"BLOCKED {block.kind.value}: {block.message}; {action}"
            + (f" ({', '.join(block.items)})" if block.items else "")
        )
    for warning in report.warnings:
        match warning.kind:
            case GuardWarningKind.GAME_UPDATED_SINCE_INSTALL:
                print(
                    f"Warning: game files changed since installation: {', '.join(warning.items)}"
                )
            case _:
                assert_never(warning.kind)


def _confirmations(
    report: GuardReport, undo_command: str
) -> set[ConfirmationKind] | None:
    accepted: set[ConfirmationKind] = set()
    for item in report.confirmations:
        match item.kind:
            case ConfirmationKind.ANTI_CHEAT:
                text = f"Anti-cheat may be present ({', '.join(item.items)}); this may conflict with the game. Type accept to continue."
            case ConfirmationKind.UNPROVEN_LOADING:
                text = (
                    "Experimental: game acceptance and playback are unverified. "
                    f"To undo, run: {undo_command}. Type accept to continue."
                )
            case _:
                assert_never(item.kind)
        print(text)
        try:
            answer = input("> ")
        except EOFError:
            answer = ""
        if answer != "accept":
            print("Not accepted; nothing was changed.")
            return None
        accepted.add(item.kind)
    return accepted


def _quoted(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def _restore_command(folder: Path, app: Path, explicit_app: bool) -> str:
    command = f"python -m muteinous.cli.install restore {_quoted(folder)}"
    return f"{command} --app-root {_quoted(app)}" if explicit_app else command


def _summary(
    review: Review,
    selected: frozenset[str] | None,
    scope: PrepareScope,
    complete: PrepareScope,
) -> None:
    _scope(review, scope, complete)
    if selected is not None:
        chosen_no_edit = (
            selected
            - set(scope.excluded)
            - set(scope.changing)
            - {line.segment_id for line in scope.blocked}
        )
        if chosen_no_edit:
            print("Chosen lines with nothing to censor:")
            for sid in sorted(chosen_no_edit):
                print(f"  {sid}")


def _verify(
    status: InstallationStatus,
    folder: Path,
    installer: Installer,
    app: Path,
    models: Path,
    tools: Path,
) -> int:
    if status.state in {InstallationState.NONE, InstallationState.RESTORED}:
        print(
            "Nothing is installed."
            if status.state is InstallationState.NONE
            else "Installation is restored."
        )
        return 0
    print(f"State: {status.state.value}")
    print(f"Experimental: {'yes' if status.experimental else 'no'}")
    manifest = status.manifest
    assert manifest is not None
    scope = manifest.scope
    print(
        f"Recorded scope: changed={scope.lines_changed}; left out by choice={len(scope.excluded)}; left-out censorable={scope.left_out_with_match}; unverified language={scope.unverified_language}; left by language={scope.left_by_language}; unreadable={scope.unreadable_files}"
    )
    for reason, count in scope.left_out_blocked:
        print(f"Left out blocking lines ({_line_reason(LineBlock(reason))}): {count}")
    if scope.partial:
        print("PARTIAL censorship")
    attention = status.state is InstallationState.INCOMPLETE
    for item in status.files:
        print(f"{item.destination}: {item.state.value}")
        if (
            status.state is InstallationState.INSTALLED
            and item.state is not FileState.INSTALLED
        ):
            attention = True
        if item.state is FileState.INSTALLED and not item.original_available:
            print(f"Warning: saved original is missing for {item.destination}")
            attention = True
    _report(GuardReport(warnings=status.warnings))
    if status.state is InstallationState.INSTALLED:
        try:
            with WorkflowService(app, models, tools) as service:
                session = service.open(folder)
                check = session.installed_outdated(status)
        except (SettingsRefused, UnsafeRoot, OSError) as error:
            print(f"Cannot be shown to be current: {error}")
            attention = True
        else:
            if check.stale:
                print(
                    "OUT OF DATE: "
                    + ", ".join(_stale_reason(reason) for reason in check.stale)
                )
                attention = True
            if check.changed:
                print(
                    "Cannot be shown to be current: files that could hold speech changed since the saved scan:"
                )
                _path_listing(check.changed)
            messages = {
                InstalledUnknown.RESULTS: "Saved results or settings cannot be compared; run diagnose again.",
                InstalledUnknown.FILE_RECORD: "The saved scan has no record of the game's files (it may come from an earlier version); run diagnose again, then verify.",
                InstalledUnknown.FOLDER_UNREADABLE: "Part of the game folder cannot be read, so changes cannot be fully checked.",
                InstalledUnknown.SCAN_UNREADABLE: "The saved scan could not read more files than when censorship was applied.",
                InstalledUnknown.MANAGED_FILES: "One or more installed files are no longer as applied.",
            }
            for reason in check.unknown:
                print(messages[reason])
            if (
                check.stale
                or check.changed
                or (InstalledUnknown.MANAGED_FILES in check.unknown)
            ):
                print(
                    "To update, restore, scan again, and apply again. Nothing changes by itself."
                )
            if not check.current:
                attention = True
            else:
                print(
                    "Matches current settings and word lists for the chosen lines; no change found in files that could hold speech since the saved scan."
                )
                print(
                    "Not checked: changes that keep a file's size and time; files behind links or junctions; changes to other files such as text or configuration; and whether the game still loads the censored files."
                )
    return int(attention)


def _restore(folder: Path, installer: Installer, leave_changed: bool) -> int:
    try:
        return _restore_action(folder, installer, leave_changed)
    except KeyboardInterrupt:
        print("Restore interrupted.")
        _report_recovery_state(installer, folder)
        return 130
    except OSError as error:
        print(f"Restore failed: {error}")
        _report_recovery_state(installer, folder)
        return 1


def _restore_action(folder: Path, installer: Installer, leave_changed: bool) -> int:
    try:
        status = installer.verify(folder)
        if status.state in {InstallationState.NONE, InstallationState.RESTORED}:
            print(
                "Nothing is installed."
                if status.state is InstallationState.NONE
                else "Already restored."
            )
            return 0
        report = installer.check_restore(folder)
    except (InstallationError, InstallBlocked) as error:
        print(f"Restore cannot proceed: {error}")
        if isinstance(error, InstallBlocked):
            _report(error.report)
        return 1
    _report(report)
    if report.blocks:
        return 1
    unsafe = [
        item.destination
        for item in status.files
        if item.state in {FileState.CHANGED, FileState.MISSING}
        or (item.state is FileState.INSTALLED and not item.original_available)
    ]
    print("Will restore or remove:")
    for item in status.files:
        if item.state is FileState.INSTALLED and item.original_available:
            print(f"  {item.destination}")
    if unsafe:
        print(
            "Cannot restore these files (changed/missing or without a saved original): "
            + ", ".join(unsafe)
        )
        if not leave_changed:
            print("Use --leave-changed to leave them untouched and restore the others.")
            return 1
    print("Type restore to continue.")
    try:
        answer = input("> ")
    except EOFError:
        answer = ""
    if answer != "restore":
        print("Restore declined.")
        return 1
    try:
        result = installer.restore(folder, leave_changed_files=leave_changed)
    except RestoreBlocked as error:
        print(f"Restore is blocked: {error}")
        for path in error.report.left_unchanged:
            print(f"  {path}")
        return 1
    except (InstallationError, InstallBlocked) as error:
        print(f"Restore failed: {error}")
        return 1
    for path in result.left_unchanged:
        print(f"Left unchanged: {path}")
    print(
        "Restore complete."
        if result.complete
        else "Restore is incomplete; run restore again."
    )
    if result.complete:
        print(
            "Original contents are back. File times are not kept, so scan again with diagnose before the next apply."
        )
    return int(not result.complete)


def _report_recovery_state(installer: Installer, folder: Path) -> None:
    try:
        status = installer.verify(folder)
    except InstallationError, OSError:
        print("Could not verify installation state; run restore to check recovery.")
        return
    print(f"Installation state after interruption: {status.state.value}")
    if status.state is InstallationState.INCOMPLETE:
        print("Installation is incomplete; run restore.")


def _plan_or_apply(
    args: argparse.Namespace,
    folder: Path,
    app: Path,
    models: Path,
    tools: Path,
    installer: Installer,
) -> int:
    try:
        if args.action == "apply":
            status = installer.verify(folder)
            if status.state in {
                InstallationState.INSTALLED,
                InstallationState.INCOMPLETE,
            }:
                print("An installation is present or incomplete. Run restore first.")
                return 1
        with WorkflowService(
            app,
            models,
            tools,
            wwise_options=WwiseOptions(
                args.experimental_wwise_vorbis, args.ignore_unsearched_archives
            ),
        ) as service:
            session = service.open(folder)
            review = session.review()
            if review is None:
                if not service.durable:
                    print(
                        "This system does not save results, so plan and apply cannot work here. "
                        "Use Windows with a local NTFS app folder. "
                        + (service.saved_results_problem or "")
                    )
                    return 1
                print(
                    f"No saved results. Run python -m muteinous.cli.diagnose {_quoted(folder)} first."
                )
                return 1
            selection = select_lines(review, only=args.only, leave_out=args.leave_out)
            if selection.unknown:
                unreadable = {
                    str(Path(value).as_posix()).casefold()
                    for value in (
                        *review.scan.failures,
                        *review.scan.enumeration_failures,
                    )
                }
                for selector in selection.unknown:
                    normalized = selector.replace("\\", "/").casefold()
                    suffix = (
                        " (this file was one the scan could not read)"
                        if normalized in unreadable
                        else ""
                    )
                    print(f"Unknown selector {selector!r}{suffix}")
                return 2
            scope = session.scope(review, selection.exclude)
            if isinstance(scope, PrepareRefusal):
                _refusal(scope)
                return 1
            if args.leave_out_blocked and scope.blocked:
                excluded = selection.exclude | frozenset(
                    item.segment_id for item in scope.blocked
                )
                scope = session.scope(review, excluded)
                if isinstance(scope, PrepareRefusal):
                    _refusal(scope)
                    return 1
            complete = session.scope(review)
            if isinstance(complete, PrepareRefusal):
                _refusal(complete)
                return 1
            _summary(review, selection.chosen, scope, complete)
            if (
                args.ignore_unsearched_archives
                and any(
                    sid.startswith(("wem:", "bnk:", "pck:", "wwise-chain:"))
                    for sid in scope.changing
                )
                and any(
                    warning.kind is WarningKind.UNCHECKED_FOR_COPIES
                    for warning in scope.warnings
                )
            ):
                print(
                    "Warning: game archives were not searched for other copies of these sounds. The game may still play an unchanged copy."
                )
            if args.action == "plan":
                return int(bool(scope.blocked or not scope.changing))
            if scope.blocked:
                print("Resolve blocking lines or use --leave-out-blocked before apply.")
                return 1
            if not scope.changing:
                print(
                    "There are no censorable lines in this selection. Choose another line or run diagnose again."
                )
                return 1
            prepared = session.prepare(review, exclude=scope.excluded)
            if isinstance(prepared, PrepareRefusal):
                _refusal(prepared)
                return 1
            with prepared:
                print("Prepared files and time ranges:")
                for line in prepared.lines:
                    print(
                        f"  {line.segment_id} ({line.destination}): "
                        + ", ".join(
                            f"{start / line.pcm.rate:g}-{end / line.pcm.rate:g}s"
                            for start, end in line.ranges
                        )
                    )
                report = installer.check_apply(folder, prepared.plan)
                _report(report)
                if report.blocks:
                    return 1
                print("Type apply to continue.")
                try:
                    answer = input("> ")
                except EOFError:
                    answer = ""
                if answer != "apply":
                    print("Apply declined; nothing was changed.")
                    return 1
                undo_command = _restore_command(folder, app, args.app_root is not None)
                accepted = _confirmations(report, undo_command)
                if accepted is None:
                    return 1
                checked = session.check_prepared(prepared)
                if isinstance(checked, PrepareRefusal):
                    _refusal(checked)
                    return 1
                if checked:
                    print(
                        "Prepared plan became stale: "
                        + ", ".join(_stale_reason(item) for item in checked)
                        + ". Run diagnose again."
                    )
                    return 1
                installer.apply(folder, prepared.plan, confirmed=accepted)
                print("Installed successfully. This is experimental.")
                if prepared.plan.scope.partial:
                    print("PARTIAL censorship")
                print(
                    "To undo, run "
                    + _restore_command(folder, app, args.app_root is not None)
                    + "."
                )
                return 0
    except KeyboardInterrupt:
        if args.action == "apply":
            print("Apply interrupted.")
            _report_recovery_state(installer, folder)
        else:
            print("Interrupted.")
        return 130
    except SettingsRefused as error:
        print(f"Refused settings: {', '.join(error.reasons)}")
        return 2
    except UnsafeRoot:
        print("Refusing settings/model root inside the chosen folder.")
        return 2
    except InstallBlocked as error:
        _report(error.report)
        if error.recovery_needed:
            print("Installation may be incomplete; run restore.")
        return 1
    except (InstallationError, OSError, WorkflowCancelled) as error:
        print(f"Apply failed or was interrupted: {error}")
        try:
            if installer.verify(folder).state is InstallationState.INCOMPLETE:
                print("Installation is incomplete; run restore.")
        except InstallationError, OSError:
            print("Check installation state and run restore if it is incomplete.")
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("plan", "apply", "verify", "restore"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--app-root", type=Path)
    parser.add_argument("--models-root", type=Path)
    parser.add_argument("--tools-root", type=Path)
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--leave-out", action="append", default=[])
    parser.add_argument("--leave-out-blocked", action="store_true")
    parser.add_argument("--leave-changed", action="store_true")
    parser.add_argument("--experimental-wwise-vorbis", action="store_true")
    parser.add_argument("--ignore-unsearched-archives", action="store_true")
    args = parser.parse_args(argv)
    if args.action not in {"plan", "apply"} and (
        args.only
        or args.leave_out
        or args.leave_out_blocked
        or args.experimental_wwise_vorbis
        or args.ignore_unsearched_archives
    ):
        parser.error("selection and Wwise options are only for plan and apply")
    if args.action != "restore" and args.leave_changed:
        parser.error("--leave-changed is only for restore")
    folder = args.folder.expanduser().resolve()
    if not folder.is_dir():
        print(f"Not an existing directory: {folder}")
        return 2
    app = (args.app_root or default_app_root()).expanduser().resolve()
    models = (args.models_root or app).expanduser().resolve()
    tools = (args.tools_root or app).expanduser().resolve()
    if not roots_are_safe(folder, app, models):
        print("Refusing settings/model root inside the chosen folder.")
        return 2
    installer = Installer(app)
    if args.action == "verify":
        try:
            status = installer.verify(folder)
            return _verify(status, folder, installer, app, models, tools)
        except KeyboardInterrupt:
            print("Interrupted.")
            return 130
        except (InstallationError, InstallBlocked) as error:
            print(f"Cannot verify installation: {error}")
            return 1
    if args.action == "restore":
        if not sys.stdin.isatty():
            print("Restore needs an interactive terminal.")
            return 2
        return _restore(folder, installer, args.leave_changed)
    if args.action == "apply" and not sys.stdin.isatty():
        print("Apply needs an interactive terminal.")
        return 2
    return _plan_or_apply(args, folder, app, models, tools, installer)


if __name__ == "__main__":
    sys.exit(main())
