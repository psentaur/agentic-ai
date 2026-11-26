"""Verify recorded model versions and output boundaries in genuine scored records."""
import math


def audit_rows(rows,config,environment):
    issues=[]
    cap=config['generation']['max_new_tokens']
    for row in rows:
        specification=config['models'][row['model']]
        fields=[]
        if row.get('model_name')!=specification['name']:
            fields.append('model_name')
        if row.get('model_revision')!=specification['revision']:
            fields.append('model_revision')
        if row.get('environment')!=environment['versions']:
            fields.append('environment')
        if not 0<=row['output_tokens']<=cap:
            fields.append('output_token_cap')
        latency=row.get('latency_seconds')
        if type(latency) not in (int,float) or not math.isfinite(latency) or latency<0:
            fields.append('latency_seconds')
        if row.get('truncated'):
            if row['output_tokens']!=cap or row.get('finish_reason')!='length':
                fields.append('truncation_boundary')
        elif row.get('finish_reason')!='eos':
            fields.append('finish_reason')
        if fields:
            issues.append({'experiment_id':row['experiment_id'],'fields':fields})
    return {'responses_checked':len(rows),'passed':not issues,'issues':issues,
            'checks':['Pinned model name and revision','Recorded inference package versions',
                      'Output token cap and truncation/finish-reason consistency'],
            'limit':'This checks recorded provenance and consistency; it is not semantic verification of the explanations.'}
