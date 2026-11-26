"""Post-hoc numbered-marker sensitivity; original strict scores stay primary."""
from collections import defaultdict
import re

from .core import write_csv, write_json


def diagnose(row,gold):
    from study.scoring import extract_answer,normalize_number
    primary=bool(row['correct'])
    rescued=False
    answer=None
    if row['parse_error']=='missing_marker':
        transformed=re.sub(r'(?m)^[ \t]*\d+[.)][ \t]*(?=FINAL_ANSWER:)', '', row['response'])
        if transformed!=row['response']:
            answer,error=extract_answer(transformed)
            rescued=error is None and answer==normalize_number(gold)
    return {'strict_correct':primary,'numbered_prefix_correct':primary or rescued,
            'rescued':rescued,'diagnostic_answer':answer}


def analyze_format(rows,records,config,output):
    from study.analysis import bootstrap_interval
    gold={(r['problem_id'],r['language']):r['gold'] for r in records}
    questions={(r['problem_id'],r['language']):r['question'] for r in records}
    groups=defaultdict(list)
    lookup={}
    examples=[]
    for row in rows:
        value=diagnose(row,gold[row['problem_id'],row['language']])
        groups[row['model'],row['language'],row['reasoning_language'],row['budget']].append((row,value))
        lookup[row['model'],row['problem_id'],row['language'],row['reasoning_language'],row['budget']]=(row,value)
        if value['rescued']:
            examples.append({'experiment_id':row['experiment_id'],'problem_id':row['problem_id'],
                             'model':row['model'],'question_language':row['language'],
                             'explanation_language':row['reasoning_language'],'requested_steps':row['budget'],
                             'question':questions[row['problem_id'],row['language']],
                             'english_parallel_question':questions[row['problem_id'],'en'],
                             'reference_number':gold[row['problem_id'],row['language']],
                             'response':row['response'],'truncated':row['truncated'],
                             'reviewer':'','reasoning_valid':'','notes':''})
    summary=[]
    for (model,language,reasoning,budget),group in sorted(groups.items()):
        n=len(group)
        rescued=[int(v['rescued']) for r,v in group]
        low,high=bootstrap_interval(rescued,**config['bootstrap'])
        summary.append({'model':model,'language':language,'reasoning_language':reasoning,'budget':budget,'n':n,
                        'original_strict_accuracy':sum(v['strict_correct'] for r,v in group)/n,
                        'numbered_prefix_accuracy':sum(v['numbered_prefix_correct'] for r,v in group)/n,
                        'rescued_n':sum(rescued),'rescued_fraction':sum(rescued)/n,
                        'rescued_ci_low':low,'rescued_ci_high':high,
                        'rescued_truncated_n':sum(v['rescued'] and r['truncated'] for r,v in group)})
    contrasts=[]
    triples=sorted({(r['model'],r['language'],r['reasoning_language']) for r in rows})
    for model,language,reasoning in triples:
        ids=sorted({r['problem_id'] for r in rows if (r['model'],r['language'],r['reasoning_language'])==(model,language,reasoning)})
        paired=[(lookup[model,p,language,reasoning,4],lookup[model,p,language,reasoning,16]) for p in ids]
        original=[int(b[1]['strict_correct'])-int(a[1]['strict_correct']) for a,b in paired]
        diagnostic=[int(b[1]['numbered_prefix_correct'])-int(a[1]['numbered_prefix_correct']) for a,b in paired]
        low,high=bootstrap_interval(diagnostic,**config['bootstrap'])
        contrasts.append({'model':model,'language':language,'reasoning_language':reasoning,'problem_ids':len(ids),
                          'contrast':'16 minus 4 requested steps',
                          'original_strict_accuracy_difference':sum(original)/len(ids),
                          'numbered_prefix_accuracy_difference':sum(diagnostic)/len(ids),
                          'diagnostic_ci_low':low,'diagnostic_ci_high':high})
    report={'scope':'Post-hoc development formatting diagnostic; original strict score remains primary',
            'rule':'Only missing-marker failures are retried after removing a numbered prefix on the same line as FINAL_ANSWER. Other numeric text and units are unchanged. Duplicate markers are rejected. Existing valid strict answers are never replaced.',
            'interpretation':'A recovered reference number does not establish correct reasoning or fluent explanations. Truncated outputs remain in the denominator.',
            'uncertainty':'Paired 16-minus-4 intervals resample problem IDs; diagnostic comparisons are exploratory and unadjusted for multiple comparisons.',
            'summary':summary,'paired_contrasts':contrasts,'rescued_responses':len(examples)}
    write_json(output/'analysis.json',report)
    write_csv(output/'summary.csv',summary)
    write_csv(output/'paired-contrasts.csv',contrasts)
    review=output/'review-candidates.csv'
    if not review.exists():
        write_csv(review,sorted(examples,key=lambda r:r['experiment_id'])[:30])
    return report
