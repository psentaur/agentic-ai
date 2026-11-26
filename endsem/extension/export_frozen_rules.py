"""Explain already-fitted policies without refitting or reading held-out outcomes."""
import importlib.metadata
from pathlib import Path

from experiment_next.core import EXPECTED_CONTEXT, now, read_json, sha, write_json

ROOT=Path(__file__).resolve().parents[2]


def describe_pipeline(pipeline,budgets,regression=False):
    if pipeline is None:
        return {'kind':'fixed-language fallback; no successful training labels'}
    from sklearn.tree import export_text
    vectorizer=pipeline.steps[0][1]
    tree=pipeline.steps[-1][1]
    features=list(vectorizer.get_feature_names_out())
    details=[]
    for i in range(tree.tree_.node_count):
        left,right=int(tree.tree_.children_left[i]),int(tree.tree_.children_right[i])
        values=tree.tree_.value[i].reshape(-1).tolist()
        item={'node':i,'training_samples':int(tree.tree_.n_node_samples[i]),'values':values}
        if left==right:
            if regression:
                index=max(range(len(budgets)),key=lambda j:(values[j],-budgets[j]))
                item.update(kind='leaf',requested_steps=budgets[index],budget_order=budgets)
            else:
                item.update(kind='leaf',requested_steps=int(tree.classes_[max(range(len(values)),key=lambda j:values[j])]),
                            class_order=tree.classes_.tolist())
        else:
            item.update(kind='split',feature=features[tree.tree_.feature[i]],threshold=float(tree.tree_.threshold[i]),
                        less_or_equal_node=left,greater_node=right)
        details.append(item)
    return {'kind':'regression tree' if regression else 'classification tree',
            'features':features,'readable_rules':export_text(tree,feature_names=features,decimals=4),
            'exact_nodes':details}


def main():
    import joblib
    # Verify only frozen artifacts/code, not the mutable held-out outcomes.
    from experiment_next.final_protocol import load_source
    config,manifest,records,results=load_source(ROOT/'work/laptop-study/frozen')
    from study.results import verify_freeze
    freeze=verify_freeze(results/'freeze.json',EXPECTED_CONTEXT)
    assert sha(results/'freeze.json')==read_json(results/'final-freeze-seal.json')['freeze_sha256']
    for name,version in freeze['final_evaluation']['analysis_versions'].items():
        assert importlib.metadata.version(name)==version
    output=ROOT/'outputs/experiment-next/final-evaluation/frozen-policy-explanations'
    explained={}
    lines=['# How the frozen routers make decisions','',
           'These rules were exported from the already-fitted development artifacts. No held-out outcome was read and no model was refitted. Exact thresholds and leaf values are in `rules.json`; the text rendering rounds them for readability.','',
           'The fixed controls below were selected using the full development set before test generation. Their final test behavior uses those fixed choices, not the varying choices fitted within earlier cross-validation folds.','',
           'The original classifier predicts the smallest successful requested budget seen in development. The separate accuracy-oriented tree predicts five leaf-average correctness estimates and chooses the largest, breaking ties toward the smaller requested budget. Those estimates and Laya\'s input scores have not been shown to be calibrated probabilities on this dataset.','']
    for model in config['models']:
        baseline=joblib.load(results/'router'/f'{model}.joblib')
        extended=joblib.load(results/'router'/f'{model}-extended.joblib')
        controls={'fixed_global_steps':baseline['policy']['global_budget'],
                  'fixed_per_language_steps':baseline['policy']['language_budgets']}
        explained[model]={'controls':controls,'policies':{}}
        policies={'router':(baseline['policy']['estimator'],False),
                  'router_without_language':(baseline['ablation']['estimator'],False),
                  **{name:(value['estimator'] if isinstance(value,dict) else value,name!='laya_router')
                     for name,value in extended['policies'].items()}}
        lines += ['## '+model,'',f"Fixed global request: {controls['fixed_global_steps']} steps.",
                  'Fixed per-language requests: '+', '.join(f'{k} = {v}' for k,v in controls['fixed_per_language_steps'].items())+'.','']
        for name,(estimator,regression) in policies.items():
            detail=describe_pipeline(estimator,config['budgets'],regression)
            explained[model]['policies'][name]=detail
            lines += ['### '+name,'','```text',detail.get('readable_rules',detail['kind']),'```','']
    write_json(output/'rules.json',{'created_at':now(),'source':'sealed fitted development policies',
               'held_out_outcomes_read':False,'models':explained})
    (output/'rules.md').write_text('\n'.join(lines),encoding='utf-8')
    print({'models':len(explained),'refitted':False,'output':str(output)})


if __name__=='__main__':
    main()
