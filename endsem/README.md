# Indic-ted

We tested Qwen3-1.7B and Qwen3-4B on the same 250 Multilingual Grade School Math (MGSM) problems in English, Bengali, and Telugu. We used 100 problems for development and kept 150 for testing. The full grid contains **4,600 development responses and 6,900 held-out responses**. The development and held-out caches contain **300 and 450 Laya feature records**, respectively.

Each question was tested with a direct answer and with requests for 2, 4, 8, or 16 steps. Bengali and Telugu questions also had conditions that requested those four step counts in English. We graded final numerical answers against the benchmark answer key. Explanation correctness was outside the evaluation. The router comparisons select from saved responses on the held-out set using rules and trees frozen on development data.

## Results

| Artifact | Contents |
| --- | --- |
| [Accuracy by condition](results/heldout/conditions/summary.csv) and [accuracy curves](figures/heldout-accuracy-curves.png) | Both models, all three question languages, and all requested step and explanation-language conditions |
| [Policy report](results/heldout/report.md), [summary](results/heldout/summary.csv), and [predictions](results/heldout/predictions.csv) | Nine frozen policies per model, with 450 question-language pairs per policy and paired uncertainty estimates |
| [Matched Laya comparisons](results/heldout/diagnostics/matched-laya-effects.csv) and [figure](figures/heldout-laya-effects.png) | The same router designs with and without Laya's six question features |
| [Answer-format sensitivity](results/heldout/format-sensitivity/summary.csv) and [figure](figures/heldout-format-sensitivity.png) | A secondary check of how allowing a numbered answer prefix changes strict scores |
| [Development comparisons](results/development/), [Laya feature agreement](results/laya-consistency/), and [extraction timing](results/laya-overhead/) | Development policy selection, cross-language feature agreement, and recorded extraction overhead |
| [Development seed check](results/seed-sensitivity/) and [figure](figures/seed-sensitivity.png) | 480 additional responses from two seeds on a fixed set of 20 development problems |
| [Coverage](results/coverage.json), [independent evaluation audit](results/heldout/diagnostics/final-evaluation-audit.json), and [frozen policies](results/frozen-policies/) | Record counts, verification of 8,100 policy selections, readable tree rules, and the documented Laya SDK rounding adjustment |

For direct answers, Qwen3-4B scored 134/150 in English, 84/150 in Bengali, and 67/150 in Telugu. For the same model, the accuracy-oriented router scored 292/450 without Laya and 293/450 with Laya. The corresponding average Qwen output lengths were 421 and 356 tokens. The token comparison excludes Laya extraction and does not measure end-to-end deployment speed.

[Interactive results and workflow](https://aryan1078.github.io/indic-step-lab/) · [Demo source](https://github.com/aryan1078/indic-step-lab)

## Reproduce the held-out evaluation

The [replay archive](replay-inputs.zip) contains the exact saved Qwen responses, both Laya feature caches, pinned benchmark records, original study source, and fitted policy artifacts. Its [SHA-256 checksum](replay-inputs.zip.sha256) covers the archive, and `CHECKSUMS.json` inside it lists checksums of its contents. Replay uses cached outputs, so it needs no GPU, weights or service credentials.

From this directory, using Python 3.11 or 3.12 in an isolated environment:

```sh
python -m pip install -r extension/requirements-analysis.txt
python -m zipfile -e replay-inputs.zip replay
cd extension
python -m experiment_next.final_protocol --source ../replay/frozen --output ../replay/recomputed verify
python -m experiment_next.final_protocol --source ../replay/frozen --output ../replay/recomputed evaluate --feature-cache ../replay/analysis/laya-test/features
```

Compare the regenerated files under `replay/recomputed/held-out-results/` with [the published tables](results/heldout/). The [analysis entry point](extension/experiment_next/final_protocol.py) implements seal verification and evaluation. The [Laya adapter](extension/experiment_next/laya_features.py), [Laya collection entry point](extension/collect_laya_test.py), and [diagnostic plotting source](extension/plot_endsem_diagnostics.py) are also included. New GPU inference and local Laya extraction use their own [inference](extension/requirements-inference.txt) and [Laya](extension/requirements-laya.txt) environments.

## Pinned configuration and sources

- [Qwen3 inference settings](config/local-nf4.json), [held-out evaluation plan](config/evaluation-plan.json), and [Laya feature protocol](config/laya-protocol.json).
- [MGSM paper](https://openreview.net/forum?id=fR3wGCk-IXp) and [benchmark provenance and licensing](../data/SOURCES.md). MGSM is the upstream source of the English, Bengali, and Telugu questions and numerical targets. The replay archive includes the MGSM and GSM8K license notices.
- [Qwen3 technical report](https://arxiv.org/abs/2505.09388) and [pinned multilingual Laya model card](https://huggingface.co/convaiinnovations/laya-multilingual/blob/1720e3e3357cfe1e281542e223f8273b0890ca34/README.md).
