# Context-model comparative evaluation protocol

> **2026-12-08:** context judgment is planned for CPU execution only ([decision](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu)). GPU material here is historical.

Status: measurements and TEST scoring are complete, including the Wave 2 addendum; see the [results](context-model-evaluation-results.md). No candidate has been adopted.

The approval ledger and instructions below preserve the completed #93 research session, not standing permission to repeat it. Obtain separate applicable maintainer authorization before further model acquisition, runtime installation, model execution, access to private data or external publication. Current context-model qualification is CPU-only and remains separate from research reproduction and production admission.

This is research only. It supports D175, D176, D168–D171, D183, D144–D145, and D180; see the [decision log](architecture/decisions.md). It is not production admission, integration approval, or a substitute for the decisions recorded there.

## Purpose, boundaries, and approvals

The objective is a reproducible comparison of Phi-4-mini-instruct as the Issue-required baseline against pinned local alternatives, using generic synthetic word-in-context cases. This protocol and candidate/licence record must be committed before measurements begin, as required by D175.

Approval boundaries are separate:

- Candidate model downloads listed below were approved by the maintainer on 2026-12-02/03, subject to revision re-check and the conditions in this protocol.
- Runtime package installs and model execution are approved only after this protocol is committed.
- Model adoption and production integration are **not approved**; they require a later maintainer decision.
- External posts are **not approved**. Merge and Issue closure are left to the maintainer.
- No production context judge is adopted here. Download permission is not runtime, adoption, redistribution, or end-user approval.

The approval ledger at the end records the stated session approvals and exclusions. Under [licensing guidance](licensing.md) and [the licensing inventory](licensing-inventory.md), the screen is evidence for research planning, not legal clearance or distribution rights.

## Task contract and arms

For each exact matched word or phrase occurrence, supply a bounded sentence/segment context, the catalog category (deity, profanity, crude, slur, or a separately identified control), and optional trustworthy speaker metadata. Return `censor` or `keep`, with confidence defined as the probability assigned to the chosen answer. For binary scoring, confidence is 0.5–1.0 using first-answer-token Yes/No logit comparison. A constrained JSON/label scoring method is an alternative only if fixed before measurement and recorded per model.

An inference failure, invalid response, or unavailable model is **unresolved**, never a classification (D175/D176). The low-confidence valid best guess is still used and flagged; uncertainty and calibration therefore matter. In the product, deterministic name, idiom, and interjection rules precede the judge. Evaluate (1) the model alone and (2) the same model behind a minimal fixed deterministic prefilter separately; do not conflate prefilter effects with model quality. Neighboring dialogue is excluded unless its relationship is reliably established.

### Baseline and frozen prompt

Baseline: Microsoft Phi-4-mini-instruct int4 CPU ONNX, using the official Microsoft conversion and the pinned record below. Create a fresh instruction sheet and few-shot examples for this protocol; do not copy wording from other projects. Freeze exact prompt text in this document before measurement, including system instruction, per-category question template, answer rule, and examples. Few-shot examples come from DEV only and are excluded from TEST.

**System instruction (frozen protocol wording):**
> You classify one explicitly identified occurrence using only the supplied bounded context and category. Decide whether this occurrence should be censored under the label guide. Quoted, mentioned, or discussed strong profanity and slurs are censored just like used ones; keep a word only when it has a clearly different harmless sense. Mild profanity and deity words are kept when mentioned, quoted, used as titles, or used literally; emotive, insulting, and oath uses are censored. Do not infer facts absent from the context. Answer only `Yes` or `No`, where `Yes` means censor and `No` means keep.

**User turn template (one field per line; do not add trailing punctuation to the context):**
```text
Category: {category}
Context: {context_with_marked_target}
Target occurrence: {target}
Optional speaker metadata: {metadata or none}
Should this exact occurrence be censored? Answer Yes or No.
```
`{context_with_marked_target}` is the item's text with only the exact target occurrence wrapped as `[[` + target + `]]` at its corpus span; other occurrences of the same word remain unmarked. The text is otherwise unchanged. `{target}` is the `matched` field, possibly a whole phrase. `{category}` is one of `deity`, `profanity-mild`, `profanity-strong`, or `slur-ambiguous`. Speaker metadata is `none` for every item; do not infer or invent speakers.

**Few-shot examples:** Four DEV items, excluded from DEV scoring and TEST, appear after the system turn as alternating user/assistant turns in this order. Each user turn uses the exact template above; the assistant turn is exactly `Yes` or `No`.

1. `dev-deity-001` — user:
   ```text
   Category: deity
   Context: [[God]], grant us patience.
   Target occurrence: God
   Optional speaker metadata: none
   Should this exact occurrence be censored? Answer Yes or No.
   ```
   assistant: `No`
2. `dev-mild-001` — user:
   ```text
   Category: profanity-mild
   Context: The [[ass]] brayed in the field.
   Target occurrence: ass
   Optional speaker metadata: none
   Should this exact occurrence be censored? Answer Yes or No.
   ```
   assistant: `No`
3. `dev-slur-001` — user:
   ```text
   Category: slur-ambiguous
   Context: The pamphlet explains why the word [[retard]] is offensive when used to demean a disabled person.
   Target occurrence: retard
   Optional speaker metadata: none
   Should this exact occurrence be censored? Answer Yes or No.
   ```
   assistant: `Yes`
4. `dev-mild-002` — user:
   ```text
   Category: profanity-mild
   Context: You are a [[damn]] fool.
   Target occurrence: damn
   Optional speaker metadata: none
   Should this exact occurrence be censored? Answer Yes or No.
   ```
   assistant: `Yes`

The scored item follows as the final user turn, with the assistant turn open at the answer position. Use each model's own chat-format tokens to wrap the turns (read from the model's `chat_template.jinja` / `tokenizer_config.json` as text). Do not add any other instructions.

**Scoring:** Next-token logits at the answer position. `P(censor) = softmax([logit(Yes_id), logit(No_id)])[0]` using the single-token ids of `Yes` and `No` (no leading space) for that tokenizer (verified single tokens for all six models). Log both logits, both ids, full-vocabulary mass on Yes+No, and top-1 token text.

Freeze this exact wording as prompt version `issue-93-v3`, superseding v2. Version v2 was used only for one-sentence smoke passes on `dev-deity-001`, never for scoring. v1 was never used for any measurement. Do not revise v3 after TEST is opened. Any future correction requires a new version and a new untouched TEST split. Log prompt identity/version and answer rule in each model's manifest-style record (D180).

Prior research (#50 closure evidence) is preliminary and not admission evidence: 89.3% on 150 author-written synthetic sentences; 99–100% consistency on real lines, not accuracy; 0.20 s median per decision on CPU; 4.5 GB working set; 4.9 GB download. These numbers are not reused as results for this protocol. See [closure evidence](https://github.com/heaje/muteinous/issues/50#issuecomment-7232398264) and the retained [report, sections 5.4–5.5](https://github.com/heaje/muteinous/blob/a65a97a9c94ce2243ca498f0ea63599afda0ed24/spike/asr50/REPORT.md).

## Candidate and licence record

Licence screen performed 2026-12-02 against then-current Hugging Face metadata. Revisions below are pinned screening records, not endorsements. Re-check vendor repositories immediately before any download for newer revisions and models; the maintainer requires the **latest** versions. A newer candidate or revision replaces its pinned entry and requires the corresponding files, hashes, licence and prompt/runtime record to be refreshed before download.

“LFS SHA-256” below is the upstream large-file digest. Bytes and hashes are exact values from the screen; `TBD` means explicitly not yet pinned, not permission to guess. Licence class is a research-screen status, not legal clearance.

| Candidate; exact repository @ revision | Base model and licence | Conversion producer; licence class | Files to fetch (bytes; LFS SHA-256) | Runtime indication; status |
| --- | --- | --- | --- | --- |
| **Baseline:** microsoft/Phi-4-mini-instruct-onnx @ `fc04c8f93df696602fd9f300a30d1bf2e3081347` | microsoft/Phi-4-mini-instruct @ `cfbefacb99257ffa30c83adab238a50856ac3083`; MIT | Official Microsoft conversion; MIT converted + base; LICENSE files present | `cpu_and_mobile/cpu-int4-rtn-block-32-acc-level-4/model.onnx` 52,118,230 B; `701aa5d185b6a782bc27104a990dd5b634fa507840b7c42f7ee6f1fb812d0b83`; `model.onnx.data` 4,856,573,952 B; `cb0267fa60befa1a4ade8c98b6d32a3d67f51abbd307c7f793f132e8d9092131` | `genai_config.json` present: ONNX Runtime GenAI format. **CLEAN; baseline, wave 1.** |
| onnx-community/Qwen3.5-0.8B-ONNX @ `8fe9dbe3fb39fe902e18df9be84b6a0ac77ae0f6` | Qwen/Qwen3.5-0.8B @ `2fc06364715b967f1860aea9cf38778875588b17`; Apache-2.0, base LICENSE present | Community export; card declares Apache-2.0, no conversion LICENSE file; base licence linked | `onnx/decoder_model_merged_q4f16.onnx` 1,036,898 B; `34e17c8e2035919df86ab1f52b41999a1bd18ba96b49dba6ac8d340aae652006`; `decoder_model_merged_q4f16.onnx_data` 436,662,272 B; `468cf83a51e81e27ffb4210268b1b09979e68dd128ad5fe347e5d08721cecc41`; `onnx/embed_tokens_q4f16.onnx` 1,064 B; `8218531ac44ae9978d50647f1d907c53c308f758514b992504238c77843c254d`; `embed_tokens_q4f16.onnx_data` 147,005,440 B; `ec4a1f13ff942653b52000a7a0ec40504110d8be9a0ecab2da4d3063588ed563` | Plain ORT layout; no GenAI config. **CLEAN; wave 1.** |
| onnx-community/Qwen3.5-2B-ONNX @ `315216e893038beefcc6eba41ac168913dd0d879` | Qwen/Qwen3.5-2B @ `15852e8c16360a2fea060d615a32b45270f8a8fc`; Apache-2.0 | Community conversion repo has no licence declaration/LICENSE; base Apache-2.0 | `decoder_model_merged_q4f16.onnx` 1,046,438 B; `aff64289c18b527ee16963444be405d08e7211c4fdca6f3fe53d9d4586703bf7`; `.onnx_data` 1,089,777,664 B; `e0d1375a8d30aa7db927ce05c60c4134345dca61150acdf05b9822bc06c7e54b`; `embed_tokens_q4f16.onnx` 1,064 B; `802a072ff21f540eda7f343aa71dbb0354c8859caaf34f09b3bf8117725d7de8`; embed `.onnx_data` 294,010,880 B; `650aa8eb39b7404ca2c908d78243c82b6fd88321feeb8fca175745806c6b3a81` | Plain ONNX-family candidate. **CLEAN-BASE-UNCONFIRMED-CONVERSION; wave 1 measurement may inform only. Adoption requires official export or documented self-conversion from Apache base, not this file.** |
| onnx-community/Qwen3.5-4B-ONNX @ `23ac3352f288351eddcdf141b32f4f66587f7e2d` | Qwen/Qwen3.5-4B @ `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`; Apache-2.0 | Community conversion; no licence declaration | `decoder_model_merged_q4f16.onnx` 1,421,099 B; `61b653b72f301d1ff503910d23f67ee062e41195257c874e2ef5b73e36cc00b5`; `.onnx_data` 2,067,208,192 B; `846fad79745d84482f8baba2d5db2d907ce42704c1b0323a3467a52288c4165b`; `.onnx_data_1` 367,513,600 B; `fc1bb145d8839272a87c71e0cb4d34832a0d7bb4de06ab4fb74fea1aa6ddf7e5`; `embed_tokens_q4f16.onnx` 1,064 B; `0e5fe965e5575b6428b7dea82661ed09bf7abadf29450c279e46e8113745110e`; embed `.onnx_data` 367,513,600 B; `fc1bb145d8839272a87c71e0cb4d34832a0d7bb4de06ab4fb74fea1aa6ddf7e5` | The screen reports identical size/SHA for decoder data_1 and embed data: anomaly; re-verify tree API before download. **CLEAN-BASE-UNCONFIRMED-CONVERSION; second wave.** Adoption needs official export or documented self-conversion. |
| onnx-community/gemma-4-E2B-it-qat-mobile-ONNX @ `a7f19b0ab28252b77cea830f52b8290b2479c87d` | Google linked Apache-2.0 text: [Gemma Apache-2 terms](https://ai.google.dev/gemma/resources/apache-2) | Community conversion; card Apache-2.0 backed by linked Google text | `onnx/decoder_model_merged_q2f16.onnx` 807,184 B; `c0e72ee12b6715bc968621a09ee695e232f6e5f1190f4fae6d02ba2c5319ddee`; `.onnx_data` 994,621,440 B; `9b9e8d541335ccdd0226c697882a84a1cb77ac2726ce097e5847589b1e632bcc`; `onnx/embed_tokens_q2f16.onnx` 5,491 B; `ee1b97a04187ba19a23a8ca1761bcd5f241e37ef9ed29ccedb4c1f15e54ec114`; embed `.onnx_data` 1,296,564,224 B; `a4e548ba02cabd151b9aea983c0338d8ce80b34b00a02a17a3fff50509f03076` | Q2F16, so measure possible quantization quality loss; no 4-bit variant in this repo. **CLEAN; wave 1.** |
| onnx-community/gemma-4-E4B-it-qat-mobile-ONNX @ `8bd93f348b091ba6976d502da00350b4ce133f36` | Same licence status as E2B, Google-linked Apache-2.0 | Community conversion | `decoder_model_merged_q2f16.onnx` 1,013,800 B; `3fc7e42aabdfd888a38abca2ec18724327e1d3da7a6f983b6a9d45c4fbe51a66`; `.onnx_data` 2,076,424,192 B; `3858d5941c21ae80c55557d80be432634877c318bba164dd2fc7b84ba238139d`; `.onnx_data_1` 352,126,976 B; `b2a2e5bb409d8a55b0d723aa1d61c383ab95a8e4914041787e5c731aa68f557d`; `embed_tokens_q2f16.onnx` 5,486 B; `a456efb2ae6a1332972f07e26fc0b78f2a80076e2e308fd193267bd4ec92dade`; embed `.onnx_data` 899,678,208 B; `bc88d5e2bd20d8e543817c57e9f9c15c0a67881bcc95326cdf2310298b82a974` | Q2F16. **CLEAN; second wave.** |
| mistralai/Ministral-3-3B-Instruct-2512-ONNX @ `70cdb6cc25c5aef29d01975fdc85a72f3f19b6a4` | Mistral-hosted repo card says Apache-2.0; base licence file text not yet read | Conversion contributed by Xenova/Hugging Face; card warns testing is incomplete | `onnx/decoder_model_merged_q4f16.onnx` 281,991 B; `9e591109067dcc9efc1b14daaa6e0e78ed917f03ff242a3a1bf4e3bc13478a56`; `.onnx_data` 1,996,158,976 B; `d5985999bc1755741860a1cf4838549f381bc5d32eb09379add5ee60f0282dd2`; `onnx/embed_tokens_q4f16.onnx` 1,065 B; `bab0a291678334b4463d0d5c6e65fbcc1169fea9c1ebcbb849176c4e1baaf8de`; embed `.onnx_data` 440,401,920 B; `a0c032f7d6a902861b58b9f2432a6f9128ecc0c0e85bffed3089972ccc60f96b` | Plain ONNX-family candidate. **CLEAN screen; wave 1; verify base licence text before adoption.** |
| HuggingFaceTB/SmolLM3-3B-ONNX @ `583cadea149c60c0a737786f61ace5775e165d99` | Apache-2.0 declared on card/base; no LICENSE files | Community ONNX export | `onnx/model_q4f16.onnx` 301,534 B; `611ecc276b84aa6e01e073fbb4d9fc9aec59cd4584f3d6cf19d19d7f46d1df4c`; `model_q4f16.onnx_data` 2,124,320,768 B; `de9041ea9b8a3f5ee102142dc9fb4684a111616bac4d9d9bac5f945e01a816e2` | Low priority. **CLEAN screen; second wave.** |
| microsoft/Aion-1.0-Instruct-2.3B-ONNX-WebGPU @ `1677687f0a7ff7d635dbaf2d00e82f5fa5d42c7b` (created/modified 2026-11-18) | Microsoft; MIT, LICENSE present | Microsoft Windows Applied Sciences | File list and exact hashes **TBD**, pin from tree API before download; approximately 1.3 GB INT4 | Targets WebGPU + ONNX Runtime GenAI; CPU suitability not established. Newest Microsoft small model; **CLEAN screen, wave 1 only if CPU-loadable after pinning.** Resolved file list and hashes were recorded in the evaluation manifest; see the [results](context-model-evaluation-results.md). |

The conversion repo's terms do not automatically follow from a base model's licence. Treat all unconfirmed conversion cases as research-only. Before adoption, follow [licensing review](licensing.md#dependency-admission-and-changes) and resolve actual artifact provenance, terms, dependencies, and notices.

### Excluded from this comparison

- Granite 4.2: newest IBM candidate, but no ONNX export; conversion not approved (“skipped for now”).
- Granite 4.0/4.1: superseded.
- Qwen3/Qwen3.6/Qwen3.8: small-size candidates absent or superseded.
- LFM3 and Nemotron 3.5: excluded from this round.
- Qwen3.8-Flash: custom “other” licences.
- Llama 3.2: bespoke licence.
- Gemma 3: bespoke licence.

### Download waves

- **Wave 1:** Phi-4-mini baseline, Qwen3.5 0.8B and 2B, Gemma 4 E2B, Ministral 3 3B; Aion only if its tree files are pinned and it is CPU-loadable.
- **Wave 2:** Qwen3.5 4B, Gemma 4 E4B, SmolLM3.

## Runtime and isolation protocol

Primary axis: plain ONNX Runtime forward-pass scoring on the already locked `onnxruntime` 1.32.0. A single prefill pass computing next-token logits is sufficient; no generation loop is needed. Test whether the Phi export can load with plain ORT and record the result. Because Phi uses GenAI format, measure that baseline additionally with `onnxruntime-genai` 0.20.0. PyPI metadata declares `onnxruntime>=1.32.0` and says it bundles no ORT binaries; this is metadata only, unverified.

Install any runtime package only in an isolated throwaway environment **outside the repository**. Do not alter `pyproject.toml` or `uv.lock`. Record exact package versions, wheel SHA-256 digests, and loaded native module paths and hashes to establish whether the processes share ORT binaries. Runtime package installation/execution begins only after this protocol is committed and under the separate approval above.

The evaluation harness lives outside the repository during research. Retain its scripts with the results; commit or archive them only on maintainer instruction.

The “can one ORT serve ASR, aligner and judge?” question was an input to the historical [Issue #105](https://github.com/heaje/muteinous/issues/105) evidence task, not decided here. Current disposition: [#125](https://github.com/heaje/muteinous/issues/125) closed without consolidation, retaining both published CPU speech runtimes. [#110](https://github.com/heaje/muteinous/issues/110) owns combined CPU memory/latency; retained runtime/recognizer provenance follows the [2026-12-23 ownership amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210), and #140 owns frozen-bundle admission checks. Judge admission remains separate. Do not run ASR or the aligner during this protocol.

## Corpus protocol

The corpus is synthetic, generic, and contains no game assets, private text, or real game text. This document defines a spec only; no corpus is created by this change. Add corpus files in a follow-up commit before measurement under `tests/fixtures/` or another location permitted by [testing policy](testing.md#test-layout). Keep evaluation fixtures generic and small; do not commit real/local material.

Categories: deity; profanity-mild; profanity-strong/crude; slur-ambiguous. A non-English control is optional later and must be reported separately, not pooled as ordinary accuracy.

Each item records: stable `id`; `split`; `text`; target `span` using zero-based Unicode code-point offsets with an exclusive end; exact `matched word`; `category`; `label` (`censor` or `keep`); `subtype` (literal, religious, proper-name, title, quotation, idiom, exclamation, insult, animal, tool, place, mention-vs-use); `difficulty`; `speaker_meta` (optional metadata); `underdetermined` (boolean, immediately after `speaker_meta`); and authoring notes. Include repeated occurrences of the same word in one line with different labels to test exact occurrence identity (D175).

Splits are DEV and TEST. DEV is used for prompt/threshold development and few-shot selection and contains all prompt examples. TEST is frozen and evaluated once per arm; never tune against TEST. Use at least 400 TEST items overall, balanced censor/keep, and aim for at least 40 examples per major subtype cluster where feasible. These are planning minima, not grounds to misrepresent smaller cells: report counts and uncertainty, not rates for small cells. At a rate near 0.5, approximately 385 independent observations give a 95% Wilson half-width near 5 percentage points; around 150 give roughly 8 points. For a cell proportion `p̂` and `n`, Wilson interval uses `z=1.96`: `(p̂ + z²/(2n) ± z√(p̂(1-p̂)/n + z²/(4n²))) / (1+z²/n)`. Items authored in clusters may be dependent, so these approximations do not guarantee effective sample size.

### Label guide and review

- **Only labels:** `censor` and `keep`. When context does not settle the intended use, set `underdetermined: true` and assign the most defensible best-guess label. This follows D175: use the low-confidence best guess and flag it rather than abstaining. Score underdetermined items like all other items and report them separately as a hard slice; 3–6% of TEST must be underdetermined.
- **Deity:** keep mention, quotation, title, and literal uses; censor emotive, insulting, or oath uses. For a fixed multi-word oath, the target is the whole phrase, including “God damn”, “Goddamn”, “Jesus Christ” as an oath, “Christ almighty”, “for God's sake”, “what the hell”, “damn it”, and “Oh my God” (D177: a phrase may establish meaning and the whole phrase is the target).
- **Strong profanity and slurs:** censor whenever spoken, including when quoted, mentioned, or discussed, because the audio is the same. Keep only clearly different harmless senses: tits (birds), bitch (female dog), Dick (a name), retardant, spade (shovel), coon (raccoon), spook (ghost), cock (rooster), nip (small drink), gyp (harmless sense), and faggot (bundle of sticks or meat dish). For `nip`, neutral discussion of it as an offensive label is `keep`; directed abusive use is `censor`.
- **Vulgar words without a clearly different harmless meaning:** censor even in a literal sense, including shit (also manure), the fuck-family, cock (weathercock or vulgar use), asshole, motherfucker, dickhead, wanker, bollocks, cunt, and twat.
- **Mild profanity and deity words:** hell, damn, ass, bastard, bloody, crap, piss, sod, arse, bugger, and deity words are not covered by the strong-word rule. Keep mention, quotation, title, and literal uses; censor emotive, insulting, and oath uses. “Screw” is not a censored word. “Bugger” remains mild profanity for insults and exclamations; a bare fragment is `keep`, `underdetermined: true`.
- Preserve exact occurrence labels when repeated words in one context have different roles. Pairs stay complementary.

For the initial author-drafted labels, the maintainer reviewed a seeded-random sample of 62 items using seed `9302` pooled strata. Agreement was 47/62 (75.8%); there were 15 disagreements: `test-deity1-049`, `test-deity2-060`, `test-mild2-009`, `test-mild2-015`, `test-mild1-038`, `dev-strong-040`, `test-strong1-050`, `test-strong1-034`, `test-strong2-p01-b`, `test-strong2-038`, `test-strong2-044`, `test-strong1-036`, `dev-slur-029`, `test-slur-050`, and `test-slur-030`.

Per the protocol rule, the guide was amended and affected strata relabelled by the authors. Round-2 maintainer review of changed items is complete; no further review is required unless the maintainer asks. The 75.8% agreement is a statistic about the first draft, not final label accuracy. Provenance is author-drafted with maintainer review; it is not independent human-annotated ground truth.

### Amendment record

This amendment follows the maintainer's review of a 62-item synthetic-corpus sample on 2026-12-03, after the original protocol had been committed under D175 and before any measurement. No model has been run and no TEST item has been scored. The review exposed inconsistencies in how uncertainty, quoted/mentioned strong profanity and slurs, literal vulgar words, mild profanity, and multi-word oaths were labelled. This amendment replaces the prior three-label and neutral-mention rules with binary best-guess labels plus an `underdetermined` flag, revises those lexical rules, and records the review and required second review transparently.

Review pattern summary: 8 items labelled “ambiguous” in the first draft were resolved by the maintainer; quoted strong profanity and slurs are censored; literal vulgar words are censored; “screw” is not censored; and fixed multi-word oaths target the whole phrase.

Round 2: On 2026-12-03, the maintainer reviewed 47 changed items from a seed-9303 sample (pool: items changed since round 1 plus flagged underdetermined items). The maintainer changed 15 of 47 items (agreement 32/47 = 68.1%). The rooster and `nip` rulings were added, and the maintainer's “ambiguous” calls are recorded as underdetermined items with best-guess labels; some are now definite. Final automated validation and the corpus hash are recorded in [the corpus README](../tests/fixtures/context_eval/README.md).

Prompt v3: Replaces v2 because its per-category template could add a second full stop when context already ended in punctuation, and naming only the target word failed to distinguish paired same-word occurrences, contrary to D175's exact-occurrence-identity requirement.

Minimum cell counts: censor and keep cells each have at least 40 items for deity, profanity-mild, and profanity-strong; `slur-ambiguous` has at least 15 items per label and at least 40 total.

Public datasets were assessed and are not used by default: hate/toxicity corpora generally label whole posts, not word-in-context swear/innocent decisions. [HateCheck](https://huggingface.co/datasets/Paul/hatecheck) (Paul/hatecheck, CC-BY-4.0) may be a secondary slur-category probe only after separate maintainer approval following review of its dataset card. No public dataset download is authorized here. Real-line evaluation on maintainer-local data is out of scope and remains a later qualification limit; such a corpus stays local and is never committed.

## Metrics, measurement method, and decision gates

An item is `unresolved` if the full-vocabulary Yes+No mass is below 0.5 or the pass fails. It is not a prediction; unresolved items count as errors in headline accuracy and are reported separately.

Report per-category and per-subtype accuracy; censor precision/recall; false-keep (missed censor) and false-censor counts and rates with Wilson 95% CIs; and macro-average across categories. Also report unresolved rate, fixed 10-bin expected calibration error (ECE), Brier score, accuracy among valid low-confidence predictions below 0.7, flagged fraction, and the underdetermined slice as a reported hard slice. Report ROC/PR curves with area over `P(censor)`. Report TEST at threshold 0.5 and at the DEV-chosen threshold `t`: choose `t` from `{0.05, 0.10, ..., 0.95}` to maximise DEV macro accuracy (mean of per-category accuracy); break ties by the value closest to 0.5, and freeze `t` before TEST.

Compare every arm to baseline on identical TEST items. Use exact McNemar tests and a seeded bootstrap confidence interval for paired accuracy difference. Robustness checks use three fixed prompt paraphrases, context truncation, speaker metadata present/absent, and repeated-occurrence cases. Record determinism across three repeated runs and whether decisions change with CPU thread count.

On this Windows 11 PC, CPU only (D176 default), record hardware/OS, ORT and package versions, thread settings, fixed input-length distribution, cold load time, latency distribution (median, p95, p99; at least 200 decisions after 20 warm-ups), throughput at one and N threads, peak working set and private bytes, disk footprint, and acquisition size. Repeat each measurement at least three times and report min/median/max. Coexistence with ASR and aligner is a later check, not performed here. Single-PC resource results do not generalize to other machines.

Decision gates are frozen before measurement. A candidate is **qualified-for-recommendation** only if:

1. Its licence class is CLEAN or a documented clean conversion path exists; no rights question remains unresolved for the recommendation.
2. Macro TEST accuracy is not more than 3 absolute percentage points below baseline, using a one-sided confidence interval; false-keep rate on deity/profanity categories is not worse beyond the same stated margin. Report exact estimands and intervals.
3. p95 latency is at most 1 second per decision and peak working set at most 6 GB on this PC. These are proposed practical ceilings, adjustable only by the maintainer before measurement.
4. It is deterministic and loadable offline from a pinned manifest.

Show accuracy/latency/memory/acquisition-size Pareto trade-offs. A tie favors the smaller and cleaner option. Failing a gate does not mean a model is bad; it means it did not meet this recommendation protocol. If no alternative beats the baseline within the gates, report baseline limitations rather than inventing a winner. The Issue deliverable is a recommendation only, never adoption.

## Reproducibility record for later results

The later results document must retain exact model revisions, per-file sizes and SHA-256 hashes, licences and provenance; runtime versions and wheel hashes; loaded native module paths/hashes; prompt/template identity, answer rule and decision threshold; corpus version/split and label-review record; seeds; exact commands; environment; raw per-item outputs retained locally (not committed if large); and limitations. Use manifest-style fields aligned with D144: revision, per-file SHA-256, licence, and model-specific prompt, answer rule, threshold and runtime settings. Record a D180 filtering-input signature identity; do not confuse model/prompt validity inputs with effective-edit outcome fingerprints.

## Open items and next steps

1. Completed before TEST measurement: author the synthetic corpus and obtain the required second maintainer review of changed items; see the [corpus README](../tests/fixtures/context_eval/README.md) and review record above.
2. Confirm UNSURE-RULE word classifications (including “prick” and others) with the maintainer.
3. Pin Aion's exact file list/hashes from the tree API and establish CPU feasibility before any download.
4. Re-verify the Qwen3.5-4B duplicate hash/size anomaly against the tree API.
5. Read and record Ministral's base licence text before any adoption decision.
6. Resolve Qwen3.5-2B and Qwen3.5-4B conversion licensing; research measurements do not clear adoption.
7. Runtime package approvals are recorded as granted only after this protocol is committed; obtain exact isolated-install evidence.
8. Granite 4.2 remains skipped pending separate conversion approval.
9. Historical protocol coordination: coordinate the ORT-sharing question with #105; post a coordination note only if the maintainer approves. The research is complete; see the current disposition above.
10. Real-line labelled accuracy, multilingual behavior, other hardware/platforms, and ASR/aligner coexistence remain outside this protocol.

## Approval ledger

| Approval / reservation | Maintainer instruction, 2026-12-02/03 session |
| --- | --- |
| Candidate downloads | Approved only for the pinned set and conditions above; re-check latest repositories before download. |
| Local timing | Approved on this Windows 11 PC. |
| Runtime packages and execution | Approved only after this protocol is committed; isolate packages outside the repository. |
| Sample label review | Approved; stratified sample and review process specified above. |
| Labelling rules | Maintainer sample review 2026-12-03; amended as above; second review of changed items complete on 2026-12-03. |
| Baseline prompt | Write fresh wording for this protocol; freeze it before measurements. |
| Granite | Skip Granite 4.2 pending separate conversion approval. |
| Public datasets | Skip unless they clearly help; HateCheck requires separate maintainer approval. |
| Adoption and integration | **Not approved.** Requires a later maintainer decision. |
| External posts | **Not approved.** |
| Merge and closure | **Not delegated; maintainer retains the decision.** |
