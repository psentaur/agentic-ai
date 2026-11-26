"""Development analysis after a validated complete grid; never freezes or opens test."""
from pathlib import Path

from .core import EXPECTED_CONTEXT, complete_questions, load_experiment, now, read_json, sha, write_csv, write_json


def run_postrun(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output == source or source in output.parents:
        raise ValueError('Derived analysis must stay outside the scientific source')
    config, manifest, records, rows, results = load_experiment(source)
    from study.results import coverage
    counts = coverage(config, manifest, records, rows)
    status_path = output / 'development-analysis-status.json'
    if counts['development']['complete'] != counts['development']['expected']:
        status = {'checked_at':now(),'status':'waiting_for_complete_development',
                  'coverage':counts,'note':'No partial grid is represented as full development validation.'}
        write_json(status_path,status)
        return status
    complete_questions(config,manifest,records,rows,'development')
    from study.analysis import balanced_rows, summarize, paired_contrasts
    from study.common import write_jsonl
    from .validation import run_cv
    from .accuracy_router import run_accuracy_control
    write_json(status_path,{'checked_at':now(),'status':'running_development_analysis','coverage':counts})
    try:
        selected, ids = balanced_rows(config,manifest,records,rows,'development')
        if len(selected) != 4600 or len(ids) != 100:
            raise ValueError('Unexpected balanced development cohort')
        summary, contrasts = summarize(selected,config), paired_contrasts(selected,config)
        directory = output/'full-development'
        from .provenance_audit import audit_rows
        provenance=audit_rows(selected,config,read_json(results/'raw/environment.json'))
        write_json(directory/'provenance-audit.json',provenance)
        if not provenance['passed']:
            raise ValueError('Recorded provenance checks failed; inspect provenance-audit.json before interpreting results')
        write_jsonl(directory/'scored/development.jsonl',selected)
        write_csv(directory/'conditions/summary.csv',summary)
        write_csv(directory/'conditions/paired-contrasts.csv',contrasts)
        report = {'created_at':now(),'phase':'development','context_hash':EXPECTED_CONTEXT,
                  'balanced_problem_ids':ids,'responses':len(selected),'summary':summary,'contrasts':contrasts,
                  'raw_file_sha256':{p.name:sha(p) for p in (results/'raw').glob('*.jsonl') if not p.name.endswith('.errors.jsonl')},
                  'notes':['Development estimates only; held-out test remains locked.',
                           'Some outputs were collected on battery. Do not pool latencies as an AC-powered benchmark.',
                           'Script and step counts are not semantic verification of explanations.',
                           'Jev features have not been fabricated or evaluated without genuine cached responses.']}
        write_json(directory/'conditions/analysis.json',report)
        from .figures import accuracy_curves
        accuracy_curves(summary,directory/'conditions',len(ids))
        baseline = run_cv(source,directory,'development')
        accuracy = run_accuracy_control(source,directory,'development')
        from .format_sensitivity import analyze_format
        formatting=analyze_format(selected,records,config,directory/'format-sensitivity')
        from .runtime_plan import estimate_runtime
        runtime=estimate_runtime(selected,config,manifest,records,results,directory)
        policy_names={'always_8':'Always request eight steps','dev_best_global':'One fixed step count',
                      'dev_best_language':'One fixed step count per language','router':'Tree using question features',
                      'router_without_language':'Question-feature tree without language',
                      'accuracy_router':'Tree choosing the highest estimated success rate',
                      'accuracy_router_without_language':'Tree using success estimates without language'}
        lines=['# Full development analysis','',
               'All 4,600 planned development responses have been validated. There are 100 underlying problems in three languages. These are development results, not held-out test results.','',
               'The router chooses how many explanation steps to request: zero, two, four, eight or sixteen. It uses the question alone. Fixed step counts and learned choices are fitted using the training part of each validation fold. All translations of a problem stay together.','',
               '![Strict numerical accuracy by requested steps](conditions/accuracy-curves.png)','',
               'The figure shows the original strict scores. Error bars are 95% bootstrap intervals. Bengali and Telugu questions have both same-language and English-explanation conditions. Zero requests a direct answer without an explanation, and this condition is shared rather than duplicated across explanation modes.','',
               '| Model | Policy | Strict accuracy | Mean output tokens |','|---|---|---:|---:|']
        for row in baseline['summary']:
            lines.append(f"| {row['model']} | {policy_names[row['policy']]} | {row['accuracy']:.1%} | {row['mean_output_tokens']:.1f} |")
        lines += ['','## Separate exploratory accuracy-oriented control','',
                  'The target, estimator type and treatment of all-failure training cases differ from the original router. This is an auxiliary development comparison.','',
                  '| Model | Policy | Strict accuracy | Mean output tokens |','|---|---|---:|---:|']
        for row in accuracy['summary']:
            if 'accuracy_router' in row['policy']:
                lines.append(f"| {row['model']} | {policy_names[row['policy']]} | {row['accuracy']:.1%} | {row['mean_output_tokens']:.1f} |")
        lines += ['', 'Both comparisons keep translations in the same validation fold. Fixed choices are fitted inside each training fold. Paired intervals, predictions, language-specific results and source checksums are saved alongside these tables.', '',
                  '## Formatting sensitivity','',
                  f"A separate post-hoc numbered-marker check recovers {formatting['rescued_responses']} reference numbers that failed the original strict format. The original strict score remains primary. See `format-sensitivity` for condition-level changes, paired 16-minus-4 comparisons and blank review candidates. Matching the reference number is not semantic verification of an explanation.",'',
                  '## Remaining generation time','',
                  (f"The measured laptop timings suggest about {runtime['base_gpu_hours']:.1f} more generation hours for the reserved test grid, or {runtime['hours_with_30_percent_planning_allowance']:.1f} hours with a 30% planning allowance. This is a rough mixed-power planning estimate, not an AC-powered benchmark; setup, Jev and human review are additional. See `runtime-plan.md`." if runtime['status']=='planning_estimate' else 'A new runtime estimate needs enough recorded laptop samples.'),'',
                  'Next: inspect these results and fix the final comparison and scoring plan. Jev is an optional extension requiring funded access; the local-router experiment can proceed without it. If Jev is included, validate genuine development features first. Freeze and verify all selected policies and criteria before opening the held-out test. No final router freeze or test generation was performed by this analysis.','']
        (directory/'report.md').write_text('\n'.join(lines),encoding='utf-8')
        from .checkpoint_bundle import build_checkpoint
        checkpoint=build_checkpoint(source,output/'indic-development-checkpoint-latest.zip',
                                    analysis_dir=directory,provenance_dir=output)
        status={'checked_at':now(),'status':'complete','coverage':counts,'report':str(directory/'report.md'),
                'test_remains_locked':True,'jev_evaluated':False,'verified_checkpoint':checkpoint}
        write_json(status_path,status)
        return status
    except Exception as error:
        write_json(status_path,{'checked_at':now(),'status':'analysis_failed_saved_responses_preserved',
                                'error_type':type(error).__name__,'error':str(error),'coverage':counts})
        raise
