# Reference verification

| dataset | mode | workers | intra_threads | prepare | clip_count | reference_checked | reference_mismatches | run_digest | status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| synthetic | sequential | 1 | 4 | production | 320 | 320 | 0 | cd59b53eeabe | completed |
| synthetic | shared | 12 | 4 | candidate | 320 | 320 | 0 | cd59b53eeabe | completed |
| synthetic | processes | 4 | 2 | production | 320 | 320 | 0 | cd59b53eeabe | completed |
| real-sample | sequential | 1 | 4 | production | 600 | 600 | 0 | 05634cb8d925 | completed |
| real-sample | shared | 12 | 4 | candidate | 600 | 600 | 0 | 05634cb8d925 | completed |
| real-sample | processes | 4 | 2 | production | 600 | 600 | 0 | 05634cb8d925 | completed |
| real-full | shared | 12 | 4 | candidate | 14380 | 14380 | 0 | 9dec8863380a | completed |
