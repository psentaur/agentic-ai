"""Exploratory descriptive feature agreement across parallel question versions."""
from collections import defaultdict
from pathlib import Path
import statistics

from experiment_next.core import digest,now,read_json,sha,write_csv,write_json
from experiment_next.final_protocol import load_source
from experiment_next.laya_features import LayaClient,QUESTIONS

ROOT=Path(__file__).resolve().parents[2]


def compare(english,native):
    """Fixed diagnostic threshold; English is a comparator, never a gold label."""
    first=english>=.5;second=native>=.5
    return {'english_score':english,'native_score':native,'score_difference':native-english,
            'absolute_score_difference':abs(native-english),'threshold_label_agrees':first==second,
            'english_high_native_low':first and not second,'native_high_english_low':second and not first}


def main():
    _,_,records,results=load_source(ROOT/'work/laptop-study/frozen')
    output=ROOT/'outputs/end-sem/laya-consistency'
    output.mkdir(parents=True,exist_ok=True)
    design={'classification':'exploratory descriptive feature audit, not a preregistered primary result',
            'scope':'All 250 matched question IDs; development and test summaries kept separate',
            'decision_threshold':.5,'threshold_ties':'score equal to 0.5 is high',
            'comparison_languages':['bn','te'],'reference_language':'en',
            'features':list(QUESTIONS),'statistics':['mean score','mean absolute score difference','threshold agreement'],
            'correctness_labels_or_solver_answers_used':False,'policies_or_features_refitted':False,
            'english_is_not_a_gold_label':True,
            'does_not_measure':['Feature accuracy','Probability calibration','Explanation correctness','Pure causal effect of translation'],
            'collection_timing':'Recorded after all feature caches were collected and before this summary was computed'}
    plan_path=output/'design.json'
    if plan_path.exists():
        if read_json(plan_path)['design']!=design:raise ValueError('Existing descriptive audit design differs')
    else:write_json(plan_path,{'created_at':now(),'design_sha256':digest(design),'design':design})
    protocol=read_json(results/'router/final/laya-protocol.json')
    clients={'development':LayaClient(results/'router/final/development-features',protocol),
             'test':LayaClient(ROOT/'outputs/experiment-next/final-evaluation/laya-test/features',protocol)}
    values={};scores=[];input_hashes={}
    for record in records:
        client=clients[record['split']]
        features,metadata=client.extract(record['question'],record['language'])
        values[record['problem_id'],record['language']]=features
        path=client.cache/(metadata['request_key']+'.json')
        input_hashes[path.relative_to(ROOT).as_posix()]=sha(path)
        for feature in QUESTIONS:
            scores.append({'split':record['split'],'problem_id':record['problem_id'],'language':record['language'],
                           'feature':feature,'positive_score':features['laya_'+feature]})
    paired=[]
    for record in records:
        if record['language']=='en':continue
        for feature in QUESTIONS:
            paired.append({'split':record['split'],'problem_id':record['problem_id'],'language':record['language'],
                           'feature':feature,**compare(values[record['problem_id'],'en']['laya_'+feature],
                                                      values[record['problem_id'],record['language']]['laya_'+feature])})
    if len(values)!=750 or len(paired)!=3000:raise ValueError('Full parallel feature coverage is required')
    groups=defaultdict(list)
    for row in paired:groups[row['split'],row['language'],row['feature']].append(row)
    agreement=[]
    for (split,language,feature),rows in sorted(groups.items()):
        agreement.append({'split':split,'language':language,'feature':feature,'matched_problem_groups':len(rows),
                          'threshold_agreement':statistics.mean(r['threshold_label_agrees'] for r in rows),
                          'mean_absolute_score_difference':statistics.mean(r['absolute_score_difference'] for r in rows),
                          'mean_native_minus_english_score':statistics.mean(r['score_difference'] for r in rows),
                          'english_high_native_low_count':sum(r['english_high_native_low'] for r in rows),
                          'native_high_english_low_count':sum(r['native_high_english_low'] for r in rows)})
    distributions=defaultdict(list)
    for row in scores:distributions[row['split'],row['language'],row['feature']].append(row['positive_score'])
    distribution=[{'split':split,'language':language,'feature':feature,'questions':len(v),
                   'mean_positive_score':statistics.mean(v),'fraction_score_at_least_half':statistics.mean(x>=.5 for x in v)}
                  for (split,language,feature),v in sorted(distributions.items())]
    write_csv(output/'paired-feature-scores.csv',paired)
    write_csv(output/'agreement-summary.csv',agreement)
    write_csv(output/'score-distributions.csv',distribution)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams['pdf.fonttype']=42
    features=list(QUESTIONS)
    conditions=[('development','bn'),('development','te'),('test','bn'),('test','te')]
    lookup={(r['split'],r['language'],r['feature']):r for r in agreement}
    matrix=[[lookup[s,l,f]['threshold_agreement'] for s,l in conditions] for f in features]
    fig,ax=plt.subplots(figsize=(7.2,4.2),layout='constrained')
    heat=ax.imshow(matrix,vmin=0,vmax=1,cmap='YlGnBu',aspect='auto')
    labels=['Fraction or percentage','Rate or equal groups','Unit conversion','Relative comparison','Parts and total','Linked intermediate']
    ax.set_yticks(range(6),labels,fontsize=9)
    ax.set_xticks(range(4),['Development\nBengali','Development\nTelugu','Test\nBengali','Test\nTelugu'],fontsize=9)
    ax.set_title('Laya feature agreement with the English version',fontsize=11)
    for i,row in enumerate(matrix):
        for j,value in enumerate(row):
            ax.text(j,i,f'{100*value:.0f}%',ha='center',va='center',color='white' if value>.65 else '#17232b',fontsize=10)
    fig.colorbar(heat,ax=ax,label='Agreement at score threshold 0.5',shrink=.8)
    fig.savefig(output/'laya-feature-agreement.png',dpi=220)
    fig.savefig(output/'laya-feature-agreement.svg')
    fig.savefig(output/'laya-feature-agreement.pdf',metadata={'CreationDate':None,'ModDate':None})
    plt.close(fig)
    files=['agreement-summary.csv','paired-feature-scores.csv','score-distributions.csv',
           'laya-feature-agreement.png','laya-feature-agreement.svg','laya-feature-agreement.pdf']
    write_json(output/'result-files.json',{'created_at':now(),'design_sha256':digest(design),
               'analysis_script_sha256':sha(Path(__file__)),
               'source_questions':750,'matched_problem_groups':250,'primary_evaluation_changed':False,
               'threshold_is_for_descriptive_reporting_not_the_routers_continuous_feature_rule':True,
               'english_is_not_ground_truth':True,'calibration_or_accuracy_claim_allowed':False,
               'qwen_answers_or_correctness_read':False,'input_hashes':input_hashes,
               'outputs':{name:sha(output/name) for name in files}})
    print({'status':'complete','source_question_records':750,'feature_pair_comparisons':3000,
           'summary_rows':len(agreement),'output':str(output),'is_accuracy_evaluation':False})


if __name__=='__main__':main()
