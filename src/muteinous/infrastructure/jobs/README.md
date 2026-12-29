# In-process job execution

This component implements the shared queue foundation from [Issue #21](https://github.com/heaje/muteinous/issues/21).
The [canonical decisions](../../../../docs/architecture/decisions.md) remain authoritative.

- Construct one shared queue with a dispatch-time plan validator. The queue
  runs at most one physical invocation at a time, in submission order among
  valid jobs. A logically cancelled invocation still blocks dispatch until its
  physical work stops. Operation-specific limits and provider/backend availability
  are checked outside the scheduler; it does not allocate resource slots.
- Submit an immutable resolved `JobPlan` containing provider/backend identity,
  JSON-object input containing the appropriate source and
  configuration context. Supply the worker separately. A submission has a new
  stable ID, one execution attempt and no generic retry or expiration.
- Validation must be quick, read-only, check the original source and resolved
  plan (including provider safety), and return a useful reason if unusable.
  Ordinary preference changes must not invalidate otherwise valid plans.
  Eligible plans are always revalidated immediately before dispatch. Busy plans
  are revalidated for staleness only after `revalidate_interval` (default 1.0
  second), measured by the injectable clock; this can be configured as a
  positive finite constructor argument.
  The injected monotonic clock is trusted.
  Domain-specific freshness checks remain necessary at result acceptance and
  any irreversible effect.
- The worker receives a `JobContext` with cooperative cancellation and optional
  progress reporting. Adapters must ensure all physical work has stopped before
  returning or raising, including asynchronous provider operations. Queue
  cancellation rejects late returned results and reports but cannot undo
  provider side effects; providers must not publish cancelled work. Results are
  stored by reference, so providers must not mutate them after returning.
- Workers may omit progress. Report full latest stage/activity/count snapshots;
  mark meaningful forward progress explicitly and use heartbeat for liveness.
  Only set `WorkCount.reliable` when the denominator is established. Overall
  counts are optional and must be independently defensible. The timestamps
  use a monotonic clock for in-process elapsed-time comparisons.
- Presentation can call `snapshot(id)` for the unthrottled latest state or
  `poll(job_id, after_revision=0)` for coalesced updates. Material changes are
  available immediately on the next poll; routine updates are coalesced
  to a configurable interval (default 250 ms). Display logical cancellation
  separately from `physical_running`; Needs attention requires explicit
  replanning/resubmission. No event history is retained.
- The presentation owns retention: call `discard(job_id)` to remove a terminal
  job only after physical work has stopped. It returns `False` for queued,
  running, or still-physical work; after removal, `snapshot`, `poll`, and
  `cancel` raise `KeyError`, and late context reports are ignored. There is no
  automatic pruning policy.
- The queue owner may use `drain()` to await pending and physical work;
  an optional caller wait timeout does not expire jobs. `close()` stops
  submissions, requests cancellation, and joins the non-daemon dispatcher and
  worker threads. It can wait indefinitely for a noncooperative provider. Call
  it from the owning thread, not from a worker or validator.
- Deterministic regressions live in the
  [queue-scheduling tests](../../../../tests/integration/jobs/test_job_queue_scheduling.py)
  and [queue-failure tests](../../../../tests/integration/jobs/test_job_queue_failures.py).

## Implemented adapters and remaining integration

The narrow source verification adapter checks caller-owned original context
(see [source validity](../../../../docs/source-validity.md)). The explicit
[installation scan](../../../../docs/scanning.md#explicit-scheduled-scan-boundary)
and [speech analysis](../../../../docs/speech-recognition.md#scheduled-speech-analysis-job)
also use this queue. Each has a domain validator; speech invokes a caller-supplied
model-availability callback (the submission default is a no-op). All three
execute serially across jobs. Scan enumeration reports without an invented total;
scan processing reports bytes and candidate counts, and speech reports occurrence
counts with a known denominator. These are adapters, not UI polling or broad
qualification. [Result persistence](../../../../docs/scanning.md#explicit-persistence-and-restart-55)
is separate from queue/job persistence.
Speech-specific persistent performance settings and bounded worker execution are implemented
in [PR #119](https://github.com/heaje/muteinous/pull/119), with revised physical-core defaults
and audio-in-flight limits in [PR #131](https://github.com/heaje/muteinous/pull/131).
See the current [speech contract](../../../../docs/speech-recognition.md#scheduled-speech-analysis-job).
The [developer diagnostic command](../../../../docs/diagnostic-command.md) loads performance settings into speech submission; the settings UI ([#121](https://github.com/heaje/muteinous/issues/121)) and a user-facing application entry point remain outstanding.
Other provider adapters, broader configuration/source validation, applicable provider/model
safety limits and performance settings for other operations (D90), alignment-specific budgets,
retry and stale-result coordination (D77–D86/D102), stall warnings (D94), UI
polling and user-facing status/actions, and application shutdown policy
(D103–D104) remain separate work. Persistence, restart recovery, distributed
execution and priorities are outside this foundation. The queue does not
authorize installation or domain-specific effects.
