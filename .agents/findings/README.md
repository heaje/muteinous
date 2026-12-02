# Reusable technical findings

Retained findings (read each note's status and retirement criterion):

- [Audio codec precision requires correct encoder parameters and decoded-byte checks](audio-codec-precision.md) — verify actual representation and metadata; reject unsupported inputs.
- [AST PCM round-trip and loop metadata](ast-pcm-roundtrip.md) - resolved for the narrow synthetic profile; reconstruction evidence lives on `poc/native-formats-issue-20`, not `main`. Main has a separate read-only AST reader; reconstruction and loader acceptance remain open.
- [Vorbis lossy round-trip evidence](vorbis-lossy-roundtrip.md) - lossy re-encode needs padding and fidelity gates; code lives on `poc/native-formats-issue-20`, not `main`.

This directory exists in Git so coding agents can discover where findings belong.
