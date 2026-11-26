"""Exploratory accuracy-oriented control; not a replacement for the original target.

For each training question, learn the vector of observed correctness at all five
native budgets, including all-failure examples. A shared small regression tree
estimates leaf-average success rates. Choose the largest estimated success rate;
ties choose the smaller requested budget. No token-cost weight is tuned.
"""
from __future__ import annotations

from collections import Counter

from .core import EXPECTED_CONTEXT, complete_questions, digest, extension_fingerprint, load_experiment, now, write_csv, write_json
from .validation import grouped_folds, paired_comparison


def fit_accuracy_policy(lookup, questions, config, include_language=True, feature_map=None):
    from sklearn.feature_extraction import DictVectorizer
    from sklearn.pipeline import make_pipeline
    from sklearn.tree import DecisionTreeRegressor
    from study.router import features
    inputs, targets = [], []
    for row in questions:
        extra = feature_map[row["problem_id"], row["language"]] if feature_map is not None else {}
        inputs.append({**features(row["question"], row["language"], include_language), **extra})
        targets.append([int(lookup[row["problem_id"], row["language"], budget]["correct"]) for budget in config["budgets"]])
    estimator = make_pipeline(DictVectorizer(sparse=False), DecisionTreeRegressor(
        max_depth=config["router"]["max_depth"], min_samples_leaf=config["router"]["min_samples_leaf"],
        random_state=config["router"]["seed"]))
    estimator.fit(inputs, targets)
    return {"estimator": estimator, "include_language": include_language,
            "training_questions": len(questions), "budgets": config["budgets"]}


def predict_accuracy(policy, question, language, extra=None):
    from study.router import features
    probabilities = policy["estimator"].predict([{**features(question, language, policy["include_language"]), **(extra or {})}])[0]
    index = max(range(len(policy["budgets"])), key=lambda i: (float(probabilities[i]), -policy["budgets"][i]))
    return policy["budgets"][index], [float(v) for v in probabilities]


def run_accuracy_control(source, output, scope="pilot", jev_client=None):
    config, manifest, records, rows, _ = load_experiment(source)
    provider = getattr(jev_client, 'provider_name', 'jev')
    if provider not in ('jev', 'laya'):
        raise ValueError('Unsupported structural feature provider')
    from study.router import aggregate_metrics, evaluate_policies, fit_policy, native_lookup
    questions = complete_questions(config, manifest, records, rows, scope)
    folds = grouped_folds(questions, config["router"]["folds"])
    feature_map = {} if jev_client is not None else None
    feature_sources = []
    if jev_client is not None:
        for row in questions:
            values, metadata = jev_client.extract(row["question"], row["language"])
            feature_map[row["problem_id"], row["language"]] = values
            feature_sources.append({"request_key": metadata["request_key"], "response_sha256": metadata["response_sha256"],
                                    "latency_seconds": metadata["latency_seconds"], "usage": metadata["response"]["usage"]})
    predictions = []
    for fold, (train_indices, valid_indices) in enumerate(folds):
        training = [questions[int(i)] for i in train_indices]
        validation = [questions[int(i)] for i in valid_indices]
        for model in config["models"]:
            lookup = native_lookup(rows, model)
            original = fit_policy(lookup, training, config)
            original_ablation = fit_policy(lookup, training, config, include_language=False)
            predictions.extend(evaluate_policies(lookup, validation, original, original_ablation, model, fold))
            variants = {"accuracy_router": fit_accuracy_policy(lookup, training, config),
                        "accuracy_router_without_language": fit_accuracy_policy(lookup, training, config, False)}
            if feature_map is not None:
                variants[provider+"_accuracy_router"] = fit_accuracy_policy(lookup, training, config, feature_map=feature_map)
            for row in validation:
                for name, policy in variants.items():
                    extra = feature_map[row["problem_id"], row["language"]] if name == provider+"_accuracy_router" else None
                    budget, probability_vector = predict_accuracy(policy, row["question"], row["language"], extra)
                    answer = lookup[row["problem_id"], row["language"], budget]
                    predictions.append({"model": model, "problem_id": row["problem_id"], "language": row["language"],
                                        "policy": name, "budget": budget, "correct": int(answer["correct"]),
                                        "output_tokens": answer["output_tokens"], "fold": fold,
                                        "training_leaf_success_estimates": probability_vector})
    comparisons = [paired_comparison(predictions, model, "accuracy_router", baseline, config)
                   for model in config["models"] for baseline in ("router", "always_8", "dev_best_global", "dev_best_language")]
    if feature_map is not None:
        comparisons += [paired_comparison(predictions, model, provider+"_accuracy_router", baseline, config)
                        for model in config["models"] for baseline in ("accuracy_router", "dev_best_language")]
    policies = sorted({r["policy"] for r in predictions})
    metrics = {"created_at": now(), "scope": f"exploratory_{scope}_accuracy_control",
               "context_hash": EXPECTED_CONTEXT, "extension_source_files": extension_fingerprint(),
               "scored_rows_hash": digest(sorted([r for r in rows if r["problem_id"] in {q["problem_id"] for q in questions}], key=lambda r:r["experiment_id"])),
               "warning": "Secondary development analysis proposed after inspecting the original pilot router. Not held-out performance. No final policy is selected or frozen here.",
               "method": "Multi-output regression tree, max_depth=3, min_samples_leaf=10, seed=42. All training-fold questions included; five observed native correctness outcomes as targets. Select greatest leaf-average success estimate, smaller budget on ties. No cost weight or hyperparameter search.",
               "comparison_limit": "Relative to the original router, target, classifier/regressor type and inclusion of no-success training cases all change. Differences cannot be attributed to one of these changes alone. The Jev versus no-Jev comparison within this control changes only the features.",
               "probability_note": "Leaf frequencies are estimates from sampled training outputs, not externally calibrated probabilities of future answer correctness.",
               "jev": {"evaluated": feature_map is not None and provider == 'jev', "feature_sources": feature_sources if provider == 'jev' else [],
                       "cost_note": "Cached feature latency/usage remain real extraction costs. Failed billable attempts without a usage response need provider reconciliation."},
               "predicted_budget_counts": {model:{policy:dict(Counter(r["budget"] for r in predictions if r["model"]==model and r["policy"]==policy)) for policy in policies} for model in config["models"]},
               **aggregate_metrics(predictions, config), "accuracy_control_contrasts": comparisons}
    if feature_map is not None and provider == 'laya':
        metrics['laya'] = {'evaluated': True, 'feature_sources': feature_sources,
                           'protocol_sha256': jev_client.protocol_hash, 'api_charge_usd': 0,
                           'cost_note': 'Local extraction still uses compute time. Scores are not verified calibrated probabilities of structural truth.'}
    metrics['feature_provider'] = provider if feature_map is not None else None
    directory = output / f"{scope}-accuracy-control" / ("with-"+provider if feature_map is not None else "baseline")
    write_json(directory / "metrics.json", metrics)
    write_csv(directory / "summary.csv", metrics["summary"])
    write_csv(directory / "predictions.csv", predictions)
    write_json(directory / "paired-contrasts.json", comparisons)
    return metrics
