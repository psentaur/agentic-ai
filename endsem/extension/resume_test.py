"""Resume genuine held-out GPU generation only behind the complete sealed policy lock."""
import argparse
import json
import os
from pathlib import Path

from experiment_next.core import EXPECTED_CONTEXT, now, read_json, write_json
from experiment_next.final_protocol import verify_final_freeze


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--model', choices=['qwen3-1.7b','qwen3-4b'])
    parser.add_argument('--limit', type=int)
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--stop-file', type=Path)
    parser.add_argument('--storage-metadata', type=Path, required=True)
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error('--limit must be positive')
    config, manifest, records, rows, results, freeze, protocol = verify_final_freeze(args.source)
    if os.name != 'posix':
        raise RuntimeError('Use the unchanged Linux/POSIX inference runner')
    from study.inference import environment, run
    if {'config_hash': EXPECTED_CONTEXT, 'versions': environment()} != read_json(results/'raw/environment.json'):
        raise RuntimeError('Restore the original pinned Qwen inference versions')
    import torch
    if not torch.cuda.is_available() or torch.ones(8, device='cuda').sum().item() != 8:
        raise RuntimeError('CUDA check failed')
    metadata = {'checked_at': now(), 'phase': 'test', 'source': str(args.source.resolve()),
                'gpu': torch.cuda.get_device_name(), 'torch_cuda': torch.version.cuda,
                'model_filter': args.model, 'limit': args.limit, 'check_only': args.check_only,
                'freeze_seal': read_json(results/'final-freeze-seal.json'),
                'stop_file': str(args.stop_file) if args.stop_file else None,
                'stop_policy': 'Stop after the original writer appends and fsyncs the current completed response'}
    print(json.dumps(metadata, indent=2), flush=True)
    if args.check_only:
        return
    from experiment_next.checkpoint_control import CheckpointStop, checkpoint_writer
    if args.stop_file and args.stop_file.exists():
        print('Stop file already exists; no test generation started.', flush=True)
        return
    if args.stop_file:
        import study.inference as inference
        inference.append_jsonl = checkpoint_writer(inference.append_jsonl, args.stop_file)
    stamp = now().replace(':','').replace('.','-')
    write_json(results.parent/'test-launches'/f'{stamp}.json', metadata)
    try:
        from study.prompts import build_grid
        from study.results import load_scored
        from experiment_next.storage_control import require_storage
        storage = read_json(args.storage_metadata)
        limit = args.limit
        summaries = []
        for model in ([args.model] if args.model else config['models']):
            if args.stop_file and args.stop_file.exists():
                raise CheckpointStop('Stop requested at a model boundary; saved test responses are durable')
            # Check again before every model: code, artifacts and development outcomes stay sealed.
            verify_final_freeze(args.source)
            seen = {r['experiment_id'] for r in load_scored(config,manifest,records,results)}
            planned = build_grid(config,manifest,records,'test',EXPECTED_CONTEXT,model)
            if all(r['experiment_id'] in seen for r in planned):
                continue
            check = require_storage(config['models'][model],storage[model],os.environ['HF_HOME'],args.source)
            print(json.dumps({'model_storage_check':model,**check}),flush=True)
            outcome = run(config,manifest,records,results,'test',model,limit)
            summaries.append({'model':model,**outcome})
            if limit is not None:
                limit -= outcome['new_responses']
                if limit <= 0:
                    break
        print(json.dumps({'model_runs':summaries},indent=2),flush=True)
    except CheckpointStop as error:
        print(str(error),flush=True)
        write_json(results.parent/'test-launches'/f'{stamp}-stopped.json',
                   {'stopped_at':now(),'reason':str(error),'stop_file':str(args.stop_file)})


if __name__ == '__main__':
    main()
