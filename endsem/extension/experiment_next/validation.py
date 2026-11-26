from __future__ import annotations

from collections import defaultdict
import platform
import sys

from .core import EXPECTED_CONTEXT, complete_questions, digest, extension_fingerprint, load_experiment, now, sha, write_csv, write_json


def grouped_folds(questions, count):
    from sklearn.model_selection import GroupKFold
    groups = [row["problem_id"] for row in questions]
    folds = list(GroupKFold(n_splits=count).split(questions, groups=groups))
    seen = set()
    for train, valid in folds:
        train_groups = {groups[int(i)] for i in train}
        valid_groups = {groups[int(i)] for i in valid}
        if train_groups & valid_groups or seen & valid_groups:
            raise ValueError("Underlying problems overlap between folds")
        seen.update(valid_groups)
    if seen != set(groups):
        raise ValueError("Validation folds do not cover every underlying problem")
    return folds


def train_augmented(lookup, questions, config, feature_map):
    from sklearn.feature_extraction import DictVectorizer
    from sklearn.pipeline import make_pipeline
    from sklearn.tree import DecisionTreeClassifier
    from study.router import features
    training, labels = [], []
    for row in questions:
        successful = [b for b in config["budgets"] if lookup[row["problem_id"], row["language"], b]["correct"]]
        if successful:
            training.append({**features(row["question"], row["language"]),
                             **feature_map[row["problem_id"], row["language"]]})
            labels.append(min(successful))
    if not labels:
        return None
    estimator = make_pipeline(DictVectorizer(sparse=False), DecisionTreeClassifier(
        max_depth=config["router"]["max_depth"], min_samples_leaf=config["router"]["min_samples_leaf"],
        random_state=config["router"]["seed"]))
    return estimator.fit(training, labels)


def paired_comparison(predictions, model, candidate, baseline, config):
    from study.analysis import bootstrap_interval
    lookup = {(r["problem_id"], r["language"], r["policy"]): r
              for r in predictions if r["model"] == model}
    ids = sorted({p for p, _, _ in lookup})
    accuracy, tokens = [], []
    for problem_id in ids:
        pairs = [(lookup[problem_id, l, candidate], lookup[problem_id, l, baseline]) for l in config["languages"]]
        accuracy.append(sum(a["correct"] - b["correct"] for a, b in pairs) / len(pairs))
        tokens.append(sum(a["output_tokens"] - b["output_tokens"] for a, b in pairs) / len(pairs))
    low, high = bootstrap_interval(accuracy, **config["bootstrap"])
    t_low, t_high = bootstrap_interval(tokens, **config["bootstrap"])
    return {"model": model, "candidate": candidate, "baseline": baseline, "problem_ids": len(ids),
            "accuracy_difference": sum(accuracy) / len(ids), "ci_low": low, "ci_high": high,
            "mean_output_token_difference": sum(tokens) / len(ids),
            "token_ci_low": t_low, "token_ci_high": t_high}


def run_cv(source, output, scope="pilot", jev_client=None, model_filter=None):
    import sklearn
    import numpy
    config, manifest, records, rows, results = load_experiment(source)
    provider = getattr(jev_client, 'provider_name', 'jev')
    if provider not in ('jev', 'laya'):
        raise ValueError('Unsupported structural feature provider')
    from study.router import aggregate_metrics, evaluate_policies, fit_policy, native_lookup, features
    questions = complete_questions(config, manifest, records, rows, scope,model_filter)
    models=[model_filter] if model_filter else list(config['models'])
    folds = grouped_folds(questions, config["router"]["folds"])
    selected_ids = {row["problem_id"] for row in questions}
    selected_rows = [r for r in rows if r["problem_id"] in selected_ids and r['model'] in models]
    feature_map, feature_metadata = {}, []
    if jev_client is not None:
        for row in questions:
            features_for_question, metadata = jev_client.extract(row["question"], row["language"])
            feature_map[row["problem_id"], row["language"]] = features_for_question
            feature_metadata.append({"problem_id": row["problem_id"], "language": row["language"],
                                     "request_key": metadata["request_key"],
                                     "response_sha256": metadata["response_sha256"],
                                     "model": metadata["response"]["model"],
                                     "latency_seconds": metadata["latency_seconds"],
                                     "attempts": metadata["attempts"], "usage": metadata["response"]["usage"]})
        # Full coverage is required. Missing features never cause outcome-dependent exclusions.
        assert len(feature_map) == len(questions)
    predictions, fold_assignments, diagnostics = [], [], []
    for fold, (train_indices, valid_indices) in enumerate(folds):
        training = [questions[int(i)] for i in train_indices]
        validation = [questions[int(i)] for i in valid_indices]
        for row in validation:
            fold_assignments.append({"problem_id": row["problem_id"], "language": row["language"], "fold": fold})
        for model in models:
            lookup = native_lookup(selected_rows, model)
            policy = fit_policy(lookup, training, config)
            ablation = fit_policy(lookup, training, config, include_language=False)
            predictions.extend(evaluate_policies(lookup, validation, policy, ablation, model, fold))
            diagnostics.append({"model": model, "fold": fold,
                                **{k: v for k, v in policy.items() if k not in ("estimator",)}})
            if jev_client is not None:
                estimator = train_augmented(lookup, training, config, feature_map)
                for row in validation:
                    budget = policy["language_budgets"][row["language"]] if estimator is None else int(estimator.predict([
                        {**features(row["question"], row["language"]), **feature_map[row["problem_id"], row["language"]]}])[0])
                    answer = lookup[row["problem_id"], row["language"], budget]
                    predictions.append({"model": model, "problem_id": row["problem_id"], "language": row["language"],
                                        "policy": provider+"_router", "budget": budget, "correct": int(answer["correct"]),
                                        "output_tokens": answer["output_tokens"], "fold": fold})
    metrics = {"created_at": now(), "scope": f"exploratory_{scope}_grouped_cross_validation",
               "model_filter":model_filter,
               "warning": "Development-only estimates from single sampled responses; not held-out results or a final frozen router. No hyperparameter search performed.",
               "context_hash": EXPECTED_CONTEXT, "scored_rows_sha256": digest(sorted(selected_rows, key=lambda r: r["experiment_id"])),
               "extension_source_files": extension_fingerprint(),
               "source_raw_files": {p.name: sha(p) for p in sorted((results / "raw").glob("*.jsonl")) if p.stem in models},
               "analysis_versions": {"python": sys.version, "platform": platform.platform(), "sklearn": sklearn.__version__, "numpy": numpy.__version__},
               "question_language_pairs_per_model": len(questions), "independent_problem_ids": len(selected_ids),
               "folds": config["router"]["folds"], "router_settings": config["router"],
               "target": "Smallest requested native budget with a strictly correct saved response; no-success examples excluded only from fitting, retained in validation.",
               "selection": "All model fitting and fixed-budget selection use training groups only; translations share a fold and models use identical folds.",
               "jev": {"evaluated": jev_client is not None and provider == 'jev',
                       "feature_records": feature_metadata if provider == 'jev' else []},
               "feature_provider": provider if jev_client is not None else None,
               "fold_diagnostics": diagnostics, **aggregate_metrics(predictions, config)}
    if jev_client is not None:
        metrics[provider+"_paired_contrasts"] = [paired_comparison(predictions, model, provider+"_router", baseline, config)
                                           for model in models
                                           for baseline in ("router", "always_8", "dev_best_global", "dev_best_language")]
        metrics[provider+"_overhead"] = {
            "unique_requests": len(feature_metadata),
            "input_tokens": sum(r["usage"]["input_tokens"] for r in feature_metadata),
            "output_tokens": sum(r["usage"]["output_tokens"] for r in feature_metadata),
            "mean_latency_seconds_including_retries": sum(r["latency_seconds"] for r in feature_metadata) / len(feature_metadata),
            "note": "Features are shared by both solvers. These are recorded extraction costs, not zero-cost routing. Failed attempts without a response may incur additional unobserved billable usage; reconcile provider billing."}
        if provider == 'laya':
            metrics['laya'] = {'evaluated': True, 'feature_records': feature_metadata,
                               'protocol_sha256': jev_client.protocol_hash}
            metrics['laya_overhead']['api_charge_usd'] = 0
            metrics['laya_overhead']['note'] = 'Genuine local CPU extraction, shared by both solvers. No API fees. Timing includes tokenization checks and inference, but excludes model download/loading. Cached replay is not live extraction latency.'
    mode = provider+"-cv" if jev_client is not None else "baseline-cv"
    directory = output / (f"{scope}-{mode}"+(f'-{model_filter}' if model_filter else ''))
    write_json(directory / "metrics.json", metrics)
    write_csv(directory / "summary.csv", metrics["summary"])
    write_csv(directory / "language-summary.csv", metrics["language_summary"])
    write_csv(directory / "predictions.csv", predictions)
    write_csv(directory / "folds.csv", sorted(fold_assignments, key=lambda r: (r["problem_id"], r["language"])))
    write_json(directory / "paired-contrasts.json", metrics.get(provider+"_paired_contrasts", metrics["paired_contrasts"]))
    return metrics
