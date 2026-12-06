# Real full-installation runs

| prepare | mode | workers | intra_threads | clip_count | audio_seconds | wall_seconds | rtf | throughput_audio_seconds_per_second | speedup_vs_production_sequential_t4 | machine_cpu_utilisation | peak_working_set_gib | run_digest | assessment_count_total | failures | identity_statement | repeat_index | repeat_count | reference_checked | reference_mismatches |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| production | sequential | 1 | 4 | 14380 | 38105.991 | 7418.984 | 0.1947 | 5.136 |  | 0.119 | 2.23 | 9dec8863380a |  |  | assessment words timings 14380 and 14380 and 14380 of 14380 |  |  |  |  |
| production | processes | 6 | 2 | 14380 | 38105.991 | 2791.814 | 0.07326 | 13.65 |  | 0.383 | 11.73 | 9dec8863380a |  |  | assessment words timings 14380 and 14380 and 14380 of 14380 |  |  |  |  |
| candidate | shared | 12 | 4 | 14380 | 38105.991 | 623.352 | 0.01636 | 61.13 |  | 0.881 | 3.09 | 9dec8863380a |  |  | assessment words timings 14380 and 14380 and 14380 of 14380 |  |  |  |  |
| candidate | shared | 8 | 2 | 14380 | 38105.991 | 838.336 | 0.022 | 45.45 |  | 0.485 | 2.73 | 9dec8863380a |  |  | assessment words timings 14380 and 14380 and 14380 of 14380 |  |  |  |  |
