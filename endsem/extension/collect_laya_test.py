"""Question-only held-out feature extraction with the exact sealed development protocol."""
import os
os.environ.update(USE_TF='0',USE_FLAX='0',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',TOKENIZERS_PARALLELISM='false')
import argparse
import importlib.metadata
from pathlib import Path
import time

from experiment_next.core import digest, now, read_json, sha, write_json
from experiment_next.final_protocol import verify_final_freeze
from experiment_next.laya_features import LayaClient, SETTINGS

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=ROOT/'work/laptop-study/frozen')
    parser.add_argument('--output',type=Path,default=ROOT/'outputs/experiment-next/final-evaluation/laya-test')
    parser.add_argument('--limit',type=int)
    parser.add_argument('--stop-file',type=Path)
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error('--limit must be positive')
    if args.stop_file and args.stop_file.exists():
        print('Stop requested; no new Laya test features started.',flush=True)
        return
    source, output = args.source.resolve(), args.output.resolve()
    if output == source or source in output.parents:
        raise ValueError('Feature output must stay outside the scientific source')
    config, manifest, records, _, results, freeze, protocol = verify_final_freeze(source)
    for name, expected in protocol['extraction_versions'].items():
        if name not in ('python','platform','wheel_sha256') and importlib.metadata.version(name) != expected:
            raise ValueError('Restore the frozen Laya extraction dependency: '+name)
    setup = read_json(ROOT/'work/laya-setup/model-download.json')
    runtime = ROOT/'work/laya-model-cache'/('runtime-'+protocol['revision'])
    if setup['model'] != protocol['model'] or setup['revision'] != protocol['revision']:
        raise ValueError('Laya model identity changed')
    for name, info in protocol['effective_model_files'].items():
        if sha(runtime/name) != info['sha256']:
            raise ValueError('Effective Laya model file changed: '+name)
    import torch
    import laya
    torch.set_num_threads(SETTINGS['threads'])
    torch.set_num_interop_threads(1)
    torch.manual_seed(SETTINGS['seed'])
    torch.use_deterministic_algorithms(True)
    agent = laya.Agent(str(runtime),device=SETTINGS['device'],fast=False,compile=False)
    agent.model.eval()
    client = LayaClient(output/'features',protocol,agent)
    write_json(output/'protocol.json',protocol)
    questions = sorted([{'problem_id':r['problem_id'],'language':r['language'],'question':r['question']}
                        for r in records if r['problem_id'] in set(manifest['splits']['test'])],
                       key=lambda r:(r['problem_id'],r['language']))
    if len(questions) != 450:
        raise ValueError('Held-out feature grid is not 450 question-language pairs')
    attempted, failures = 0, []
    start = time.perf_counter()
    for index,row in enumerate(questions):
        if args.stop_file and args.stop_file.exists():
            break
        from experiment_next.laya_features import request_body
        cached = (client.cache/(client.request_key(request_body(row['question'],row['language']))+'.json')).exists()
        if not cached and args.limit is not None and attempted >= args.limit:
            continue
        if not cached:
            attempted += 1
        try:
            client.extract(row['question'],row['language'])
        except Exception as error:
            failures.append({'problem_id':row['problem_id'],'language':row['language'],
                             'type':type(error).__name__,'message':str(error)})
        write_json(output/'status.json',{'checked_at':now(),'stage':'collecting','expected':450,
                   'saved_feature_records':len(list(client.cache.glob('*.json'))),'processed':index+1,
                   'uncached_attempts':attempted,'failures':failures,'api_charge_usd':0})
        if (index+1)%25 == 0:
            print('Processed test features:',index+1,'of 450',flush=True)
    offline = LayaClient(output/'features',protocol)
    valid, missing, latencies, tokens = [], [], [], 0
    for row in questions:
        try:
            _,metadata=offline.extract(row['question'],row['language'])
            valid.append({'problem_id':row['problem_id'],'language':row['language'],
                          'request_key':metadata['request_key'],'response_sha256':metadata['response_sha256']})
            latencies.append(metadata['latency_seconds'])
            tokens += metadata['response']['usage']['input_tokens']
        except Exception:
            missing.append({'problem_id':row['problem_id'],'language':row['language']})
    verify_final_freeze(source)
    status={'checked_at':now(),'stage':'complete' if len(valid)==450 else 'partial',
            'saved_feature_records':len(valid),'expected':450,'missing':missing,'failures':failures,
            'protocol_sha256':digest(protocol),'api_charge_usd':0,'input_token_work':tokens,
            'mean_extraction_seconds':sum(latencies)/len(latencies) if latencies else None,
            'run_seconds':time.perf_counter()-start,'cache_manifest':valid,'human_review':'pending'}
    write_json(output/'status.json',status)
    print({k:v for k,v in status.items() if k not in ('missing','cache_manifest')},flush=True)
    if args.limit is None and len(valid)!=450 and not (args.stop_file and args.stop_file.exists()):
        raise RuntimeError('Held-out features incomplete; no questions may be dropped from evaluation')


if __name__ == '__main__':
    main()
