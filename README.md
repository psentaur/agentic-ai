# Indic-ted

How much do the language of a question and the number of requested explanation steps change a model's maths accuracy? We tested **Qwen3-1.7B and Qwen3-4B** on the same grade-school problems in **English, Bengali, and Telugu**. We also tested whether a simple router could choose a useful step count for each question.

[Explore the interactive demo](https://aryan1078.github.io/indic-step-lab/) · [Browse the results](endsem/README.md#results) · [Reproduce the evaluation](endsem/README.md#reproduce-the-held-out-evaluation)

## What we found

**Direct-answer accuracy differed across languages.** Both models answered the same 150 held-out problems in English, Bengali, and Telugu.

| Model | English | Bengali | Telugu |
| --- | ---: | ---: | ---: |
| Qwen3-1.7B | 18/150 (12.0%) | 13/150 (8.7%) | 5/150 (3.3%) |
| Qwen3-4B | 134/150 (89.3%) | 84/150 (56.0%) | 67/150 (44.7%) |

**Asking for 16 steps had opposite effects on the two models in English.** The smaller model went from **18 to 77** correct answers. The larger model went from **134 to 116**. Changing the explanation language also mattered. For example, the larger model's best Telugu score came from asking for four steps in English. [All 46 test conditions](endsem/results/heldout/conditions/summary.csv)

![Held-out accuracy curves for both Qwen3 models across English, Bengali, and Telugu. Dashed lines show English explanations for Bengali and Telugu questions.](endsem/figures/heldout-accuracy-curves.png)

### What Laya changed

Laya supplied clues about each question, such as whether it involved fractions or unit conversions. The router used those clues to choose how many steps to request. On Qwen3-4B, adding Laya shortened the replies selected by the accuracy-oriented router, with nearly the same score. The fixed step count per language had the highest recorded accuracy of these three policies.

| Qwen3-4B policy | Correct / 450 | Accuracy | Mean Qwen output tokens |
| --- | ---: | ---: | ---: |
| One fixed step count per language | 299 | 66.4% | 338 |
| Accuracy-oriented router | 292 | 64.9% | 421 |
| Accuracy-oriented router with Laya | 293 | 65.1% | 356 |

The token counts cover the selected Qwen replies. Laya extraction has its own compute cost. [All nine policies per model](endsem/results/heldout/summary.csv) · [Paired Laya comparisons](endsem/results/heldout/diagnostics/matched-laya-effects.csv)

## How we tested

1. **Start with matched questions.** Take 250 problems from [Multilingual Grade School Math](https://openreview.net/forum?id=fR3wGCk-IXp), each available in all three languages. Use 100 problem IDs for development and 150 for the final test. Keep all translations of a problem in the same split.
2. **Change the prompt.** Ask for a direct answer or for 2, 4, 8, or 16 numbered steps. For Bengali and Telugu questions, also test each explanation length in English. Run the same grid for both models. The study recorded **4,600 development replies and 6,900 test replies**.
3. **Score the final number.** Compare the numerical answer with the benchmark key. The scores measure final-answer accuracy. A separate check shows how accepting an additional answer format changes those scores. [Answer-format check](endsem/results/heldout/format-sensitivity/summary.csv)
4. **Test frozen rules and routers.** Use development answers to choose fixed step counts and fit two router designs. On the test set, each policy selects a step count for each question and is scored using the corresponding saved reply. The Laya comparison uses **750 cached feature records** across development and test. [Evaluation plan](endsem/config/evaluation-plan.json)

The experiment covers grade-school maths and two models from one family. It leaves explanation correctness and live routing speed outside the evaluation.

## Data, code, and replay

| If you want to… | Start here |
| --- | --- |
| Inspect every score and routing decision | [Test results](endsem/results/heldout/) and [per-question predictions](endsem/results/heldout/predictions.csv) |
| Inspect the prompts, grading, or routing code | [Prompts](study/prompts.py), [numerical grading](study/scoring.py), and [final evaluation code](endsem/extension/experiment_next/final_protocol.py) |
| See what was fixed before testing | [Pinned model settings](endsem/config/local-nf4.json), [Laya protocol](endsem/config/laya-protocol.json), and [frozen rules](endsem/results/frozen-policies/) |
| Recalculate the final results | [Offline replay instructions](endsem/README.md#reproduce-the-held-out-evaluation), [replay archive](endsem/replay-inputs.zip), and [archive checksum](endsem/replay-inputs.zip.sha256) |
| Check where the benchmark records came from | [Dataset sources, revision, and licenses](data/SOURCES.md) |

The replay archive includes all **11,500 recorded Qwen replies**, both Laya caches, and the frozen policies. After installing the analysis dependencies, you can reproduce the evaluation without a GPU or model downloads. [Independent audit of the 8,100 policy selections](endsem/results/heldout/diagnostics/final-evaluation-audit.json)

## Team and course

Aryan Srivastava, Praptipriya Phukon, Sushma Gandham, and Mukthish Babu. Mentor — Dhruv Kumar. CS G569 · Agentic AI · BITS Pilani.

[Mid-semester pilot report](output/pdf/final-report.pdf) · [Original project plan](TEAM_PLAN.md)
