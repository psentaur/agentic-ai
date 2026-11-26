"""Plot complete sealed test evidence; no fitting, new scoring or submission prose."""
import csv
import json
from pathlib import Path

from experiment_next.core import now,sha,write_csv,write_json

POLICIES=[
    ('always_8','Fixed 8 steps'),
    ('dev_best_global','Fixed count, chosen on development'),
    ('dev_best_language','Fixed per language, chosen on development'),
    ('router','Shortest-success tree'),
    ('router_without_language','Shortest-success tree, no language feature'),
    ('laya_router','Shortest-success tree + Laya'),
    ('accuracy_router','Success-rate tree'),
    ('accuracy_router_without_language','Success-rate tree, no language feature'),
    ('laya_accuracy_router','Success-rate tree + Laya'),
]
MODELS=['qwen3-1.7b','qwen3-4b']
LANGUAGES=[('en','English'),('bn','Bengali'),('te','Telugu')]


def model_label(model):
    return 'Qwen3 ('+model.removeprefix('qwen3-').removesuffix('b')+' billion)'


def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as stream:
        return list(csv.DictReader(stream))


def save(fig,path):
    import matplotlib.pyplot as plt
    for suffix in ('.png','.svg','.pdf'):
        options={'dpi':210} if suffix=='.png' else {}
        if suffix=='.pdf':options['metadata']={'CreationDate':None,'ModDate':None}
        fig.savefig(path.with_suffix(suffix),bbox_inches='tight',**options)
    plt.close(fig)


def build(root,output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'pdf.fonttype':42,'font.size':9,'axes.spines.top':False,
                         'axes.spines.right':False,'axes.axisbelow':True})
    final=root/'outputs/experiment-next/final-evaluation/held-out-results'
    metrics_path=final/'metrics.json'
    metrics=json.loads(metrics_path.read_text(encoding='utf-8'))
    expected=sha(root/'work/laptop-study/frozen/results/local-nf4-v1/freeze.json')
    marker=final.parent/'CORE_COMPLETED'
    if (not marker.exists() or marker.read_text(encoding='utf-8').strip()!=expected
            or metrics.get('phase')!='held_out_test' or metrics.get('freeze_sha256')!=expected
            or metrics.get('qwen_responses')!=6900 or metrics.get('laya_feature_records')!=450):
        raise ValueError('Complete current sealed test evaluation required for diagnostic figures')
    figures=output/'figures'
    data=output/'data/heldout/diagnostics'
    figures.mkdir(parents=True,exist_ok=True)
    data.mkdir(parents=True,exist_ok=True)
    lookup={(row['model'],row['policy']):row for row in metrics['summary']}
    if set(lookup)!={(m,p) for m in MODELS for p,_ in POLICIES}:
        raise ValueError('Every frozen model/policy is required')
    colors=['#7c8794']*3+['#316da8']*2+['#ce7838']+['#316da8']*2+['#ce7838']
    fig,axes=plt.subplots(2,2,figsize=(12.6,8),gridspec_kw={'width_ratios':[1.4,1]},layout='constrained')
    table=[]
    for i,model in enumerate(MODELS):
        rows=[lookup[model,p] for p,_ in POLICIES]
        values=[100*r['accuracy'] for r in rows]
        errors=[[100*(r['accuracy']-r['accuracy_ci_low']) for r in rows],
                [100*(r['accuracy_ci_high']-r['accuracy']) for r in rows]]
        y=list(range(len(rows)))
        ax=axes[i,0]
        ax.barh(y,values,color=colors,xerr=errors,capsize=2,error_kw={'linewidth':.8})
        ax.set_yticks(y,[label for _,label in POLICIES]);ax.invert_yaxis()
        ax.set_xlim(0,100);ax.set_xlabel('Strict answer accuracy (%)');ax.xaxis.grid(alpha=.18)
        ax.set_title(model.replace('qwen3-','Qwen3 ').replace('b',' billion parameters'))
        for pos,value,row in zip(y,values,rows):
            ax.text(100*row['accuracy_ci_high']+1,pos,f'{value:.1f}',va='center',fontsize=8)
        ax=axes[i,1]
        tokens=[r['mean_output_tokens'] for r in rows]
        ax.barh(y,tokens,color=colors);ax.invert_yaxis();ax.set_yticks([])
        ax.set_xlim(0,900);ax.xaxis.grid(alpha=.18);ax.set_xlabel('Mean Qwen output tokens per answer')
        ax.set_title('Output length; Laya extraction measured separately')
        for pos,value in zip(y,tokens):ax.text(value+8,pos,f'{value:.0f}',va='center',fontsize=8)
        table += [{**row,'display_label':label} for row,(_,label) in zip(rows,POLICIES)]
    fig.suptitle('All nine frozen policies on the held-out test',fontsize=14)
    fig.supxlabel('150 underlying problems, each in three languages. Accuracy bars: grouped 95% bootstrap intervals.',fontsize=9)
    save(fig,figures/'heldout-all-policies')
    write_csv(data/'all-policies.csv',table)

    conditions_path=final/'conditions/summary.csv'
    sensitivity_path=final/'format-sensitivity/summary.csv'
    conditions=read_csv(conditions_path)
    sensitivity=read_csv(sensitivity_path)
    condition_lookup={(r['model'],r['language'],r['reasoning_language'],int(r['budget'])):r for r in conditions}
    format_lookup={(r['model'],r['language'],r['reasoning_language'],int(r['budget'])):r for r in sensitivity}
    fig,axes=plt.subplots(2,3,figsize=(10.8,6),sharex=True,sharey=True,layout='constrained')
    format_rows=[]
    for i,model in enumerate(MODELS):
        for j,(language,label) in enumerate(LANGUAGES):
            budgets=[0,2,4,8,16]
            rows=[format_lookup[model,language,language,b] for b in budgets]
            strict=[100*float(r['original_strict_accuracy']) for r in rows]
            secondary=[100*float(r['numbered_prefix_accuracy']) for r in rows]
            ax=axes[i,j]
            ax.plot(budgets,strict,color='#316da8',marker='o',markersize=4,label='Primary: strict standalone answer marker')
            ax.plot(budgets,secondary,color='#ce7838',marker='s',markersize=4,linestyle='--',label='Secondary: also accept a numbered marker')
            ax.set_title(model_label(model)+' | '+label)
            ax.set_xticks(budgets);ax.set_ylim(0,100);ax.yaxis.grid(alpha=.2)
            ax.set_xlabel('Requested explanation steps')
            if j==0:ax.set_ylabel('Answer accuracy (%)')
            for b,r in zip(budgets,rows):
                observed=condition_lookup[model,language,language,b]
                format_rows.append({**r,'parse_failure_rate':observed['parse_failure_rate'],
                                    'truncation_rate':observed['truncation_rate'],
                                    'step_compliance':observed['step_compliance']})
    fig.suptitle('Answer-format sensitivity on the held-out test\nNative-language explanations; 150 problems per curve; full denominators retained',fontsize=11)
    handles,labels=axes[0,0].get_legend_handles_labels()
    fig.legend(handles,labels,loc='outside lower center',ncol=1,frameon=False,fontsize=9)
    save(fig,figures/'heldout-format-sensitivity')
    write_csv(data/'native-format-sensitivity.csv',format_rows)

    selected=[]
    contrasts=metrics['extended_paired_contrasts']
    for model in MODELS:
        for candidate,baseline,label in [('laya_router','router','Shortest-success tree'),
                                         ('laya_accuracy_router','accuracy_router','Success-rate tree')]:
            matches=[r for r in contrasts if (r['model'],r['candidate'],r['baseline'])==(model,candidate,baseline)]
            if len(matches)!=1:raise ValueError('Missing frozen matched Laya comparison')
            selected.append({**matches[0],'display_label':model_label(model)+' | '+label})
    fig,axes=plt.subplots(1,2,figsize=(11.2,3.2),layout='constrained')
    for ax,field,low,high,multiplier,title in [
        (axes[0],'accuracy_difference','ci_low','ci_high',100,'Accuracy change (percentage points)'),
        (axes[1],'mean_output_token_difference','token_ci_low','token_ci_high',1,'Mean Qwen output token change')]:
        for i,row in enumerate(selected):
            value=multiplier*row[field]
            ax.errorbar(value,i,xerr=[[multiplier*(row[field]-row[low])],[multiplier*(row[high]-row[field])]],
                        marker='o',color='#316da8',capsize=4,markersize=5)
        ax.axvline(0,color='#727c85',linewidth=.8,linestyle='--');ax.invert_yaxis()
        ax.set_yticks(range(4),[r['display_label'] for r in selected] if ax==axes[0] else [])
        ax.set_xlabel(title);ax.xaxis.grid(alpha=.18)
    fig.suptitle('Adding Laya features to the same tree variant',fontsize=13)
    fig.supxlabel('Candidate minus baseline; paired unadjusted 95% bootstrap intervals over 150 problem groups.\nQwen output length excludes Laya extraction; no live deployment speedup measured.',fontsize=8)
    save(fig,figures/'heldout-laya-effects')
    write_csv(data/'matched-laya-effects.csv',selected)
    inputs=[metrics_path,conditions_path,sensitivity_path]
    write_json(data/'figure-provenance.json',{'created_at':now(),'phase':'held_out_test',
               'freeze_sha256':expected,'problem_groups':150,'policy_refitting':False,
               'primary_scores_changed':False,'new_human_judgments_generated':0,
               'inputs':{p.relative_to(root).as_posix():sha(p) for p in inputs},
               'maker':'work/experiment-next/plot_endsem_diagnostics.py',
               'maker_sha256':sha(Path(__file__)),
               'format_sensitivity':'Frozen numbered-prefix diagnostic; not arbitrary number extraction',
               'uncertainty':'Existing grouped bootstrap intervals; exploratory and unadjusted'})


if __name__=='__main__':
    root=Path(__file__).resolve().parents[2]
    build(root,root/'outputs/end-sem/evidence-only')
