"""Numeric/figure export for the separate complete development seed diagnostic."""
import csv
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
import zipfile

from experiment_next.core import now,read_json,sha,write_csv,write_json
from experiment_next.final_protocol import load_source

ROOT=Path(__file__).resolve().parents[2]


def main():
    output=ROOT/'outputs/end-sem/seed-sensitivity'
    design=read_json(output/'design.json')['design']
    config,manifest,records,results=load_source(ROOT/'work/laptop-study/frozen')
    from study.scoring import score_response
    from study.analysis import bootstrap_interval
    from experiment_next.format_sensitivity import diagnose
    gold={(r['problem_id'],r['language']):r['gold'] for r in records}
    archive_path=ROOT/'outputs/experiment-next/indic-development-checkpoint-latest.zip'
    runtime=read_json(output/'runtime-lock.json')
    if sha(archive_path)!=runtime['baseline_checkpoint_sha256']:
        raise ValueError('The immutable development baseline differs from its pre-generation lock')
    original=[]
    with zipfile.ZipFile(archive_path) as archive:
        for model in design['models']:
            name='frozen/results/local-nf4-v1/raw/'+model+'.jsonl'
            for line in archive.read(name).splitlines():
                row=json.loads(line)
                if (row['problem_id'] in design['cohort_ids'] and row['budget'] in design['requested_budgets']
                        and row['reasoning_language']==row['language']):
                    if row['split']!='development':
                        raise ValueError('Non-development baseline is prohibited')
                    original.append(score_response(row,gold[row['problem_id'],row['language']]))
    if len(original)!=240:
        raise ValueError('Original matched baseline is incomplete')
    if sorted(r['experiment_id'] for r in original)!=runtime['baseline_experiment_ids']:
        raise ValueError('Original matched baseline jobs differ from the locked cohort')
    combined=[{**r,'replica':0} for r in original]
    for ordinal in (1,2):
        source=ROOT/'work/seed-sensitivity'/f'seed-{ordinal}'
        scored=output/f'seed-{ordinal}-scored.jsonl'
        command=[sys.executable,'-X','utf8',str(ROOT/'work/experiment-next/resume_seed_sensitivity.py'),
                 '--source',str(source),'--design',str(output/'design.json'),
                 '--parent-environment',str(results/'raw/environment.json'),'--score-only',str(scored)]
        completed=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',timeout=90)
        if completed.returncode:
            write_json(output/'analysis-status.json',{'checked_at':now(),'status':'incomplete_no_aggregate_claim',
                       'replica':ordinal,'detail':completed.stderr[-1500:]})
            raise ValueError('Both complete new seed grids are required before sensitivity summaries')
        rows=[json.loads(line) for line in scored.read_text(encoding='utf-8').splitlines() if line]
        if len(rows)!=240:
            raise ValueError('Invalid complete-grid count')
        combined += [{**r,'replica':ordinal} for r in rows]
    for row in combined:
        row['numbered_prefix_correct']=diagnose(row,gold[row['problem_id'],row['language']])['numbered_prefix_correct']
    groups=defaultdict(list)
    lookup={}
    for row in combined:
        groups[row['model'],row['language'],row['budget'],row['replica']].append(row)
        lookup[row['model'],row['problem_id'],row['language'],row['budget'],row['replica']]=row
    summary=[]
    for (model,language,budget,replica),rows in sorted(groups.items()):
        if len(rows)!=20:
            raise ValueError('Incomplete predeclared condition')
        summary.append({'model':model,'language':language,'budget':budget,'replica':replica,'problems':20,
                        'strict_accuracy':sum(r['correct'] for r in rows)/20,
                        'numbered_prefix_accuracy':sum(r['numbered_prefix_correct'] for r in rows)/20,
                        'mean_output_tokens':sum(r['output_tokens'] for r in rows)/20,
                        'mean_generation_seconds':sum(r['latency_seconds'] for r in rows)/20})
    contrasts=[]
    instability=[]
    for model in design['models']:
        for language in design['languages']:
            for score in ('correct','numbered_prefix_correct'):
                differences=[sum(int(lookup[model,p,language,16,s][score])-int(lookup[model,p,language,4,s][score])
                                 for s in (0,1,2))/3 for p in design['cohort_ids']]
                low,high=bootstrap_interval(differences,**config['bootstrap'])
                contrasts.append({'model':model,'language':language,'score':score,'problem_groups':20,'sampled_replicates':3,
                                  'contrast':'16 minus 4 requested steps','mean_accuracy_difference':sum(differences)/20,
                                  'ci_low':low,'ci_high':high,'scope':'additional development-only diagnostic'})
            for budget in (4,16):
                flips=sum(len({bool(lookup[model,p,language,budget,s]['correct']) for s in (0,1,2)})>1
                          for p in design['cohort_ids'])
                instability.append({'model':model,'language':language,'budget':budget,'problem_groups':20,
                                    'different_strict_outcomes_across_three_samples':flips,'fraction':flips/20})
    write_csv(output/'condition-summary.csv',summary)
    write_csv(output/'paired-contrasts.csv',contrasts)
    write_csv(output/'sample-instability.csv',instability)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,3,figsize=(11,6.5),sharey=True,layout='constrained')
    colors=['#66727e','#286fa9','#c57535']
    for i,model in enumerate(design['models']):
        for j,language in enumerate(design['languages']):
            ax=axes[i,j]
            for replica in (0,1,2):
                rows=sorted([r for r in summary if (r['model'],r['language'],r['replica'])==(model,language,replica)],key=lambda r:r['budget'])
                ax.plot([r['budget'] for r in rows],[100*r['strict_accuracy'] for r in rows],marker='o',
                        color=colors[replica],label='Original sample' if replica==0 else f'New sample {replica}')
            ax.set_title(model+' · '+language)
            ax.set_xticks([4,16]);ax.set_ylim(0,100);ax.grid(alpha=.2)
            ax.set_xlabel('Requested steps')
            if j==0:ax.set_ylabel('Strict accuracy (%)')
    handles,labels=axes[0,0].get_legend_handles_labels()
    fig.legend(handles,labels,loc='outside lower center',ncol=3,frameon=False)
    fig.suptitle('Development-only seed sensitivity · 20 fixed problems per language')
    fig.savefig(output/'seed-sensitivity.png',dpi=180)
    fig.savefig(output/'seed-sensitivity.svg')
    plt.close(fig)
    status={'checked_at':now(),'status':'complete','new_responses':480,
               'matched_original_responses':240,'cohort_problem_groups':20,'sampled_replicates':3,
               'scope':'additional development-only diagnostic; no primary policy selection or refitting',
               'baseline_checkpoint_sha256':sha(archive_path),'submission_prose_generated':False}
    write_json(output/'analysis-status.json',status)
    exported=['condition-summary.csv','paired-contrasts.csv','sample-instability.csv',
              'seed-sensitivity.png','seed-sensitivity.svg','analysis-status.json']
    source_files=[p for ordinal in (1,2) for p in
                  sorted((ROOT/f'work/seed-sensitivity/seed-{ordinal}/results/local-nf4-v1/raw').glob('*.json*'))]
    write_json(output/'result-files.json',{'created_at':now(),'design_sha256':read_json(output/'design.json')['design_sha256'],
               'runtime_lock_sha256':sha(output/'runtime-lock.json'),
               'baseline_checkpoint_sha256':sha(archive_path),
               'outputs':{name:sha(output/name) for name in exported},
               'raw_inputs':{p.relative_to(ROOT).as_posix():sha(p) for p in source_files}})
    print({'status':'complete','new_responses':480,'baseline_reused':240,'output':str(output)})


if __name__=='__main__':
    main()
