"""Cross-check persisted held-out tables against the complete frozen answer grid."""
from collections import defaultdict
import csv
import math
from pathlib import Path

from experiment_next.core import now,read_json,sha,write_json
from experiment_next.final_protocol import POLICIES,verify_final_freeze


def audit(root):
    source=root/'work/laptop-study/frozen'
    config,manifest,records,scored,results,freeze,protocol=verify_final_freeze(source)
    final=root/'outputs/experiment-next/final-evaluation/held-out-results'
    metrics=read_json(final/'metrics.json')
    expected=sha(results/'freeze.json')
    if (len(scored)!=11500 or (final.parent/'CORE_COMPLETED').read_text().strip()!=expected
            or metrics.get('phase')!='held_out_test' or metrics.get('freeze_sha256')!=expected
            or metrics.get('qwen_responses')!=6900 or metrics.get('laya_feature_records')!=450):
        raise ValueError('A complete matching held-out evaluation is required')
    raw={(r['model'],r['problem_id'],r['language'],r['budget']):r for r in scored
         if r['split']=='test' and r['reasoning_language']==r['language']}
    with (final/'predictions.csv').open(encoding='utf-8-sig',newline='') as stream:
        predictions=list(csv.DictReader(stream))
    groups=defaultdict(list)
    languages=defaultdict(list)
    lookup={}
    # The persisted grid also verifies which model IDs are expected, independent
    # of the order in which the configuration stores their specifications.
    models=sorted({r['model'] for r in scored})
    expected_groups={(model,policy) for model in models for policy in POLICIES}
    expected_questions={(p,language) for p in manifest['splits']['test'] for language in config['languages']}
    for row in predictions:
        key=(row['model'],row['policy'],row['problem_id'],row['language'])
        if key in lookup:raise ValueError('Duplicate policy prediction')
        lookup[key]=row
        original=raw[row['model'],row['problem_id'],row['language'],int(row['budget'])]
        if (int(row['correct'])!=int(original['correct'])
                or int(row['output_tokens'])!=original['output_tokens']):
            raise ValueError('Policy outcome differs from its selected native-language response')
        groups[row['model'],row['policy']].append(row)
        languages[row['model'],row['policy'],row['language']].append(row)
    if set(groups)!=expected_groups:raise ValueError('Missing or unexpected frozen policy')
    for rows in groups.values():
        if len(rows)!=450 or {(r['problem_id'],r['language']) for r in rows}!=expected_questions:
            raise ValueError('Incomplete policy evaluation')
    def equal(left,right):
        if not math.isclose(float(left),float(right),rel_tol=1e-12,abs_tol=1e-12):
            raise ValueError('Summary value differs from its persisted predictions')
    def check_summary(rows,grouped,key,per_language=False):
        indexed={key(r):r for r in rows}
        if set(indexed)!=set(grouped) or len(indexed)!=len(rows):
            raise ValueError('Summary group set differs')
        for name,predicted in grouped.items():
            summary=indexed[name]
            equal(summary['questions'],len(predicted))
            if not per_language:equal(summary['problem_ids'],150)
            equal(summary['accuracy'],sum(int(r['correct']) for r in predicted)/len(predicted))
            equal(summary['mean_output_tokens'],sum(int(r['output_tokens']) for r in predicted)/len(predicted))
    check_summary(metrics['summary'],groups,lambda r:(r['model'],r['policy']))
    check_summary(metrics['language_summary'],languages,lambda r:(r['model'],r['policy'],r['language']),True)
    for name,grouped,key,per_language in [
        ('summary.csv',groups,lambda r:(r['model'],r['policy']),False),
        ('language-summary.csv',languages,lambda r:(r['model'],r['policy'],r['language']),True)]:
        with (final/name).open(encoding='utf-8-sig',newline='') as stream:
            check_summary(list(csv.DictReader(stream)),grouped,key,per_language)
    for contrast in metrics['extended_paired_contrasts']:
        for field,source_field in [('accuracy_difference','correct'),('mean_output_token_difference','output_tokens')]:
            differences=[]
            for problem in manifest['splits']['test']:
                differences.append(sum(float(lookup[contrast['model'],contrast['candidate'],problem,lang][source_field])
                                       -float(lookup[contrast['model'],contrast['baseline'],problem,lang][source_field])
                                       for lang in config['languages'])/len(config['languages']))
            equal(contrast[field],sum(differences)/len(differences))
    budget_counts=[]
    for (model,policy,language),rows in sorted(languages.items()):
        budget_counts.append({'model':model,'policy':policy,'language':language,
                              'counts':{str(b):sum(int(r['budget'])==b for r in rows) for b in config['budgets']}})
    return {'checked_at':now(),'passed':True,'freeze_sha256':expected,'core_responses':11500,
            'heldout_responses':6900,'independent_problem_groups':150,'questions_per_policy_per_model':450,
            'policies_per_model':len(POLICIES),'predictions_checked':len(predictions),
            'selected_response_correctness_and_tokens_match':True,
            'summary_and_language_tables_match_predictions':True,
            'paired_difference_point_estimates_match':True,
            'intervals_recomputed':False,'policies_refitted':False,'new_human_judgments_generated':0,
            'explanation_validity_checked':False,'budget_counts':budget_counts,
            'input_hashes':{name:sha(final/name) for name in
                ['metrics.json','predictions.csv','summary.csv','language-summary.csv']}}


if __name__=='__main__':
    root=Path(__file__).resolve().parents[2]
    result=audit(root)
    path=root/'outputs/end-sem/final-evaluation-audit.json'
    write_json(path,result)
    print({'passed':result['passed'],'predictions_checked':result['predictions_checked'],'output':str(path)})
