# Hushpatch format-code reuse screening

**Scope and limit.** The maintainer's 2026-12-23 permission in the [decision amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-reuse-general-format-code-from-hushpatch-under-apache-20-64) allows general file-format, container and codec code to be reused under Apache-2.0. This read-only screening covers Hushpatch at commit `62c55c4d91fcef3f14a592698acd07e5666fb890`, a GPL-3.0 private repository ([upstream](https://github.com/heaje/hushpatch)). It is not legal advice or proof of independent creation.

The maintainer is the only commit author; many commits carry AI co-author trailers. History review found no translated third-party or Unreal Engine source. This negative finding does not establish independent creation. Permission excludes third-party code, data and derived material.

## Categories

- **General code, permission covers:** Wwise structure reading, PCM WEM writing, package read/rebuild, sound-bank object patching (not a bank media writer), packet silencing and WAV handling, Unreal archive reading, other container parsing, and general codec/container code.
- **Special port conditions:** strip game-specific comments, examples, measurements and defaults from all ports. One audio helper hardcodes output settings from one game's audio; a port must make sample rate, channels and bitrate explicit. Sound-bank patching and FSB5 code currently sit in game-specific modules and must be extracted without title assumptions; FSB5 layout-knowledge source was not recorded. One container reader handles only a single reviewed package version.
- **Attribution required:** archive extraction behavior referenced to repak (MIT OR Apache-2.0); container geometry from CUE4Parse (Apache-2.0); Bink layout/constants from vgmstream's permissive notice. Preserve applicable notices. Bink rights remain **Unverified**.
- **Held:** proprietary decompression runtime boundary (separate review); download registry (separate D169 review).
- **Excluded:** game adapters and per-title knowledge, including title-specific roles, layouts, fixtures and assumptions.

## Port order — Inferred

1. Wwise structure reader.
2. Sound-bank object patching, then a new bank media writer.
3. Packet silencing and WAV handling.
4. Separate and review FSB5 parsing/silencing.
5. Unreal archive reader, a larger security-sensitive port.
6. Other container parsing, with required notices.

The maintainer privately keeps each port's source file, commit, material taken and provenance check. A public port PR states only that the code came from Hushpatch, plus required notices. No code is copied by this document.
