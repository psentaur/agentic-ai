"""Final pre-test policy lock and held-out evaluation; original study code stays intact."""
from __future__ import annotations

import importlib.metadata
from pathlib import Path
import shutil
import sys
import time

from .core import EXPECTED_CONTEXT, digest, now, read_json, sha, snapshot, write_csv, write_json
from .laya_features import LayaClient

POLICIES = ['always_8', 'dev_best_global', 'dev_best_language', 'router',
            'router_without_language', 'laya_router', 'accuracy_router',
            'accuracy_router_without_language', 'laya_accuracy_router']
CODE_FILES = ['final_protocol.py', 'laya_features.py', 'jev.py', 'accuracy_router.py',
              'validation.py', 'core.py', 'format_sensitivity.py', 'figures.py', 'provenance_audit.py',
              'checkpoint_control.py', 'storage_control.py']
ENTRY_FILES = ['resume_test.py', 'collect_laya_test.py']


def load_source(source):
    source = Path(source).resolve()
    if 'study' in sys.modules and Path(sys.modules['study'].__file__).resolve().parent.parent != source:
        raise ValueError('A different scientific source is imported; use a fresh process')
    sys.path.insert(0, str(source))
    from study.common import load_config, context_hash
    from study.data import load_data
    config = load_config(source/'configs/local-nf4.json')
    manifest, records = load_data(config, source/'data')
    if context_hash(config, manifest) != EXPECTED_CONTEXT:
        raise ValueError('Original source/configuration/data context changed')
    return config, manifest, records, source/'results/local-nf4-v1'


def verify_final_freeze(source, *, check_code=True):
    config, manifest, records, results = load_source(source)
    from study.results import verify_freeze
    freeze = verify_freeze(results/'freeze.json', EXPECTED_CONTEXT)
    seal = read_json(results/'final-freeze-seal.json')
    if seal.get('freeze_sha256') != sha(results/'freeze.json'):
        raise ValueError('The final freeze file changed after it was sealed')
    final = freeze.get('final_evaluation')
    if (not isinstance(final, dict) or final.get('schema_version') != 1
            or final.get('policies') != POLICIES or final.get('laya_protocol_path') != 'router/final/laya-protocol.json'
            or freeze.get('test_ids') != manifest['splits']['test']):
        raise ValueError('A complete final Laya protocol lock is required, not a baseline-only freeze')
    protocol_path = results/final['laya_protocol_path']
    protocol = read_json(protocol_path)
    if digest(protocol) != final['laya_protocol_sha256']:
        raise ValueError('Frozen Laya feature protocol changed')
    LayaClient(results/'router/final/development-features', protocol)
    if check_code:
        folder = Path(__file__).parent
        for name, expected in final['evaluation_code_sha256'].items():
            if sha(folder/name) != expected:
                raise ValueError('Frozen evaluation code changed: '+name)
        for name, expected in final['entrypoint_sha256'].items():
            if sha(folder.parent/name) != expected:
                raise ValueError('Frozen test entry point changed: '+name)
    from study.results import load_scored
    # A concurrent durable append can be observed between write and newline/fsync.
    # Retry the read briefly; never repair/drop records or ignore a persistent error.
    for attempt in range(5):
        try:
            rows = load_scored(config, manifest, records, results)
            break
        except ValueError as error:
            if 'Invalid JSON at ' not in str(error) or attempt == 4:
                raise
            time.sleep(.2)
    development = [r for r in rows if r['split'] == 'development']
    if len(development) != 4600:
        raise ValueError('Frozen development grid is incomplete')
    return config, manifest, records, rows, results, freeze, protocol


def prepare_final_freeze(source, laya_output, output):
    """Fit from development only, verify staged files, then atomically publish the lock."""
    import joblib
    from .core import load_experiment, complete_questions
    from .accuracy_router import fit_accuracy_policy
    from .validation import train_augmented
    source, output = Path(source).resolve(), Path(output).resolve()
    if output == source or source in output.parents:
        raise ValueError('Staged analysis must stay outside the scientific source')
    config, manifest, records, rows, results = load_experiment(source)
    if (results/'freeze.json').exists():
        raise ValueError('Final lock already exists; never overwrite/retrain after test access')
    questions = complete_questions(config, manifest, records, rows, 'development')
    protocol = read_json(Path(laya_output)/'protocol.json')
    client = LayaClient(Path(laya_output)/'features', protocol)
    feature_map, cache_files = {}, []
    for row in questions:
        values, metadata = client.extract(row['question'], row['language'])
        feature_map[row['problem_id'], row['language']] = values
        cache_files.append(client.cache/(metadata['request_key']+'.json'))
    if len(feature_map) != 300:
        raise ValueError('Require all 300 genuine development features')
    stage = Path(output).resolve()/('staged-'+now().replace(':','').replace('.','-'))
    stage.mkdir(parents=True, exist_ok=False)
    before = snapshot(source)
    from study.router import train, native_lookup
    train(config, manifest, records, rows, stage)
    versions = {name: importlib.metadata.version(name) for name in ('scikit-learn', 'numpy', 'joblib')}
    for model in config['models']:
        lookup = native_lookup(rows, model)
        policies = {'laya_router': train_augmented(lookup, questions, config, feature_map),
                    'accuracy_router': fit_accuracy_policy(lookup, questions, config),
                    'accuracy_router_without_language': fit_accuracy_policy(lookup, questions, config, False),
                    'laya_accuracy_router': fit_accuracy_policy(lookup, questions, config, feature_map=feature_map)}
        joblib.dump({'model': model, 'policies': policies, 'analysis_versions': versions,
                     'laya_protocol_sha256': digest(protocol)}, stage/'router'/f'{model}-extended.joblib')
    final_dir = stage/'router/final'
    final_dir.mkdir()
    write_json(final_dir/'laya-protocol.json', protocol)
    for path in cache_files:
        destination = final_dir/'development-features'/path.name
        destination.parent.mkdir(exist_ok=True)
        shutil.copyfile(path, destination)
    package = Path(__file__).parent
    for path in [*(package/name for name in CODE_FILES), *(package.parent/name for name in ENTRY_FILES)]:
        destination = final_dir/'code'/path.name
        destination.parent.mkdir(exist_ok=True)
        shutil.copyfile(path, destination)
    protocol_note = {
        'created_at': now(), 'stage': 'Locked after development and before test generation',
        'policies': POLICIES, 'primary_score': 'Unchanged strict numeric FINAL_ANSWER scorer; parsing failures and truncations remain in denominators',
        'secondary_score': 'Frozen numbered-prefix sensitivity only; never overwrites primary scores',
        'routing_scope': 'Native explanation budgets only. English-pivot conditions are evaluated as curves, not language-routing policies.',
        'comparisons': {'original': ['router vs always_8, dev_best_global, dev_best_language, router_without_language',
                                    'laya_router vs router, always_8, dev_best_global, dev_best_language'],
                        'secondary': ['accuracy_router vs router, dev_best_global, dev_best_language',
                                      'laya_accuracy_router vs accuracy_router, dev_best_global, dev_best_language']},
        'uncertainty': 'Original 2,000 bootstrap resamples, seed 42, grouped by problem ID. Fixed held-out predictions; no refitting inside resamples. Unadjusted exploratory intervals.',
        'development_selection': 'Original design plus explicitly secondary accuracy-oriented variants selected during development; not preregistered before development.',
        'no_test_tuning': 'No fitting, prompt/schema/threshold changes or policy selection using held-out outcomes. All nine policies reported for both solvers.',
        'missing_features': 'Complete-case dropping forbidden. A complete 450-record genuine feature grid is required for extended test evaluation. Deployment fallback does not stand in for missing experimental features.',
        'explanation_semantics': 'Automatic scores do not verify explanations. Independent human checks remain pending.',
        'cost': 'No Jev or paid API. Report local Laya extraction work separately from Qwen response tokens and generation time.',
        'expected_test': {'underlying_problems': 150, 'question_language_pairs': 450,
                          'qwen_responses': 6900, 'laya_feature_records': 450},
        'analysis_versions': versions}
    write_json(final_dir/'evaluation-plan.json', protocol_note)
    frozen = read_json(stage/'freeze.json')
    frozen['artifacts'] = [{'path': p.relative_to(stage).as_posix(), 'sha256': sha(p)}
                           for p in sorted((stage/'router').rglob('*')) if p.is_file()]
    frozen['final_evaluation'] = {
        'schema_version': 1, 'policies': POLICIES, 'laya_protocol_path': 'router/final/laya-protocol.json',
        'laya_protocol_sha256': digest(protocol), 'analysis_versions': versions,
        'evaluation_code_sha256': {name: sha(package/name) for name in CODE_FILES},
        'entrypoint_sha256': {name: sha(package.parent/name) for name in ENTRY_FILES},
        'plan_path': 'router/final/evaluation-plan.json'}
    write_json(stage/'freeze.json', frozen)
    from study.results import verify_freeze
    verify_freeze(stage/'freeze.json', EXPECTED_CONTEXT)
    if before != snapshot(source):
        raise ValueError('Scientific source or development responses changed while fitting')
    for artifact in frozen['artifacts']:
        target = results/artifact['path']
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(stage/artifact['path'], target)
    # Publish last: original held-out runner stays locked until all artifacts exist.
    write_json(results/'freeze.json', frozen)
    write_json(results/'final-freeze-seal.json', {'freeze_sha256': sha(results/'freeze.json'), 'sealed_at': now()})
    verify_final_freeze(source)
    write_json(Path(output)/'freeze-receipt.json', {'created_at': now(), 'freeze_sha256': sha(results/'freeze.json'),
               'freeze_path': str(results/'freeze.json'), 'artifacts': len(frozen['artifacts']),
               'policies': POLICIES, 'test_outputs_at_lock': 0, 'development_responses': len(rows)})
    return frozen


def predict_extended(baseline, extended, question, language, structural):
    from study.router import features
    from .accuracy_router import predict_accuracy
    chosen = {}
    estimator = extended['policies']['laya_router']
    chosen['laya_router'] = (baseline['policy']['language_budgets'][language] if estimator is None else
        int(estimator.predict([{**features(question, language), **structural}])[0]))
    for name in ('accuracy_router', 'accuracy_router_without_language', 'laya_accuracy_router'):
        chosen[name] = predict_accuracy(extended['policies'][name], question, language,
                                       structural if name == 'laya_accuracy_router' else None)[0]
    return chosen


def evaluate_final(source, feature_cache, output):
    """Score complete held-out grids using already-fitted policies; never fits anything."""
    import joblib
    source, output = Path(source).resolve(), Path(output).resolve()
    if output == source or source in output.parents:
        raise ValueError('Held-out analysis output must stay outside the scientific source')
    config, manifest, records, rows, results, freeze, protocol = verify_final_freeze(source)
    from study.prompts import build_grid
    from study.router import evaluate_policies, aggregate_metrics, native_lookup
    from .validation import paired_comparison
    for name, expected in freeze['final_evaluation']['analysis_versions'].items():
        if importlib.metadata.version(name) != expected:
            raise ValueError('Restore frozen analysis dependency: '+name)
    expected_ids = {r['experiment_id'] for r in build_grid(config, manifest, records, 'test', EXPECTED_CONTEXT)}
    selected = [r for r in rows if r['split'] == 'test']
    if len(selected) != 6900 or {r['experiment_id'] for r in selected} != expected_ids:
        raise ValueError('Complete all 6,900 held-out responses before final aggregate evaluation')
    from .provenance_audit import audit_rows
    provenance = audit_rows(selected, config, read_json(results/'raw/environment.json'))
    if not provenance['passed']:
        raise ValueError('Held-out recorded provenance or output boundaries failed verification')
    questions = sorted([r for r in records if r['split'] == 'test'], key=lambda r:(r['problem_id'],r['language']))
    client = LayaClient(feature_cache, protocol)
    structural, feature_records = {}, []
    for row in questions:
        values, metadata = client.extract(row['question'], row['language'])
        structural[row['problem_id'], row['language']] = values
        feature_records.append({'problem_id': row['problem_id'], 'language': row['language'],
                                'request_key': metadata['request_key'], 'response_sha256': metadata['response_sha256'],
                                'latency_seconds': metadata['latency_seconds'], 'usage': metadata['response']['usage']})
    predictions = []
    for model in config['models']:
        baseline = joblib.load(results/'router'/f'{model}.joblib')
        extended = joblib.load(results/'router'/f'{model}-extended.joblib')
        if extended['laya_protocol_sha256'] != digest(protocol):
            raise ValueError('Extended artifact uses a different feature protocol')
        lookup = native_lookup(selected, model)
        predictions += evaluate_policies(lookup, questions, baseline['policy'], baseline['ablation'], model)
        for row in questions:
            choices = predict_extended(baseline, extended, row['question'], row['language'],
                                       structural[row['problem_id'], row['language']])
            for policy, budget in choices.items():
                answer = lookup[row['problem_id'], row['language'], budget]
                predictions.append({'model': model, 'problem_id': row['problem_id'], 'language': row['language'],
                                    'policy': policy, 'budget': budget, 'correct': int(answer['correct']),
                                    'output_tokens': answer['output_tokens'], 'fold': None})
    if len(predictions) != 2*450*len(POLICIES):
        raise ValueError('Final policy evaluation is not complete')
    contrasts = [paired_comparison(predictions, model, candidate, control, config)
                 for model in config['models']
                 for candidate, controls in [('laya_router', ['router','always_8','dev_best_global','dev_best_language']),
                      ('accuracy_router', ['router','dev_best_global','dev_best_language']),
                      ('laya_accuracy_router', ['accuracy_router','dev_best_global','dev_best_language'])]
                 for control in controls]
    metrics = {'created_at': now(), 'phase': 'held_out_test', 'freeze_sha256': sha(results/'freeze.json'),
               'qwen_responses': len(selected), 'laya_feature_records': len(feature_records),
               'feature_provenance': feature_records, 'extended_paired_contrasts': contrasts,
               'api_charge_usd': 0, 'human_semantic_review': 'pending', **aggregate_metrics(predictions, config)}
    output = Path(output)
    write_json(output/'metrics.json', metrics)
    write_json(output/'provenance-audit.json', provenance)
    write_csv(output/'summary.csv', metrics['summary'])
    write_csv(output/'language-summary.csv', metrics['language_summary'])
    write_csv(output/'predictions.csv', predictions)
    write_csv(output/'paired-contrasts.csv', contrasts)
    from study.analysis import balanced_rows, summarize, paired_contrasts
    balanced, ids = balanced_rows(config, manifest, records, rows, 'test')
    condition_summary = summarize(balanced, config)
    condition_dir = output/'conditions'
    write_json(condition_dir/'analysis.json', {'problem_ids': len(ids), 'summary': condition_summary,
                                             'paired_contrasts': paired_contrasts(balanced,config)})
    write_csv(condition_dir/'summary.csv', condition_summary)
    from .figures import accuracy_curves
    accuracy_curves(condition_summary, condition_dir, len(ids), phase_label='Held-out test')
    from .format_sensitivity import analyze_format
    analyze_format(balanced, records, config, output/'format-sensitivity')
    lines = ['# Frozen held-out evaluation', '', 'All nine frozen policies are evaluated on 150 underlying test problems in three languages. No policy is retrained on these results. Strict final-number scoring is primary; human semantic review is pending.', '',
             '| Model | Policy | Accuracy | Mean Qwen output tokens |', '|---|---|---:|---:|']
    for row in metrics['summary']:
        lines.append(f"| {row['model']} | {row['policy']} | {row['accuracy']*100:.1f}% | {row['mean_output_tokens']:.1f} |")
    lines += ['', 'Local Laya extraction has no API fees but its compute cost is separate from Qwen output length. Confidence intervals and paired differences are in the machine-readable tables. Secondary numbering-format sensitivity does not replace primary scores.', '']
    (output/'report.md').write_text('\n'.join(lines), encoding='utf-8')
    return metrics


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    commands = parser.add_subparsers(dest='command', required=True)
    prepare = commands.add_parser('prepare')
    prepare.add_argument('--laya-development', type=Path, required=True)
    commands.add_parser('verify')
    evaluate = commands.add_parser('evaluate')
    evaluate.add_argument('--feature-cache', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'prepare':
        freeze = prepare_final_freeze(args.source, args.laya_development, args.output)
        print({'status':'frozen','policies':freeze['final_evaluation']['policies'],
               'development_responses':freeze['development_responses']})
    elif args.command == 'verify':
        _,_,_,rows,_,freeze,_ = verify_final_freeze(args.source)
        print({'status':'verified','policies':freeze['final_evaluation']['policies'],
               'test_outputs':sum(r['split']=='test' for r in rows)})
    else:
        metrics = evaluate_final(args.source, args.feature_cache, args.output/'held-out-results')
        print({'status':'complete','qwen_responses':metrics['qwen_responses'],
               'laya_feature_records':metrics['laya_feature_records']})


if __name__ == '__main__':
    main()
