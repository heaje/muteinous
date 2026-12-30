# Job execution, progress and cancellation — implementation and verification coverage

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

[Coverage rules](decision-coverage.md#updating-this-tracker) · [Canonical decisions](decisions-jobs.md) · [Shared evidence](decision-coverage-evidence.md)

## D87

[Canonical definition](decisions-jobs.md#d87--introduce-a-lightweight-persistence-ready-shared-in-process-job-queue)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D87 | Initial / as applicable | In progress | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26); [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) (merged 2026-11-28); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76) | In-process queue foundation (`src/muteinous/infrastructure/jobs/queue.py`): stable IDs, JSON-object plan input separate from workers, status, cancellation, drain/close; the slot-era resource limits are historical and superseded by the serial queue ([scheduling](../../tests/integration/jobs/test_job_queue_scheduling.py), [cancellation](../../tests/integration/jobs/test_job_queue_cancellation.py) tests). Persistence-ready input schema still open; explicit scan/speech providers are integrated; application shutdown integration remains open. Current M1 CI evidence and limits: see note above; nonportable tests and broader provider integrations remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification); originating [#4](https://github.com/heaje/muteinous/issues/4)). [#52 approved scheduling amendment](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing); Merged [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) schedules bounded source-verification work through the shared in-process queue, with cancellation and progress ([adapter](../../src/muteinous/infrastructure/sources/scheduled.py), [integration tests](../../tests/integration/test_scheduled_source_verification.py)). The plan carries provider/backend and source ID/root (its slot-era resource declarations are historical), while selected paths, results and dependency maps remain process-local closure data, not persisted job input. Durable queue persistence/restart and automatic recovery are explicitly deferred by D87; a complete persistence-ready schema, additional provider integration and application shutdown integration remain open. PR #67 runs installation scans through the shared queue; its slot-era `cpu`/`source-io` resource declarations are historical and superseded by serial FIFO execution. Cancellation publishes no result. [accepted CI evidence](decision-coverage-evidence.md#issue-52-pr-59-accepted-evidence). [PR #67 evidence](decision-coverage-evidence.md#issue-53-pr-67-evidence). Explicit scan and speech submissions use the shared queue; no durable in-flight job recovery. [approved #82 decision-log amendment](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity) approved per-resource counts in the queue plan; that approval is historical, superseded by the serial amendment, and was never implemented (the slot-era `JobPlan.resources` was a tuple of unique names with one slot each). [Serial job amendment](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution): approved. Earlier slot-based scheduling evidence is historical; serial queue/consumer migration merged in [PR #118](https://github.com/heaje/muteinous/pull/118); independent review and three CI jobs passed on its final head b7cd395 (see the PR record). Operation-specific remaining work is unchanged. |

## D88

[Canonical definition](decisions-jobs.md#d88--use-resource-aware-fifo-scheduling-without-initial-priority-classes)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D88 | Initial / as applicable | In progress | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26) | Current serial queue: strict FIFO, where a cancelled pending job or a stale/unavailable plan does not block the next valid job ([scheduling tests](../../tests/integration/jobs/test_job_queue_scheduling.py), including `test_physical_release_during_validation_restarts_fifo`, revised on the serial-queue branch). Historical slot-era behavior, superseded: FIFO among eligible jobs with independent bypass and capacity-release restart during validation, where a job overlapping a younger stream's resources could be bypassed repeatedly. Current M1 CI evidence and limits: see note above; broader provider integrations remain open (originating [#4](https://github.com/heaje/muteinous/issues/4)). The starvation question for a waiting weighted speech job, left open by the [approved #82 decision-log amendment](decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity), is historical: the serial amendment removes it; the weighted slot-based change was never implemented. [Serial job amendment](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution): approved. Earlier slot-based scheduling evidence is historical; serial queue/consumer migration merged in [PR #118](https://github.com/heaje/muteinous/pull/118); independent review and three CI jobs passed on its final head b7cd395 (see the PR record). Operation-specific remaining work is unchanged. |

## D89

[Canonical definition](decisions-jobs.md#d89--use-named-resource-categories-with-configurable-concurrency-limits)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D89 | Initial / as applicable | In progress | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26); [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) (merged 2026-11-28); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76); [#82](https://github.com/heaje/muteinous/issues/82) / [PR #119](https://github.com/heaje/muteinous/pull/119); [#381](https://github.com/heaje/muteinous/issues/381) | Historical named-resource and cross-job provisions are superseded by the serial amendment. For D89's RAM clarification, speech uses a fixed 2 GiB per-worker and 70% detected-RAM default cap, not per-job estimates ([settings](../../src/muteinous/infrastructure/persistence/performance_settings.py), [settings tests](../../tests/unit/infrastructure/test_performance_settings.py)). The audio-in-flight limit is implemented in [PR #131](https://github.com/heaje/muteinous/pull/131) under the [amendment](decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default) ([speech job](../../src/muteinous/plugins/video_games/scanning/speech.py), [settings](../../src/muteinous/infrastructure/persistence/performance_settings.py), [hardware detection](../../src/muteinous/infrastructure/platform/hardware.py), [speech tests](../../tests/integration/plugins/video_games/scanning/test_speech.py), [settings tests](../../tests/unit/infrastructure/test_performance_settings.py)). One Windows machine measured long-clip peak memory of 24 GB unlimited, 14.1 GB at the default limit, and 8.0 GB with the 16 GiB limit; CI results are recorded on the PR. The [#381 amendment](decisions-amendments-december.md#amendment-2026-12-30-a-long-clip-counts-one-piece-toward-the-in-flight-limit-381) changes eligible-clip accounting to one piece without changing the limit formula; the synthetic admission test is in [test_speech.py](../../tests/integration/plugins/video_games/scanning/test_speech.py). Linux/macOS physical-core detection and low-end, non-SMT, and hybrid CPUs remain unverified. |

## D90

[Canonical definition](decisions-jobs.md#d90--use-one-time-hardware-informed-concurrency-defaults-with-independent-provider-safety-constraints)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D90 | Initial / as applicable | In progress | [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) (merged 2026-11-28); [#82](https://github.com/heaje/muteinous/issues/82) / [PR #119](https://github.com/heaje/muteinous/pull/119) | Earlier shared source-I/O limiter and cross-job capacity provisions are historical and superseded by serial execution. Speech performance settings persist recommendations and overrides separately, support explicit reassessment preserving overrides, and enforce thread and manual-worker-override CPU usability at submission ([settings](../../src/muteinous/infrastructure/persistence/performance_settings.py), [hardware detection](../../src/muteinous/infrastructure/platform/hardware.py), [settings tests](../../tests/unit/infrastructure/test_performance_settings.py), [speech tests](../../tests/integration/plugins/video_games/scanning/test_speech.py)). The one-thread-per-worker, one-worker-per-physical-core default and in-flight duration limit are implemented in [PR #131](https://github.com/heaje/muteinous/pull/131) under the [amendment](decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default), using the [speech job](../../src/muteinous/plugins/video_games/scanning/speech.py), [settings](../../src/muteinous/infrastructure/persistence/performance_settings.py), [hardware detection](../../src/muteinous/infrastructure/platform/hardware.py), [speech tests](../../tests/integration/plugins/video_games/scanning/test_speech.py), and [settings tests](../../tests/unit/infrastructure/test_performance_settings.py). On one Windows machine, 1,000 short clips had identical transcripts; measured speed differences were only at lower core counts when restricting cores. Linux/macOS physical-core detection and low-end, non-SMT, and hybrid CPUs remain unverified; CI results are recorded on the PR. UI and application composition-root wiring are absent; callers supply settings. 2026-12-28: the diagnostic command resolves persisted worker/thread settings before submission and reports worker-limit reasons/notes ([diagnose.py](../../src/muteinous/cli/diagnose.py), [test_diagnose.py](../../tests/integration/cli/test_diagnose.py)). Synthetic pipeline and host-controlled hardware only; real hardware performance is unverified. |

## D91

[Canonical definition](decisions-jobs.md#d91--resolve-each-jobs-execution-plan-and-resource-requirements-at-submission)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D91 | Initial / as applicable | In progress | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26); [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#82](https://github.com/heaje/muteinous/issues/82) / [PR #119](https://github.com/heaje/muteinous/pull/119) | Source and scan plans validate original context at dispatch and recheck around work ([source](../../src/muteinous/infrastructure/sources/scheduled.py), [scan](../../src/muteinous/plugins/video_games/scanning/job.py), [tests](../../tests/integration/plugins/video_games/scanning/test_scan.py)). Speech pins worker and thread counts at submission; reports reductions and above-RAM-cap overrides, and sends unusable thread or manual worker override CPU settings to Needs attention ([speech job](../../src/muteinous/plugins/video_games/scanning/speech.py), [settings](../../src/muteinous/infrastructure/persistence/performance_settings.py), [settings tests](../../tests/unit/infrastructure/test_performance_settings.py), [speech tests](../../tests/integration/plugins/video_games/scanning/test_speech.py)). General provider/backend capability validation remains open. Implemented in [PR #119](https://github.com/heaje/muteinous/pull/119); verification status remains In progress. |

## D92

[Canonical definition](decisions-jobs.md#d92--preserve-valid-queued-execution-plans-across-user-preference-changes)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D92 | Initial / as applicable | In progress | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26) | Preference changes apply only to new submissions; queued plans are preserved ([scheduling tests](../../tests/integration/jobs/test_job_queue_scheduling.py)). Current M1 CI evidence and limits: see note above; nonportable tests and broader provider integrations remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification); originating [#4](https://github.com/heaje/muteinous/issues/4)). [Serial job amendment](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution): approved. Earlier slot-based scheduling evidence is historical; serial queue/consumer migration merged in [PR #118](https://github.com/heaje/muteinous/pull/118); independent review and three CI jobs passed on its final head b7cd395 (see the PR record). Operation-specific remaining work is unchanged. |

## D93

[Canonical definition](decisions-jobs.md#d93--keep-queued-and-long-running-scan-jobs-free-of-blanket-wall-clock-expiration)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D93 | Initial / as applicable | In progress | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26); [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) (merged 2026-11-28) | No queue-wait or execution deadline; busy plans stay queued with a waiting reason and are revalidated on an interval ([scheduling tests](../../tests/integration/jobs/test_job_queue_scheduling.py)). Alignment retry pending-request policy not implemented. Current M1 CI evidence and limits: see note above; nonportable tests and broader provider integrations remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification); originating [#4](https://github.com/heaje/muteinous/issues/4)). [#52 approved scheduling amendment](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing); Merged [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) uses the shared queue for source verification without adding queue-wait or blanket execution deadlines; [scheduled integration tests](../../tests/integration/test_scheduled_source_verification.py) exercise waiting for occupied CPU/source-I/O capacity (historical slot-era behavior; now waiting for the single physical gate) and explicit cancellation. Alignment retry pending-request policy remains unimplemented. [accepted CI evidence](decision-coverage-evidence.md#issue-52-pr-59-accepted-evidence). [Serial job amendment](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution): approved. Earlier slot-based scheduling evidence is historical; serial queue/consumer migration merged in [PR #118](https://github.com/heaje/muteinous/pull/118); independent review and three CI jobs passed on its final head b7cd395 (see the PR record). Operation-specific remaining work is unchanged. |

## D94

[Canonical definition](decisions-jobs.md#d94--report-potential-stalls-without-automatically-terminating-long-running-jobs)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D94 | Initial / as applicable | No implementation evidence | [#52](https://github.com/heaje/muteinous/issues/52) / [PR #59](https://github.com/heaje/muteinous/pull/59) (merged 2026-11-28) | [#52 approved scheduling amendment](decisions-amendments-m1-m2.md#amendment-2026-11-27-scheduled-source-verification-and-resource-aware-hashing); the shared queue's distinct `last_activity_at` and `last_progress_at` tracking and the source worker's progress reporting are supporting hooks ([queue](../../src/muteinous/infrastructure/jobs/queue.py), [progress tests](../../tests/integration/jobs/test_job_queue_progress.py), [adapter](../../src/muteinous/infrastructure/sources/scheduled.py), [scheduled integration tests](../../tests/integration/test_scheduled_source_verification.py)). D94 behavior itself—configurable, non-destructive inactivity/stall warnings and a user-facing job view—is not implemented; D94 remains without implementation evidence. [accepted CI evidence](decision-coverage-evidence.md#issue-52-pr-59-accepted-evidence). |

## D95

[Canonical definition](decisions-jobs.md#d95--allow-optional-structured-job-progress-and-distinct-activity-signals)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D95 | Initial / as applicable | In progress | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76) | Optional stage/activity/count progress with heartbeat distinct from meaningful progress ([progress tests](../../tests/integration/jobs/test_job_queue_progress.py), [WorkCount tests](../../tests/unit/infrastructure/jobs/test_work_count.py)). No stall warning (D94); implemented adapters report progress. Current M1 CI evidence and limits: see note above; nonportable tests and broader provider integrations remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification); originating [#4](https://github.com/heaje/muteinous/issues/4)). Scan enumeration and asset-byte progress plus speech occurrence progress are implemented; no UI or stall-warning claim. |

## D96

[Canonical definition](decisions-jobs.md#d96--use-optional-job-execution-progress-callbacks-or-event-sinks)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D96 | Initial / as applicable | In progress | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76) | Optional per-invocation progress reporting retaining only the latest snapshot ([progress tests](../../tests/integration/jobs/test_job_queue_progress.py)). Source verification, scan and speech adapters report progress. Current M1 CI evidence and limits: see note above; nonportable tests and broader provider integrations remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification); originating [#4](https://github.com/heaje/muteinous/issues/4)). Scan/speech workers report latest snapshots; UI integration remains open. |

## D97

[Canonical definition](decisions-jobs.md#d97--show-measurable-per-stage-progress-and-only-defensible-overall-percentages)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D97 | Initial / as applicable | In progress | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76) | Percentage only for a reliable denominator; overall count optional ([WorkCount tests](../../tests/unit/infrastructure/jobs/test_work_count.py)). Current M1 CI evidence and limits: see note above; nonportable tests and broader provider integrations remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification); originating [#4](https://github.com/heaje/muteinous/issues/4)). Scan byte totals are not invented; speech has a known occurrence count. |

## D98

[Canonical definition](decisions-jobs.md#d98--coalesce-routine-progress-updates-while-promptly-showing-important-status-changes)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D98 | Initial / as applicable | Implemented / unverified | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26) | Routine updates coalesced by `poll`; stage, state and detail changes returned promptly ([progress tests](../../tests/integration/jobs/test_job_queue_progress.py)). UI polling not implemented. Current M1 CI evidence and limits: see note above; nonportable tests and broader provider integrations remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification); originating [#4](https://github.com/heaje/muteinous/issues/4)). |

## D99

[Canonical definition](decisions-jobs.md#d99--display-counts-without-provisional-percentages-during-dynamic-work-discovery)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D99 | Initial / as applicable | In progress | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26); [#53](https://github.com/heaje/muteinous/issues/53) / [PR #67](https://github.com/heaje/muteinous/pull/67); [#54](https://github.com/heaje/muteinous/issues/54) / [PR #76](https://github.com/heaje/muteinous/pull/76) | Unknown/provisional totals report counts without a percentage ([WorkCount tests](../../tests/unit/infrastructure/jobs/test_work_count.py)). Scan enumeration avoids inventing a total; speech uses a known occurrence denominator. Broader discovery/UI reporting remains open. Current M1 CI evidence and limits: see note above; nonportable tests and broader provider integrations remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification); originating [#4](https://github.com/heaje/muteinous/issues/4)). See [scan progress](../scanning.md#explicit-scheduled-scan-boundary) and [speech job](../speech-recognition.md#scheduled-speech-analysis-job). |

## D100

[Canonical definition](decisions-jobs.md#d100--keep-job-lifecycle-states-small-and-expose-distinct-status-details)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D100 | Initial / as applicable | In progress | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26) | Six lifecycle states with separate detail and `physical_running` ([scheduling](../../tests/integration/jobs/test_job_queue_scheduling.py), [cancellation](../../tests/integration/jobs/test_job_queue_cancellation.py) tests). Permitted transitions and user-facing handling still open. Current M1 CI evidence and limits: see note above; nonportable tests and broader provider integrations remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification); originating [#4](https://github.com/heaje/muteinous/issues/4)). [Serial job amendment](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution): approved. Earlier slot-based scheduling evidence is historical; serial queue/consumer migration merged in [PR #118](https://github.com/heaje/muteinous/pull/118); independent review and three CI jobs passed on its final head b7cd395 (see the PR record). Operation-specific remaining work is unchanged. |

## D101

[Canonical definition](decisions-jobs.md#d101--do-not-automatically-retry-failed-jobs-in-the-shared-queue)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D101 | Initial / as applicable | Implemented / unverified | [#21](https://github.com/heaje/muteinous/issues/21) / [PR #26](https://github.com/heaje/muteinous/pull/26) | One execution attempt per submission; failures retained as Failed with detail and no retry ([failure tests](../../tests/integration/jobs/test_job_queue_failures.py), [scheduling tests](../../tests/integration/jobs/test_job_queue_scheduling.py)). Current M1 CI evidence and limits: see note above; nonportable tests and broader provider integrations remain open ([evidence and limits](../../.agents/current-state.md#deferred-verification); originating [#4](https://github.com/heaje/muteinous/issues/4)). |

## D102

[Canonical definition](decisions-jobs.md#d102--give-each-authorized-retry-a-new-linked-job-identity)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D102 | Initial / as applicable | In progress | [#55](https://github.com/heaje/muteinous/issues/55) / [PR #85](https://github.com/heaje/muteinous/pull/85) | Existing committed scan/speech results may be reused by a newly submitted job only after source/configuration validity is independently re-established; #55 performs explicit inventory refresh and content verification and does not resume jobs ([composition](../../src/muteinous/plugins/video_games/scanning/persistence.py), [integration tests](../../tests/integration/plugins/video_games/scanning/test_persistence.py)). Synthetic speech-persistence evidence; retry history/visibility and unexpected-interruption obligations remain open. [#55 evidence](decision-coverage-evidence.md#issue-55-pr-85-evidence). [Serial job amendment](decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution): approved. Earlier slot-based scheduling evidence is historical; serial queue/consumer migration merged in [PR #118](https://github.com/heaje/muteinous/pull/118); independent review and three CI jobs passed on its final head b7cd395 (see the PR record). Operation-specific remaining work is unchanged. PR #135 supports independently submitted scan jobs and validated scan reuse after restart; it does not implement linked retry identities or automatic resumption. |

## D103

[Canonical definition](decisions-jobs.md#d103--warn-before-intentional-shutdown-with-active-jobs-and-cancel-orderly-on-confirmation)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D103 | Initial / as applicable | No implementation evidence | — | — |

## D104

[Canonical definition](decisions-jobs.md#d104--graceful-shutdown-with-user-controlled-waiting-or-force-quit)

| Decision | Phase | Implementation status | Issue / PR evidence | Verification evidence |
| --- | --- | --- | --- | --- |
| D104 | Initial / as applicable | No implementation evidence | — | — |

