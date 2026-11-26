"""Resume the original development run in a matching Linux GPU environment.

No new fingerprints, prompts, scores, or environment metadata are substituted.
This entry point never unlocks or runs the test split.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from experiment_next.core import DEFAULT_SOURCE, EXPECTED_CONTEXT, load_experiment, now, read_json, write_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--model", choices=["qwen3-1.7b", "qwen3-4b"])
    parser.add_argument("--limit", type=int, help="Maximum NEW responses; completed records are skipped")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--stop-file", type=Path, help="Stop after a durable response if this external control file exists")
    parser.add_argument("--storage-metadata", type=Path, help="Recheck space before each model against pinned weight metadata")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    config, manifest, records, _, results = load_experiment(args.source)
    if os.name != "posix":
        raise RuntimeError("Use Linux for the unchanged fcntl-based generation runner. No inference started.")
    from study.inference import environment, run
    expected = read_json(results / "raw/environment.json")
    if {"config_hash": EXPECTED_CONTEXT, "versions": environment()} != expected:
        raise RuntimeError("Restore the recorded package versions before resuming. No inference started.")
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable. No inference started.")
    # Exercise real GPU allocation before committing a launch record.
    if torch.ones(8, device="cuda").sum().item() != 8:
        raise RuntimeError("CUDA tensor sanity check failed")
    metadata = {"checked_at": now(), "source": str(args.source.resolve()), "context_hash": EXPECTED_CONTEXT,
                "gpu": torch.cuda.get_device_name(), "torch_cuda": torch.version.cuda,
                "model_filter": args.model, "limit": args.limit, "check_only": args.check_only}
    print(json.dumps(metadata, indent=2), flush=True)
    if args.check_only:
        return
    from experiment_next.checkpoint_control import CheckpointStop, checkpoint_writer
    if args.stop_file and args.stop_file.exists():
        print("Stop file already exists; no new generation was started.", flush=True)
        return
    if args.stop_file:
        import study.inference as inference
        inference.append_jsonl = checkpoint_writer(inference.append_jsonl, args.stop_file)
        metadata["stop_file"] = str(args.stop_file)
        metadata["stop_policy"] = "Stop after the original writer has appended and fsynced a completed response"
    metadata['model_schedule']='Sequential model calls to the unchanged inference runner; completed jobs are skipped'
    if args.storage_metadata:
        metadata['storage_metadata_path']=str(args.storage_metadata)
        metadata['storage_reserve_bytes']=3*1024**3
    # Sidecar launch provenance belongs outside the hashed raw experiment records.
    stamp = now().replace(":", "").replace(".", "-")
    write_json(results.parent / "resume-launches" / f"{stamp}.json", metadata)
    try:
        from study.prompts import build_grid
        from study.results import load_scored
        remaining_limit=args.limit
        summaries=[]
        for model in ([args.model] if args.model else config['models']):
            if args.stop_file and args.stop_file.exists():
                raise CheckpointStop('Stop requested at a model boundary; completed responses are saved')
            seen={r['experiment_id'] for r in load_scored(config,manifest,records,results)}
            planned=build_grid(config,manifest,records,'development',EXPECTED_CONTEXT,model)
            if all(r['experiment_id'] in seen for r in planned):
                continue
            if args.storage_metadata:
                from experiment_next.storage_control import require_storage
                storage=read_json(args.storage_metadata)
                check=require_storage(config['models'][model],storage[model],os.environ['HF_HOME'],args.source)
                print(json.dumps({'model_storage_check':model,**check}),flush=True)
            outcome=run(config,manifest,records,results,'development',model,remaining_limit)
            summaries.append({'model':model,**outcome})
            if remaining_limit is not None:
                remaining_limit-=outcome['new_responses']
                if remaining_limit<=0:
                    break
        print(json.dumps({'model_runs':summaries},indent=2))
    except CheckpointStop as error:
        print(str(error), flush=True)
        write_json(results.parent / "resume-launches" / f"{stamp}-stopped.json",
                   {"stopped_at": now(), "reason": str(error), "stop_file": str(args.stop_file)})


if __name__ == "__main__":
    main()
