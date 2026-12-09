# Audiobook filter experiments

All generated audiobook outputs, transcripts, verification reports, listening-kit
indexes, and WAV clips belong in caller-selected local directories; never commit
private audio, transcript content, or listening-kit artifacts.

The censor stage accepts repeatable `--extra-words-json PATH` transcripts on the
same source timeline to union additional target ranges with the primary analysis.
Widening `--before-ms` or `--after-ms` margins is an explicit experiment
parameter; their defaults are unchanged.
