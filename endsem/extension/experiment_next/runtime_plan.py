"""Rough remaining-run planning from recorded laptop timings, not an AC benchmark."""
from datetime import datetime

from .core import EXPECTED_CONTEXT,read_json,write_json


def estimate_runtime(rows,config,manifest,records,results,output):
    from study.prompts import build_grid
    starts=[]
    for path in (results.parent/'resume-launches').glob('*.json'):
        value=read_json(path)
        if 'checked_at' in value:
            starts.append(datetime.fromisoformat(value['checked_at']))
    if not starts:
        return {'status':'no_laptop_timing_records'}
    began=min(starts)
    models=[]
    for model in config['models']:
        observed=[r for r in rows if r['model']==model and datetime.fromisoformat(r['generated_at'])>=began]
        if not observed:
            return {'status':'insufficient_laptop_timings'}
        mean=sum(r['latency_seconds'] for r in observed)/len(observed)
        test_jobs=len(build_grid(config,manifest,records,'test',EXPECTED_CONTEXT,model))
        models.append({'model':model,'laptop_development_responses':len(observed),
                       'observed_mean_generation_seconds':mean,'remaining_test_responses':test_jobs,
                       'estimated_test_generation_hours':mean*test_jobs/3600})
    base=sum(r['estimated_test_generation_hours'] for r in models)
    report={'status':'planning_estimate','models':models,'base_gpu_hours':base,
            'hours_with_30_percent_planning_allowance':base*1.3,
            'assumptions':['Uses recorded laptop generation times, including mixed power conditions and background load; this is not an AC-powered performance benchmark.',
                           'Assumes similar output lengths and effective throughput on the reserved test questions.',
                           'Excludes model downloads/loading, API setup, Jev calls, human review and writing.',
                           'The 30 percent allowance is a planning scenario, not a statistical confidence interval.',
                           'No test jobs are executed or unlocked by this estimate.']}
    write_json(output/'runtime-plan.json',report)
    lines=['# Remaining generation time: rough planning estimate','',
           'These estimates use the measured generation times of the new laptop responses. The earlier pilot was run in a different runtime and is excluded from this timing estimate.','',
           '| Model | Laptop responses measured | Mean seconds per response | Test responses remaining | Estimated generation hours |',
           '|---|---:|---:|---:|---:|']
    for row in models:
        lines.append(f"| {row['model']} | {row['laptop_development_responses']} | {row['observed_mean_generation_seconds']:.1f} | {row['remaining_test_responses']} | {row['estimated_test_generation_hours']:.1f} |")
    lines += ['',f'Combined generation: approximately **{base:.1f} GPU hours**, or **{base*1.3:.1f} hours** with a 30% planning allowance.','',*['- '+note for note in report['assumptions']],'']
    (output/'runtime-plan.md').write_text('\n'.join(lines),encoding='utf-8')
    return report
