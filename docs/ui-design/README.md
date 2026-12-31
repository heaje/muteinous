# Muteinous desktop UI design

**Status:** Design reference for the first version; the desktop application is
not implemented. Architecture decisions and their amendments govern whenever
this presentation design differs from them.

See the [interactive prototype](prototype.html) (open the file in a browser).
It is simulated: its controls do not run scans, download models, play game
audio, or change game files.

Origin: based on the phase_1 UI prototype for the maintainer's earlier private
app, published under Apache-2.0 with permission in the
[desktop UI design amendment (#479)](../architecture/decisions-amendments-december.md#amendment-2026-12-30-desktop-ui-design-479).

## Screens and flow

The shared navigation leads to **Home**, **Games**, **Settings**, and **Help**.
Home is also the launch destination. Selecting a game opens its page; selecting
a folder adds a candidate but does not scan it.

The game page guides the user through four steps:

1. **Scan** — inspect the selected installation only after an explicit request.
2. **Filtering** — choose the level and supported voice treatment.
3. **Close calls** — optionally review ambiguous context-model decisions.
4. **Summary** — inspect the proposed scope and explicitly choose **Apply**.

The game page also links to **All found lines**, which is not shown by default.
It can be opened from Close calls. **Remove censoring** is a separate,
confirmed action; it is not another name for Apply or an automatic rollback.

Settings has four categories: **Filtering defaults**, **Processing**,
**Tools & downloads**, and **Diagnostics**. Help is a navigation destination.
Long-running blocking work uses a progress screen with a safe Stop request.

## Home, discovery, and game selection

Home presents games found from Steam, Epic, and GOG, plus **Choose a folder**.
Automatic discovery can add known candidates as it runs. A discovery failure or
incomplete result must not erase already-known entries and must be distinguishable
from a completed search that found nothing.

Choosing a folder explicitly adds one candidate. It does not launch a
comprehensive scan; the user starts that from the selected game's Scan step.
Neither opening a game nor merely selecting it initiates a scan. See
[D137–D138](../architecture/decisions.md) and [#457](https://github.com/heaje/muteinous/issues/457).

The game page reports concrete detection facts and missing prerequisites rather
than promising support or successful in-game behavior. A prior scan can be
offered for reuse only when its compatibility can be established; uncertainty
is not a confirmed mismatch. The UI should never imply that scan counts prove
complete game coverage.

Coverage distinguishes known unsupported language from unknown language. Lines
known to be in another language are skipped and reported. Lines with unknown
language are still filtered using English rules and reported as unverified.
Both are warnings, not proof of full coverage
([D51–D57](../architecture/decisions.md), [D182](../architecture/decisions.md)).

## Models and optional decoder

Model downloads require clear size and license information and user consent.
The three model artifacts are:

| Model | Approximate download | What it enables |
| --- | ---: | --- |
| Speech recognizer | 661 MB | Speech detection and transcription |
| Word aligner | 378 MB | Locating recognized words in time |
| Context model, Phi-4-mini | 4.92 GB | Context-based decisions and review |

Without the recognizer or aligner, a scan cannot analyze speech. Without the
context model, scanning can proceed but context decisions, the line-list
decisions, and Apply are unavailable. The filtering workflow requires the
context model; it is not an optional bypass for unresolved inference
([D176](../architecture/decisions.md), [#458](https://github.com/heaje/muteinous/issues/458)).
Speech recognition and context judgment run on CPU only; the
[CPU-only amendment](../architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu)
controls.

When a scan reaches audio that needs the optional external **vgmstream**
decoder, ask for permission before obtaining it. If declined, identify affected
files as not covered rather than implying they were inspected. Its approved
use is provisional and Windows x64 only; the dated
[vgmstream amendments](../architecture/decisions-amendments-december.md#amendment-2026-12-23-use-the-official-vgmstream-r2168-release-for-wwise-reading-64)
control the exact scope and rights constraints
([D169](../architecture/decisions-governance.md#d169--approved-external-tool-acquisition-selection-and-lifecycle)).

## Filtering and examples

Filtering offers **Light**, **Moderate**, or **Strict**, a **Censor voices**
switch, and the supported voice style. Until style qualification is complete,
**Silence** is the only selectable style ([#246](https://github.com/heaje/muteinous/issues/246)).

**Examples from this game** stays hidden until the user asks to show it. It
contains suggested actual scanned lines, with matched words masked and a
spoiler warning; no speaker, chapter, or place is shown. Playback uses the
shared preview path, playing verified original audio and a temporarily censored
copy; it is not a bundled or pre-recorded sample and does not show that the game
will accept an installed change ([D146](../architecture/decisions.md),
[D182](../architecture/decisions.md)).
Global and per-game word lists, presets, and settings are part of the
first-version scope in [#461](https://github.com/heaje/muteinous/issues/461).

## Close calls

Close calls are optional. They show context-model decisions whose confidence
is below **0.5** and which matter at the chosen filtering level
([#102](../architecture/decisions-amendments-december.md#amendment-2026-12-29-context-judge-low-confidence-limit-is-05-102)).
The current censor threshold means that only words selected for censoring can
fall into this flagged range. The confidence slider changes which matches are
listed for review; it never deletes or drops a user's prior choice.

Each applicable decision begins with the model's result selected. The user may
choose **Censor** or **Leave unfiltered** for that contextual decision. The UI
does not expose general manual editing or bulk review. Close calls stays hidden
until the user asks to show it, with a spoiler warning. Matched words are
masked each time it opens; **Mask all** and **Reveal all** toggle their display.
No speaker, chapter, or place is shown. Unresolved edits may be inspected
with the original audio only; a censored preview is offered only when the edit
is resolved and safely previewable ([D159](../architecture/decisions.md),
[D146](../architecture/decisions.md),
[#460](https://github.com/heaje/muteinous/issues/460)).

## All found lines

The full line list is reached from Close calls on purpose and shows a spoiler
warning; unlike Close calls and examples, it is not hidden behind a separate
show request. Matched words are masked each time it opens, with **Mask all** and
**Reveal all** controls. No speaker, chapter, or place is shown. Search matches only a line's unmasked words,
so it must not reveal masked words. The list supports filters, shows coverage
limitations, and remains responsive when a game has thousands of lines
([#459](https://github.com/heaje/muteinous/issues/459)).

Per-line choices are available only where a valid context-model decision
exists. No bulk actions or manual range editing are offered ([D159](../architecture/decisions.md)).
The list distinguishes supported, unsupported, uninspected, unknown-language,
and unaligned coverage. It must never declare a game “clean”; a missing
finding is not proof of absence.

## Summary and Apply

Summary explains what the chosen scope will change and what it will leave out.
Before preparation begins, the user confirms the scope. Required edits that
cannot be safely produced must be listed and explicitly excluded by the user;
the result remains labeled partly censored. Preparation is all-or-nothing for
the remaining selected scope: if any required edit in that scope fails,
installation does not proceed ([D24](../architecture/decisions.md),
[D143](../architecture/decisions.md), [#454](https://github.com/heaje/muteinous/issues/454)).

Apply is always explicit. A separate mod file is used where the engine loads
one; game files are replaced only when that is the only way, after the
originals are saved. If the game's acceptance of the change is unverified,
the installation is clearly labelled experimental and requires separate,
explicit approval, with the change and how to undo it shown. This applies
whether the output is a mod file or a replacement. The first version installs
only on a local NTFS drive on Windows and clearly refuses other cases, even
though the app itself must run on Windows, Linux, and macOS
([D135](../architecture/decisions-amendments-december.md#amendment-2026-12-30-experimental-installation-may-replace-a-game-file-d135-449),
[#453](https://github.com/heaje/muteinous/issues/453),
[first-version choices](../architecture/decisions-amendments-december.md#amendment-2026-12-30-first-usable-version-choices-449),
[#463](https://github.com/heaje/muteinous/issues/463)).

If preparation or validation fails before installation, no game files change.
If installation fails or is stopped after writes may have begun, show the
state as unknown or partial; do not automatically put files back. Offer
**Remove censoring** when safe and eligible, with confirmation. It is distinct
from recovery and does not claim a guaranteed restoration ([D18](../architecture/decisions-native-boundaries.md#d18--plugin-returns-small-declarative-installation-plan)).

Retry and Restart use the choices from the original submitted Apply, not newer
settings or unsent edits, and go through the Apply confirmation again.
Experimental installation requires fresh explicit approval each time
([D135](../architecture/decisions-amendments-december.md#amendment-2026-12-30-experimental-installation-may-replace-a-game-file-d135-449)).
A stop request is not a completed result; the blocking operation continues
until it reaches a safe stopping point.

## Differences from the earlier app

Issues #456 and #463 call the action “Restore”; the Muteinous UI calls it
**Remove censoring**.

| Earlier app behavior | Muteinous design | Source |
| --- | --- | --- |
| Name: “Mute-inous” | **Muteinous** | [desktop UI design amendment (#479)](../architecture/decisions-amendments-december.md#amendment-2026-12-30-desktop-ui-design-479) |
| Audio and subtitle censoring | Audio censorship only in the first usable version; subtitles later | [Release scope](../release-scope.md#first-usable-version-2026-12-30-choices) |
| Context model optional | Required for the supported filtering workflow | [D176](../architecture/decisions.md), [#458](https://github.com/heaje/muteinous/issues/458) |
| Steam-only discovery; manual folder selection hidden | Steam, Epic, GOG and **Choose a folder**; selection does not start a scan | [D137–D138](../architecture/decisions.md), [#457](https://github.com/heaje/muteinous/issues/457) |
| Device selection / GPU paths | Speech recognizer and context judgment use CPU only | [CPU-only amendment](../architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) |
| Optional Windows backup reader | Removed; vgmstream is the on-demand optional decoder under its narrower approval | [vgmstream amendment](../architecture/decisions-amendments-december.md#amendment-2026-12-23-use-the-official-vgmstream-r2168-release-for-wwise-reading-64) |
| No original or censored Close calls audio | Verified original and temporarily censored previews when edits are resolved; unresolved lines get original only | [D146](../architecture/decisions.md), [#460](https://github.com/heaje/muteinous/issues/460) |
| Only close calls listed | Searchable, responsive **All found lines** list with only contextual decisions actionable | [D159](../architecture/decisions.md), [#459](https://github.com/heaje/muteinous/issues/459) |
| Apply needed no confirmation | Explain scope and exclusions, then obtain explicit approval before preparation | [D24](../architecture/decisions.md), [#463](https://github.com/heaje/muteinous/issues/463) |
| Failed Apply planned automatic put-back to the state before that Apply | No automatic put-back; preserve unknown state and offer safe, explicit removal/recovery | [D18](../architecture/decisions.md), [#463](https://github.com/heaje/muteinous/issues/463) |
| Lowering close-call slider dropped review choices | Slider changes what is listed, never drops a choice | [D176](../architecture/decisions.md), [#102 amendment](../architecture/decisions-amendments-december.md#amendment-2026-12-29-context-judge-low-confidence-limit-is-05-102) |
| Silence, beep, and reversed voice styles | Silence only until separately qualified and approved | [#246](https://github.com/heaje/muteinous/issues/246) |
| Generated subtitle sentence and pre-made voice-style clip made from non-game speech | Suggested examples are scanned lines from the selected game, with verified original and temporarily censored audio previews | [D146](../architecture/decisions.md), [D182](../architecture/decisions.md) |
| Close-call default 80% | Low-confidence limit 0.5 | [#102 amendment](../architecture/decisions-amendments-december.md#amendment-2026-12-29-context-judge-low-confidence-limit-is-05-102) |

## Which issue builds what

### Prototype parts

| Prototype part | Issue scope |
| --- | --- |
| Home and game picker | [#457](https://github.com/heaje/muteinous/issues/457) |
| Blocking progress screen and background task/progress/cancel framework (responsive window; one task at a time; Stop waits for a safe point) | [#457](https://github.com/heaje/muteinous/issues/457) owns the framework (“Run long work in the background so the window stays responsive, with progress and cancel”); [#458](https://github.com/heaje/muteinous/issues/458) downloads, [#459](https://github.com/heaje/muteinous/issues/459) scans, and [#463](https://github.com/heaje/muteinous/issues/463) Apply/install use it. |
| Model consent and model entries | [#458](https://github.com/heaje/muteinous/issues/458) |
| Scan step | [#459](https://github.com/heaje/muteinous/issues/459) |
| Close calls and All found lines | [#459](https://github.com/heaje/muteinous/issues/459) |
| Coverage, search, filters, and contextual decisions | [#459](https://github.com/heaje/muteinous/issues/459) |
| Original and censored audio playback | [#460](https://github.com/heaje/muteinous/issues/460) |
| Filtering step, word lists, presets, and Filtering defaults | [#461](https://github.com/heaje/muteinous/issues/461) |
| Summary, Apply dialog, results, applied dashboard, Remove censoring, verification, and failure outcomes | [#463](https://github.com/heaje/muteinous/issues/463) |
| Block and warning states, including anti-cheat and install guards | [#453](https://github.com/heaje/muteinous/issues/453), [#463](https://github.com/heaje/muteinous/issues/463) |

### Non-UI groundwork and test

- [#451](https://github.com/heaje/muteinous/issues/451): shared scan-to-edit service.
- [#454](https://github.com/heaje/muteinous/issues/454): prepare staged outputs and an all-or-nothing install plan.
- [#455](https://github.com/heaje/muteinous/issues/455): read verified originals after replacement.
- [#456](https://github.com/heaje/muteinous/issues/456): command-line Apply/Restore and synthetic end-to-end flow.
- [#462](https://github.com/heaje/muteinous/issues/462) is the real-game test; it builds no screen.

## Parts no issue covers

Recommendations below are design suggestions only; they neither create issues
nor supersede decisions.

| Prototype part not covered by #457–#463 | Recommendation | Reason |
| --- | --- | --- |
| First-run windows beyond model consent | First version | Helps users understand required downloads; consent itself belongs to #458. |
| Game walkthrough | Later | Guidance is useful but not necessary to complete the core flow. |
| Help destination and Filtering levels explanation | First version | Gives users accessible explanations without making the core workflow depend on a tour. |
| Settings tab layout, Processing tab (CPU note and default close-call slider), and Diagnostics tab | First version | #458 and #461 cover model downloads and filtering settings, not these screen layouts or the diagnostic-report presentation. Worker/thread performance limits are a separate requirement, not shown here. |
| Retry/Restart offers | First version | Lets users explicitly repeat a permitted attempt with its submitted choices. |
| Recovery check presentation | First version | An unresolved installation needs a user-requested safe path, not automatic recovery. |
| Cleanup of Muteinous-owned files left in an uninstalled game's folder | First version | The prototype removes only Muteinous's own files left in an uninstalled game's folder, never the game's files or saved originals; #463 covers deleting unneeded saved originals, not this. |
| Per-game close-call confidence slider | First version | The prototype includes it; it changes listed decisions only and cannot discard choices. |
| Decryption-key entry | Later | Optional key entry is permitted by [D134](../architecture/decisions.md), but not required for the first usable version. |
| vgmstream consent window | First version | A decoder needed by a scan must be explicitly approved on demand. |
| Previous-scan reuse banner | First version | Reuse avoids unnecessary work while retaining the compatibility gate. |
| Single-instance and close-window behavior | First version | When a job is active, the dialog lets the user request a safe stop and exit, wait for the work to finish before exiting, or return to the app without closing. |
| Sidebar and breadcrumb navigation | First version | #457 covers the window and picker, but does not specify this navigation design. |
| Spoiler warning and matched-word masking | First version | #457–#463 do not specify spoiler-protection presentation for lines and examples. |
| Suggested-examples selection in the Filtering step | First version | #460 covers playback, not D146's selection and presentation of suggested game examples. |

## Required by Muteinous but not shown in the prototype

The prototype is not a complete requirement checklist. The following remain
required even when a control or warning is absent from its current screens:

| Requirement | Source |
| --- | --- |
| Anti-cheat warning and player choice | [#453](https://github.com/heaje/muteinous/issues/453) |
| Block writes while the game is running, or when that cannot be established | [D141](../architecture/decisions.md), [#453](https://github.com/heaje/muteinous/issues/453) |
| Protected-folder and unsupported-drive refusal | [#453](https://github.com/heaje/muteinous/issues/453) |
| Custom words and word-list editing | [#461](https://github.com/heaje/muteinous/issues/461) |
| Bounded worker/thread settings and visible unusable-plan reasons | [#121](https://github.com/heaje/muteinous/issues/121), [CPU worker amendment](../architecture/decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default) |
| Saved-originals list and safe confirmed deletion | [#463](https://github.com/heaje/muteinous/issues/463) |
| Separate approval before model updates | [D145](../architecture/decisions.md) |

## Not verified

The prototype is simulated; no screen is implemented. Layout and interaction
on other window sizes and supported platforms are not verified. Final wording,
accessibility details, and visual styling are not verified. Real-game acceptance
and installation safety are not established by this design or prototype.

## Governing references

- [Architecture decisions](../architecture/decisions.md) and their
  [December amendments](../architecture/decisions-amendments-december.md)
- [Initial-release scope](../release-scope.md)
- [Desktop UI prototype](prototype.html)
