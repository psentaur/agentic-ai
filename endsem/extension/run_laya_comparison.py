"""Compare genuine local Laya features with identical no-Laya development policies."""
import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path

from experiment_next.core import now, read_json, snapshot, write_csv, write_json
from experiment_next.laya_features import LayaClient, MODEL, REVISION, QUESTIONS
from experiment_next.validation import run_cv
from experiment_next.accuracy_router import run_accuracy_control

ROOT = Path(__file__).resolve().parents[2]


def plot_comparison(metrics, output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    policies = [('dev_best_global', 'Fixed count', '#88939f'),
                ('dev_best_language', 'Fixed count per language', '#48876d'),
                ('router', 'Original router', '#376da3'),
                ('laya_router', 'Same router + Laya', '#c67433')]
    models = ['qwen3-1.7b', 'qwen3-4b']
    lookup = {(r['model'], r['policy']): r for r in metrics['summary']}
    fig, ax = plt.subplots(figsize=(11, 5.4), layout='constrained')
    for index, (policy, label, color) in enumerate(policies):
        x = [position+(index-1.5)*.19 for position in range(2)]
        values = [100*lookup[model,policy]['accuracy'] for model in models]
        lows = [max(0, values[i]-100*lookup[model,policy]['accuracy_ci_low']) for i,model in enumerate(models)]
        highs = [max(0, 100*lookup[model,policy]['accuracy_ci_high']-values[i]) for i,model in enumerate(models)]
        bars = ax.bar(x, values, width=.17, color=color, label=label,
                      yerr=[lows,highs], capsize=3, error_kw={'linewidth': 1})
        for bar, value in zip(bars, values):
            ax.text(bar.get_x()+bar.get_width()/2, value-2, f'{value:.1f}',
                    ha='center', va='top', fontsize=9, color='white', fontweight='semibold')
    ax.set_xticks([0,1], ['Qwen3 · 1.7 billion parameters', 'Qwen3 · 4 billion parameters'])
    ax.set_ylim(0,100)
    ax.set_ylabel('Strict final-number accuracy (%)')
    ax.set_title('Does adding Laya improve the original router?\nDevelopment only: 100 underlying problems, three languages', fontsize=13, pad=18)
    ax.set_axisbelow(True)
    ax.yaxis.grid(True, color='#e2e6ea')
    ax.spines[['top','right']].set_visible(False)
    ax.legend(loc='upper left', ncol=2, frameon=False, fontsize=9)
    fig.savefig(output/'policy-comparison.png', dpi=160)
    fig.savefig(output/'policy-comparison.svg')
    plt.close(fig)


def verify_baselines(output, prior):
    def read(path):
        with path.open(encoding='utf-8-sig', newline='') as stream:
            return list(csv.DictReader(stream))
    fields = ['model', 'problem_id', 'language', 'policy', 'budget', 'correct', 'output_tokens', 'fold']
    expected = sorted(tuple(row[k] for k in fields) for row in read(prior/'predictions.csv'))
    received = sorted(tuple(row[k] for k in fields) for row in read(output/'predictions.csv')
                      if not row['policy'].startswith('laya_'))
    if expected != received:
        raise ValueError('Existing baseline predictions changed; do not attribute this comparison to Laya alone')
    return {'identical': True, 'prediction_rows': len(expected)}


def feature_diagnostics(client, source):
    from experiment_next.core import load_experiment
    _, _, records, _, _ = load_experiment(source)
    groups = defaultdict(list)
    by_problem = defaultdict(dict)
    for row in records:
        if row['split'] == 'development':
            values, _ = client.extract(row['question'], row['language'])
            by_problem[row['problem_id']][row['language']] = values
            for key, value in values.items():
                groups[row['language'], key].append(value)
    output = []
    for (language, feature), values in sorted(groups.items()):
        mean = sum(values)/len(values)
        output.append({'language': language, 'feature': feature, 'questions': len(values),
                       'mean': mean, 'standard_deviation': math.sqrt(sum((x-mean)**2 for x in values)/len(values)),
                       'minimum': min(values), 'maximum': max(values),
                       'fraction_at_or_above_half': sum(x >= .5 for x in values)/len(values)})
    translation = []
    for left, right in [('en', 'bn'), ('en', 'te'), ('bn', 'te')]:
        for feature in QUESTIONS:
            key = 'laya_'+feature
            pairs = [(rows[left][key], rows[right][key]) for rows in by_problem.values()]
            translation.append({'language_pair': left+'-'+right, 'feature': feature, 'problem_pairs': len(pairs),
                                'mean_absolute_probability_difference': sum(abs(a-b) for a,b in pairs)/len(pairs),
                                'binary_disagreement_fraction': sum((a>=.5) != (b>=.5) for a,b in pairs)/len(pairs)})
    return output, translation


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT/'work/laptop-study/frozen')
    parser.add_argument('--output', type=Path, default=ROOT/'outputs/experiment-next/laya-development')
    parser.add_argument('--prior', type=Path, default=ROOT/'outputs/experiment-next/full-development')
    args = parser.parse_args(argv)
    source, output, prior = args.source.resolve(), args.output.resolve(), args.prior.resolve()
    if output == source or source in output.parents:
        raise ValueError('Analysis output must stay outside the frozen scientific source')
    before = snapshot(source)
    try:
        protocol = read_json(output/'protocol.json')
        status = read_json(output/'status.json')
        if status.get('saved_feature_records') != 300:
            raise ValueError('Require all 300 genuine development feature records')
        client = LayaClient(output/'features', protocol)
        primary = run_cv(source, output, 'development', client)
        auxiliary = run_accuracy_control(source, output, 'development', client)
        plot_comparison(primary, output)
        primary_check = verify_baselines(output/'development-laya-cv', prior/'development-baseline-cv')
        auxiliary_check = verify_baselines(output/'development-accuracy-control/with-laya',
                                            prior/'development-accuracy-control/baseline')
        write_json(output/'matched-baseline-verification.json', {'primary': primary_check, 'auxiliary': auxiliary_check})
        diagnostics, translation = feature_diagnostics(client, source)
        write_csv(output/'feature-distributions.csv', diagnostics)
        write_csv(output/'translation-feature-consistency.csv', translation)
        probes = read_json(output/'controlled-probe-results.json')
        lines = ['# Laya development comparison — November 14, 2026', '',
                 'All 300 question-language pairs have genuine, locally computed Laya features. They are shared by both Qwen solvers. No Jev API or paid hosted service was used. The 150 underlying test problems remain untouched.', '',
                 f'Checkpoint: `{MODEL}` at `{REVISION}`; SDK `0.3.20`, CPU inference. One multilingual checkpoint handles all three languages. The six structural questions retain the Jev plan\'s definitions but use two neutral choice labels: the probability of option a represents presence of the property. This is a Laya experiment, not Jev results.', '',
                 '## Matched comparison with the original routing target', '',
                 '| Model | Policy | Strict accuracy | Mean Qwen output tokens |',
                 '|---|---|---:|---:|']
        names = {'router': 'Original local router', 'laya_router': 'Same router with Laya features',
                 'dev_best_global': 'Fixed count', 'dev_best_language': 'Fixed count per language',
                 'always_8': 'Always eight steps', 'accuracy_router': 'Accuracy-oriented local tree',
                 'laya_accuracy_router': 'Same accuracy-oriented tree with Laya features'}
        for row in primary['summary']:
            if row['policy'] in names:
                lines.append(f"| {row['model']} | {names[row['policy']]} | {row['accuracy']*100:.1f}% | {row['mean_output_tokens']:.1f} |")
        lines += ['', '![Original router and fixed controls, with and without Laya](policy-comparison.png)', '',
                  'All translations of a problem share a validation fold. Fixed controls are chosen within training folds. The original target, tree settings and folds are unchanged when adding Laya features. All saved no-Laya baseline predictions match the completed analysis exactly. These are development results, not held-out performance. Figure error bars are 95% problem-group bootstrap intervals for each policy; paired differences are reported below.', '',
                  '## Paired accuracy differences', '',
                  '| Model | Comparison | Difference in percentage points | Paired 95% interval |',
                  '|---|---|---:|---:|']
        for row in primary['laya_paired_contrasts']:
            if row['baseline'] in ('router', 'dev_best_language'):
                lines.append(f"| {row['model']} | Laya minus {names[row['baseline']]} | {100*row['accuracy_difference']:+.1f} | [{100*row['ci_low']:+.1f}, {100*row['ci_high']:+.1f}] |")
        lines += ['', 'Intervals resample 100 underlying problem groups from saved out-of-fold predictions, without refitting the trees. Several exploratory comparisons are reported; these intervals are not adjusted for multiple comparisons.', '',
                  '## Separate accuracy-oriented control', '',
                  '| Model | Policy | Strict accuracy | Mean Qwen output tokens |', '|---|---|---:|---:|']
        for row in auxiliary['summary']:
            if row['policy'] in ('accuracy_router', 'laya_accuracy_router'):
                lines.append(f"| {row['model']} | {names[row['policy']]} | {row['accuracy']*100:.1f}% | {row['mean_output_tokens']:.1f} |")
        lines += ['', 'This secondary learner has a different target/estimator and includes all-failure training cases. Only the feature set changes within its own Laya versus no-Laya comparison. It must not be mixed with the original target as though the target were unchanged.', '',
                  '## Extraction checks and remaining limits', '',
                  '- All 300 original-language inputs fit without dropping state, instructions or option descriptions. Input sequence lengths and effective tokenizer configuration are recorded.',
                  f"- The controlled English synthetic probes matched their explicit expected labels on {probes['correct']} of {probes['total']} checks. This tiny automatic sanity check is not multilingual semantic validation or a calibration estimate.",
                  f"- Mean measured extraction time: {status['mean_extraction_seconds']:.3f} seconds per six-feature record on this CPU. Model loading/download are excluded from that mean. Qwen token counts in the table exclude this extra compute.",
                  '- API charge: US$0. Local compute still consumes time and energy. Input-token work in the metadata counts repeated state processing across six binary questions; it is not an API bill.',
                  '- The pinned SDK normalizes tokenizer metadata. A separate runtime copy records its effective hashes; the upstream downloaded files and Qwen scientific files are checked unchanged.',
                  '- Independent human checks of Bengali/Telugu feature judgments and mathematical explanations remain pending. Laya probabilities are not evidence that explanations are correct or that confidence is calibrated on this dataset.',
                  '- `translation-feature-consistency.csv` compares probabilities and binary decisions across the three versions of each underlying problem. Disagreement flags possible language/translation sensitivity; agreement alone does not establish correctness.',
                  '- No prompt/threshold search, fine-tuning, policy freeze or test generation was performed by this comparison. Report a null result if features fail to help.', '',
                  'Source files: `protocol.json`, `features/`, `status.json`, `token-budget-audit.json`, `controlled-probe-results.json`, `feature-distributions.csv`, `translation-feature-consistency.csv`, and the two validation folders above.', '']
        (output/'report.md').write_text('\n'.join(lines), encoding='utf-8')
        write_json(output/'analysis-status.json', {'checked_at': now(), 'status': 'complete',
                    'feature_records': 300, 'api_charge_usd': 0, 'jev_evaluated': False,
                    'test_remains_locked': True, 'baseline_predictions_identical': True,
                    'report': str(output/'report.md')})
        print({'report': str(output/'report.md'), 'primary': primary['summary'],
               'auxiliary': [r for r in auxiliary['summary'] if r['policy'] in ('accuracy_router', 'laya_accuracy_router')]})
    finally:
        after = snapshot(source)
        write_json(output/'comparison-source-preservation.json', {'unchanged': before == after, 'before': before, 'after': after})
        if before != after:
            raise RuntimeError('Scientific files changed during Laya comparison')


if __name__ == '__main__':
    main()
