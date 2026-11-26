INTERNAL MACHINE-GENERATED ANALYSIS. NOT HUMAN-AUTHORED SUBMISSION TEXT.

# Frozen held-out evaluation

All nine frozen policies are evaluated on 150 underlying test problems in three languages. No policy is retrained on these results. Strict final-number scoring is primary; human semantic review is pending.

| Model | Policy | Accuracy | Mean Qwen output tokens |
|---|---|---:|---:|
| qwen3-1.7b | accuracy_router | 25.8% | 580.3 |
| qwen3-1.7b | accuracy_router_without_language | 29.3% | 479.5 |
| qwen3-1.7b | always_8 | 23.1% | 527.0 |
| qwen3-1.7b | dev_best_global | 31.8% | 778.6 |
| qwen3-1.7b | dev_best_language | 30.7% | 655.8 |
| qwen3-1.7b | laya_accuracy_router | 23.6% | 494.2 |
| qwen3-1.7b | laya_router | 19.1% | 280.7 |
| qwen3-1.7b | router | 18.7% | 270.1 |
| qwen3-1.7b | router_without_language | 19.6% | 344.0 |
| qwen3-4b | accuracy_router | 64.9% | 421.1 |
| qwen3-4b | accuracy_router_without_language | 65.1% | 381.1 |
| qwen3-4b | always_8 | 65.1% | 538.9 |
| qwen3-4b | dev_best_global | 64.4% | 342.2 |
| qwen3-4b | dev_best_language | 66.4% | 338.0 |
| qwen3-4b | laya_accuracy_router | 65.1% | 355.8 |
| qwen3-4b | laya_router | 63.3% | 392.3 |
| qwen3-4b | router | 63.3% | 392.3 |
| qwen3-4b | router_without_language | 63.3% | 392.3 |

Local Laya extraction has no API fees but its compute cost is separate from Qwen output length. Confidence intervals and paired differences are in the machine-readable tables. Secondary numbering-format sensitivity does not replace primary scores.

## Technical serialization addendum

After generation began, one local Laya response was rejected because the pinned SDK rounded two binary probabilities to 0.2929 and 0.7070 (sum 0.9999). The acceptance tolerance was corrected from 0.00001 to 0.000100001, matching four-decimal serialization. The raw probabilities and the positive feature scores are preserved exactly. No model was retrained, and no feature definition, inference setting, fitted policy or answer scorer changed. This fix used no Qwen test correctness information. The original pre-test lock and validator are retained alongside the addendum; the current seal records the validator correction.
