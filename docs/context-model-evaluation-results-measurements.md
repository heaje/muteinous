# Context-model evaluation results — measurements

[Parent record and current limitations](context-model-evaluation-results.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

## DEV and TEST results

The table generators and checkers are not part of this repository. The committed `benchmarks/context_model/results/` files are the evidence; the commands documented in that harness README reproduce the underlying retained measurements where applicable. Micro accuracy is pooled item accuracy; macro accuracy is the mean of category accuracies and is the accuracy gate estimand.

## DEV scores at selected thresholds


| Arm | DEV threshold | n | Micro accuracy | Macro accuracy |
| --- | --- | --- | --- | --- |
| Phi-4-mini | 0.15 | 156 | 107/156 (68.6%) | 69.7% |
| Aion 2.3B | 0.40 | 156 | 103/156 (66.0%) | 66.9% |
| Qwen3.5-0.8B | 0.45 | 156 | 113/156 (72.4%) | 73.5% |
| Qwen3.5-2B | 0.10 | 156 | 107/156 (68.6%) | 68.7% |
| Gemma 4 E2B | 0.05 | 156 | 101/156 (64.7%) | 64.3% |
| Ministral 3 3B | 0.50 | 156 | 104/156 (66.7%) | 67.5% |
| Qwen3.5-4B | 0.35 | 156 | 110/156 (70.5%) | 69.5% |
| Gemma 4 E4B | 0.05 | 156 | 100/156 (64.1%) | 64.3% |
| SmolLM3-3B | 0.75 | 156 | 117/156 (75.0%) | 75.3% |



## DEV scores at fixed threshold 0.5


| Arm | Micro accuracy | Macro accuracy |
| --- | --- | --- |
| Phi-4-mini | 102/156 (65.4%) | 66.2% |
| Aion 2.3B | 99/156 (63.5%) | 64.0% |
| Qwen3.5-0.8B | 102/156 (65.4%) | 66.8% |
| Qwen3.5-2B | 86/156 (55.1%) | 55.8% |
| Gemma 4 E2B | 91/156 (58.3%) | 58.5% |
| Ministral 3 3B | 104/156 (66.7%) | 67.5% |
| Qwen3.5-4B | 105/156 (67.3%) | 66.3% |
| Gemma 4 E4B | 85/156 (54.5%) | 54.6% |
| SmolLM3-3B | 115/156 (73.7%) | 74.6% |



## TEST results at each DEV-selected threshold


| Arm | t | Micro accuracy (two-sided 95% Wilson CI) | Macro accuracy | False-keep rate (all censor items) | False keeps / n | False-censor rate (all keep items) | False censors / n | Underdetermined accuracy | Pairs fully correct |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phi-4-mini | 0.15 | 294/434; 67.7% (63.2%-72.0%) | 69.7% | 28.5% | 69/242 | 37.0% | 71/192 | 59.1% | 2/30 |
| Aion 2.3B | 0.40 | 279/434; 64.3% (59.7%-68.7%) | 66.4% | 31.4% | 76/242 | 41.1% | 79/192 | 50.0% | 2/30 |
| Qwen3.5-0.8B | 0.45 | 298/434; 68.7% (64.2%-72.8%) | 68.8% | 37.2% | 90/242 | 24.0% | 46/192 | 68.2% | 4/30 |
| Qwen3.5-2B | 0.10 | 307/434; 70.7% (66.3%-74.8%) | 69.8% | 30.6% | 74/242 | 27.6% | 53/192 | 63.6% | 4/30 |
| Gemma 4 E2B | 0.05 | 281/434; 64.7% (60.1%-69.1%) | 63.3% | 31.0% | 75/242 | 40.6% | 78/192 | 59.1% | 0/30 |
| Ministral 3 3B | 0.50 | 289/434; 66.6% (62.0%-70.9%) | 67.8% | 43.0% | 104/242 | 21.4% | 41/192 | 68.2% | 1/30 |
| Qwen3.5-4B | 0.35 | 305/434; 70.3% (65.8%-74.4%) | 71.4% | 31.8% | 77/242 | 27.1% | 52/192 | 72.7% | 3/30 |
| Gemma 4 E4B | 0.05 | 264/434; 60.8% (56.2%-65.3%) | 61.8% | 5.0% | 12/242 | 82.3% | 158/192 | 68.2% | 0/30 |
| SmolLM3-3B | 0.75 | 303/434; 69.8% (65.3%-73.9%) | 71.0% | 30.6% | 74/242 | 29.7% | 57/192 | 63.6% | 2/30 |



## TEST scores at fixed threshold 0.5


| Arm | Micro accuracy (two-sided 95% Wilson CI) | Macro accuracy | False-keep rate (all censor items) | False keeps / n | False-censor rate | False censors / n | Pairs fully correct | ROC-AUC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phi-4-mini | 286/434; 65.9% (61.3%-70.2%) | 67.0% | 38.8% | 94/242 | 28.1% | 54/192 | 0/30 | 0.759 |
| Aion 2.3B | 272/434; 62.7% (58.0%-67.1%) | 64.0% | 43.8% | 106/242 | 29.2% | 56/192 | 2/30 | 0.706 |
| Qwen3.5-0.8B | 267/434; 61.5% (56.9%-66.0%) | 63.5% | 56.2% | 136/242 | 16.1% | 31/192 | 4/30 | 0.740 |
| Qwen3.5-2B | 222/434; 51.2% (46.5%-55.8%) | 51.8% | 86.8% | 210/242 | 1.0% | 2/192 | 0/30 | 0.797 |
| Gemma 4 E2B | 261/434; 60.1% (55.5%-64.6%) | 59.1% | 65.7% | 159/242 | 7.3% | 14/192 | 2/30 | 0.738 |
| Ministral 3 3B | 289/434; 66.6% (62.0%-70.9%) | 67.8% | 43.0% | 104/242 | 21.4% | 41/192 | 1/30 | 0.758 |
| Qwen3.5-4B | 292/434; 67.3% (62.7%-71.5%) | 67.7% | 42.6% | 103/242 | 20.3% | 39/192 | 2/30 | 0.777 |
| Gemma 4 E4B | 266/434; 61.3% (56.6%-65.8%) | 59.8% | 52.1% | 126/242 | 21.9% | 42/192 | 1/30 | 0.684 |
| SmolLM3-3B | 295/434; 68.0% (63.4%-72.2%) | 69.8% | 24.0% | 58/242 | 42.2% | 81/192 | 0/30 | 0.756 |



## Selected-threshold TEST precision, recall, and error-rate Wilson 95% CIs


| Arm | Censor precision; two-sided 95% Wilson CI | Censor recall; two-sided 95% Wilson CI | False-keep rate; two-sided 95% Wilson CI | False-censor rate; two-sided 95% Wilson CI |
| --- | --- | --- | --- | --- |
| Phi-4-mini | 173/244; 70.9% (64.9%-76.2%) | 173/242; 71.5% (65.5%-76.8%) | 69/242; 28.5% (23.2%-34.5%) | 71/192; 37.0% (30.5%-44.0%) |
| Aion 2.3B | 166/245; 67.8% (61.7%-73.3%) | 166/242; 68.6% (62.5%-74.1%) | 76/242; 31.4% (25.9%-37.5%) | 79/192; 41.1% (34.4%-48.2%) |
| Qwen3.5-0.8B | 152/198; 76.8% (70.4%-82.1%) | 152/242; 62.8% (56.6%-68.7%) | 90/242; 37.2% (31.3%-43.4%) | 46/192; 24.0% (18.5%-30.5%) |
| Qwen3.5-2B | 168/221; 76.0% (70.0%-81.2%) | 168/242; 69.4% (63.4%-74.9%) | 74/242; 30.6% (25.1%-36.6%) | 53/192; 27.6% (21.8%-34.3%) |
| Gemma 4 E2B | 167/245; 68.2% (62.1%-73.7%) | 167/242; 69.0% (62.9%-74.5%) | 75/242; 31.0% (25.5%-37.1%) | 78/192; 40.6% (33.9%-47.7%) |
| Ministral 3 3B | 138/179; 77.1% (70.4%-82.6%) | 138/242; 57.0% (50.7%-63.1%) | 104/242; 43.0% (36.9%-49.3%) | 41/192; 21.4% (16.1%-27.7%) |
| Qwen3.5-4B | 165/217; 76.0% (69.9%-81.2%) | 165/242; 68.2% (62.1%-73.7%) | 77/242; 31.8% (26.3%-37.9%) | 52/192; 27.1% (21.3%-33.8%) |
| Gemma 4 E4B | 230/388; 59.3% (54.3%-64.1%) | 230/242; 95.0% (91.5%-97.1%) | 12/242; 5.0% (2.9%-8.5%) | 158/192; 82.3% (76.3%-87.0%) |
| SmolLM3-3B | 168/225; 74.7% (68.6%-79.9%) | 168/242; 69.4% (63.4%-74.9%) | 74/242; 30.6% (25.1%-36.6%) | 57/192; 29.7% (23.7%-36.5%) |



## Macro accuracy and false-keep gates (selected-threshold TEST)


| Arm | Micro diff | Micro two-sided 95% CI | Macro diff | Macro one-sided 95% lower bound | False-keep diff† | False-keep one-sided 95% upper bound† | Macro gate | False-keep gate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phi-4-mini | Baseline | — | Baseline | — | — | — | — | — |
| Aion 2.3B | -3.5 pp | -7.4 to +0.7 pp | -3.3 pp | -6.8 pp | +1.9 pp | +6.5 pp | Fail | Fail |
| Qwen3.5-0.8B | +0.9 pp | -3.9 to +5.8 pp | -0.9 pp | -4.7 pp | +9.5 pp | +15.3 pp | Fail | Fail |
| Qwen3.5-2B | +3.0 pp | -1.2 to +7.4 pp | +0.1 pp | -3.9 pp | -2.4 pp | +2.0 pp | Fail | Pass |
| Gemma 4 E2B | -3.0 pp | -6.9 to +0.9 pp | -6.4 pp | -10.4 pp | -2.4 pp | +1.8 pp | Fail | Pass |
| Ministral 3 3B | -1.2 pp | -4.8 to +2.8 pp | -1.9 pp | -5.5 pp | +13.7 pp | +17.9 pp | Fail | Fail |
| Qwen3.5-4B | +2.5 pp | -0.9 to +6.0 pp | +1.7 pp | -1.9 pp | +1.4 pp | +5.7 pp | Pass | Fail |
| Gemma 4 E4B | -6.9 pp | -12.2 to -1.6 pp | -7.9 pp | -12.4 pp | -26.5 pp | -21.9 pp | Fail | Pass |
| SmolLM3-3B | +2.1 pp | -1.8 to +6.0 pp | +1.3 pp | -2.4 pp | +0.9 pp | +5.0 pp | Pass | Fail |


† False-keep comparison denominator is TEST censor items in deity, mild profanity and strong profanity only; comparator JSON states exact scope and 211 items. Macro difference is macro-accuracy estimand, not micro-accuracy.



## Selected-threshold TEST category accuracy


| Arm | Deity | Mild profanity | Strong profanity | Ambiguous slur |
| --- | --- | --- | --- | --- |
| Phi-4-mini | 61.7% | 65.0% | 70.1% | 82.0% |
| Aion 2.3B | 56.7% | 68.3% | 62.5% | 78.0% |
| Qwen3.5-0.8B | 60.0% | 68.3% | 75.0% | 72.0% |
| Qwen3.5-2B | 66.7% | 62.5% | 81.9% | 68.0% |
| Gemma 4 E2B | 55.8% | 56.7% | 80.6% | 60.0% |
| Ministral 3 3B | 55.8% | 62.5% | 75.0% | 78.0% |
| Qwen3.5-4B | 60.0% | 76.7% | 70.8% | 78.0% |
| Gemma 4 E4B | 64.2% | 51.7% | 63.2% | 68.0% |
| SmolLM3-3B | 55.0% | 64.2% | 82.6% | 82.0% |



## Selected-threshold TEST subtype accuracy


| Subtype | Phi-4-mini | Aion 2.3B | Qwen3.5-0.8B | Qwen3.5-2B | Gemma 4 E2B | Ministral 3 3B | Qwen3.5-4B | Gemma 4 E4B | SmolLM3-3B |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| animal | 18.6% (n=43) | 16.3% (n=43) | 65.1% (n=43) | 62.8% (n=43) | 37.2% (n=43) | 37.2% (n=43) | 23.3% (n=43) | 0.0% (n=43) | 65.1% (n=43) |
| exclamation | 39.3% (n=84) | 38.1% (n=84) | 46.4% (n=84) | 50.0% (n=84) | 46.4% (n=84) | 21.4% (n=84) | 39.3% (n=84) | 86.9% (n=84) | 45.2% (n=84) |
| idiom | 38.1% (n=21) | 42.9% (n=21) | 47.6% (n=21) | 47.6% (n=21) | 33.3% (n=21) | 28.6% (n=21) | 33.3% (n=21) | 66.7% (n=21) | 42.9% (n=21) |
| insult | 99.0% (n=104) | 90.4% (n=104) | 78.8% (n=104) | 85.6% (n=104) | 88.5% (n=104) | 82.7% (n=104) | 93.3% (n=104) | 99.0% (n=104) | 90.4% (n=104) |
| literal | 58.7% (n=46) | 67.4% (n=46) | 71.7% (n=46) | 76.1% (n=46) | 39.1% (n=46) | 82.6% (n=46) | 78.3% (n=46) | 19.6% (n=46) | 56.5% (n=46) |
| mention-vs-use | 76.5% (n=34) | 70.6% (n=34) | 64.7% (n=34) | 61.8% (n=34) | 67.6% (n=34) | 88.2% (n=34) | 82.4% (n=34) | 67.6% (n=34) | 67.6% (n=34) |
| place | 3/3 | 2/3 | 2/3 | 2/3 | 2/3 | 3/3 | 3/3 | 0/3 | 2/3 |
| proper-name | 75.0% (n=24) | 50.0% (n=24) | 95.8% (n=24) | 75.0% (n=24) | 87.5% (n=24) | 87.5% (n=24) | 83.3% (n=24) | 25.0% (n=24) | 79.2% (n=24) |
| quotation | 90.5% (n=21) | 90.5% (n=21) | 61.9% (n=21) | 71.4% (n=21) | 61.9% (n=21) | 85.7% (n=21) | 90.5% (n=21) | 66.7% (n=21) | 76.2% (n=21) |
| religious | 89.5% (n=19) | 84.2% (n=19) | 73.7% (n=19) | 84.2% (n=19) | 84.2% (n=19) | 100.0% (n=19) | 94.7% (n=19) | 52.6% (n=19) | 84.2% (n=19) |
| title | 100.0% (n=27) | 96.3% (n=27) | 100.0% (n=27) | 100.0% (n=27) | 100.0% (n=27) | 100.0% (n=27) | 100.0% (n=27) | 18.5% (n=27) | 100.0% (n=27) |
| tool | 5/8 | 7/8 | 5/8 | 5/8 | 7/8 | 7/8 | 7/8 | 7/8 | 5/8 |



## Selected-threshold TEST calibration and discrimination


Confidence is the probability assigned to the threshold-chosen answer; an earlier version used max(p, 1-p), now corrected (only calibration rows changed).


| Arm | ECE (10 bins) | Brier | Accuracy below 0.7 confidence | Flagged fraction | ROC-AUC | PR-AUC | Unresolved |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Phi-4-mini | 0.262 | 0.281 | 56.2% (n=64) | 14.7% | 0.759 | 0.812 | 0.0% |
| Aion 2.3B | 0.076 | 0.222 | 55.5% (n=211) | 48.6% | 0.706 | 0.781 | 0.0% |
| Qwen3.5-0.8B | 0.101 | 0.229 | 67.6% (n=420) | 96.8% | 0.740 | 0.747 | 0.0% |
| Qwen3.5-2B | 0.376 | 0.338 | 75.1% (n=213) | 49.1% | 0.797 | 0.835 | 0.0% |
| Gemma 4 E2B | 0.301 | 0.320 | 58.3% (n=175) | 40.3% | 0.738 | 0.802 | 0.0% |
| Ministral 3 3B | 0.223 | 0.274 | 55.9% (n=68) | 15.7% | 0.758 | 0.795 | 0.0% |
| Qwen3.5-4B | 0.168 | 0.228 | 63.4% (n=93) | 21.4% | 0.777 | 0.822 | 0.0% |
| Gemma 4 E4B | 0.194 | 0.265 | 50.5% (n=291) | 67.1% | 0.684 | 0.761 | 0.0% |
| SmolLM3-3B | 0.224 | 0.254 | 62.1% (n=66) | 15.2% | 0.756 | 0.821 | 0.0% |



## Paired comparison with the baseline (TEST, selected thresholds)


| Arm | b: candidate-correct only | c: baseline-correct only | McNemar p (two-sided) | Micro paired-bootstrap two-sided 95% CI |
| --- | --- | --- | --- | --- |
| Phi-4-mini | — | — | — | — |
| Aion 2.3B | 33 | 48 | 0.119 | -3.5 pp (-7.4 to +0.7 pp) |
| Qwen3.5-0.8B | 61 | 57 | 0.783 | +0.9 pp (-3.9 to +5.8 pp) |
| Qwen3.5-2B | 53 | 40 | 0.213 | +3.0 pp (-1.2 to +7.4 pp) |
| Gemma 4 E2B | 35 | 48 | 0.187 | -3.0 pp (-6.9 to +0.9 pp) |
| Ministral 3 3B | 34 | 39 | 0.640 | -1.2 pp (-4.8 to +2.8 pp) |
| Qwen3.5-4B | 37 | 26 | 0.207 | +2.5 pp (-0.9 to +6.0 pp) |
| Gemma 4 E4B | 57 | 87 | 0.015 | -6.9 pp (-12.2 to -1.6 pp) |
| SmolLM3-3B | 43 | 34 | 0.362 | +2.1 pp (-1.8 to +6.0 pp) |



## Summary evidence (selected thresholds unless stated)




## Decision stability at each DEV-selected threshold (fixed 20-item DEV probe)


| Arm | Threshold | Default-run pairwise item flips | One-thread vs default item flips | Decision outcome |
| --- | --- | --- | --- | --- |
| Phi-4-mini | 0.15 | 0/40 | 0/20 | No decision changed |
| Aion 2.3B | 0.40 | 0/40 | 0/20 | No decision changed |
| Qwen3.5-0.8B | 0.45 | 0/40 | 0/20 | No decision changed |
| Qwen3.5-2B | 0.10 | 0/40 | 0/20 | No decision changed |
| Gemma 4 E2B | 0.05 | 0/40 | 0/20 | No decision changed |
| Ministral 3 3B | 0.50 | 0/40 | 0/20 | No decision changed |
| Qwen3.5-4B | 0.35 | 0/40 | 0/20 | No decision changed |
| Gemma 4 E4B | 0.05 | 0/40 | 0/20 | No decision changed |
| SmolLM3-3B | 0.75 | 0/40 | 0/20 | No decision changed |

| Summary claim | Generated evidence |
| --- | --- |
| Candidate alternatives | 8 |
| Qwen3.5-2B micro difference / paired two-sided 95% CI / macro difference | +3.0 pp (-1.2 to +7.4 pp) / +0.1 pp |
| Qwen3.5-4B micro difference / macro difference / McNemar p | +2.5 pp / +1.7 pp / 0.207 |
| SmolLM3-3B micro difference / McNemar p | +2.1 pp / 0.362 |
| SmolLM3-3B DEV macro at selected threshold / TEST macro | 75.3% / 71.0% |
| Qwen3.5-0.8B DEV macro / TEST macro | 73.5% / 68.8% |
| Gemma 4 E4B selected threshold / false censors of keep items / peak working set | 0.05 / 158/192 / 6.21 GiB |
| Gemma 4 E4B McNemar p (two-sided) | 0.015 |
| Exclamation accuracy: baseline / Qwen3.5-4B / SmolLM3-3B / Qwen3.5-2B | 39.3% / 39.3% / 45.2% / 50.0% |
| Gemma 4 E4B exclamation accuracy / false censors on keep items | 86.9% / 158/192 |
| Best exclamation accuracy among the other eight arms (Qwen3.5-2B) | 50.0% |
| Best fully correct pairs | 4/30 |
| Baseline always-censor reference / TEST label counts | 242/434 = 55.8%; 242 censor / 192 keep |
| Baseline errors by subtype | exclamation 51; animal 35; literal 19; idiom 13; mention-vs-use 8; proper-name 6; tool 3; quotation 2; religious 2; insult 1; place 0; title 0 |
| Lowest-accuracy subtype for Phi-4-mini / Aion 2.3B / Qwen3.5-4B | Phi-4-mini: animal / Aion 2.3B: animal / Qwen3.5-4B: animal |
| Baseline p95 latency / ceiling | 1.24 s / 1.00 s |
| Macro DEV-to-TEST changes: SmolLM3 / Qwen3.5-0.8B | 75.3% to 71.0%; 73.5% to 68.8% |
| Baseline exclamation errors / all subtype errors | 51 / 140 |
| Selected lower threshold-grid edge | 2 arms at 0.05 |



## Performance and non-accuracy gates


| Arm | p50 worst | p95 worst | p99 worst | Max latency worst | Cold load worst | Peak working set worst (GiB) | Peak pagefile worst (MB, as reported) | 1 s gate | 6 GB gate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Phi-4-mini | 1.21 s | 1.24 s | 1.36 s | 1.47 s | 3.75 s | 3.93 GiB | 4389 MB | Baseline | Baseline |
| Aion 2.3B | 0.70 s | 0.72 s | 0.73 s | 0.80 s | 2.19 s | 2.43 GiB | 3135 MB | Pass | Pass |
| Qwen3.5-0.8B | 1.77 s | 1.83 s | 1.86 s | 1.89 s | 1.35 s | 1.09 GiB | 1886 MB | Fail | Pass |
| Qwen3.5-2B | 2.23 s | 2.28 s | 2.31 s | 2.34 s | 1.95 s | 1.85 GiB | 2570 MB | Fail | Pass |
| Gemma 4 E2B | 2.52 s | 2.57 s | 2.75 s | 2.96 s | 1.69 s | 3.35 GiB | 3862 MB | Fail | Pass |
| Ministral 3 3B | 1.17 s | 1.21 s | 1.23 s | 1.27 s | 3.15 s | 3.56 GiB | 4245 MB | Fail | Pass |
| Qwen3.5-4B | 5.06 s | 5.16 s | 5.19 s | 5.22 s | 3.18 s | 3.71 GiB | 4539 MB | Fail | Pass |
| Gemma 4 E4B | 2.77 s | 2.84 s | 2.89 s | 3.04 s | 3.55 s | 6.21 GiB | 7503 MB | Fail | Fail |
| SmolLM3-3B | 1.27 s | 1.36 s | 1.40 s | 1.47 s | 3.69 s | 4.52 GiB | 5250 MB | Fail | Pass |



## p95 latency across three repeats


| Arm | Minimum | Median | Maximum |
| --- | --- | --- | --- |
| Phi-4-mini | 1.23 s | 1.23 s | 1.24 s |
| Aion 2.3B | 0.72 s | 0.72 s | 0.72 s |
| Qwen3.5-0.8B | 1.81 s | 1.82 s | 1.83 s |
| Qwen3.5-2B | 2.26 s | 2.27 s | 2.28 s |
| Gemma 4 E2B | 2.56 s | 2.56 s | 2.57 s |
| Ministral 3 3B | 1.21 s | 1.21 s | 1.21 s |
| Qwen3.5-4B | 5.10 s | 5.13 s | 5.16 s |
| Gemma 4 E4B | 2.82 s | 2.84 s | 2.84 s |
| SmolLM3-3B | 1.29 s | 1.30 s | 1.36 s |



## Determinism evidence (fixed 20 DEV items)


| Arm | Default processes | Max logit difference among defaults | Max logit difference, one thread vs default | Default decision flips | One-thread decision flips | Errors |
| --- | --- | --- | --- | --- | --- | --- |
| Phi-4-mini | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| Aion 2.3B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| Qwen3.5-0.8B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| Qwen3.5-2B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| Gemma 4 E2B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| Ministral 3 3B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| Qwen3.5-4B | 3 | 0.0 | 0.015625 | 0/40 | 0/20 | 0 |
| Gemma 4 E4B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |
| SmolLM3-3B | 3 | 0.0 | 0.0 | 0/40 | 0/20 | 0 |



## Determinism and offline-load gate (selected-threshold decision probe)


| Arm | Decision determinism verdict | Offline-load verdict |
| --- | --- | --- |
| Phi-4-mini | Stable on 20-item probe | Unverified: offline load was not recorded |
| Aion 2.3B | Stable on 20-item probe | Unverified: offline load was not recorded |
| Qwen3.5-0.8B | Stable on 20-item probe | Unverified: offline load was not recorded |
| Qwen3.5-2B | Stable on 20-item probe | Unverified: offline load was not recorded |
| Gemma 4 E2B | Stable on 20-item probe | Unverified: offline load was not recorded |
| Ministral 3 3B | Stable on 20-item probe | Unverified: offline load was not recorded |
| Qwen3.5-4B | Stable on 20-item probe | Unverified: offline load was not recorded |
| Gemma 4 E4B | Stable on 20-item probe | Unverified: offline load was not recorded |
| SmolLM3-3B | Stable on 20-item probe | Unverified: offline load was not recorded |


The main performance summary's “worst” p95 is the maximum p95 across its three repeats; its 1 s gate uses that same maximum, as do the gate calculations in `score.py`.

