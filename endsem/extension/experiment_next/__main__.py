from __future__ import annotations

import argparse
import json
from pathlib import Path

from .core import DEFAULT_OUTPUT, DEFAULT_SOURCE, load_experiment, snapshot, write_json


def main():
    parser = argparse.ArgumentParser(description="Development-only extensions, outside the frozen study source")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("audit")
    commands.add_parser("review")
    for name in ("baseline-cv", "jev-plan", "jev-collect", "jev-cv"):
        p = commands.add_parser(name)
        p.add_argument("--scope", choices=["pilot", "development"], default="pilot")
        if name in ('baseline-cv','jev-cv'):
            p.add_argument('--model',choices=['qwen3-1.7b','qwen3-4b'])
        if name.startswith("jev"):
            p.add_argument("--cache", type=Path)
        if name == "jev-collect":
            p.add_argument("--live", action="store_true", help="Explicitly permit real API requests; requires TYPESAFE_API_KEY")
            p.add_argument("--limit", type=int, default=3, help="Maximum attempted uncached questions; cached questions do not consume this limit")
    args = parser.parse_args()
    source = args.source.resolve()
    args.output = args.output.resolve()
    # Keep every generated artifact outside the frozen source tree.
    if args.output == source or source in args.output.parents:
        parser.error("Output must be outside the frozen source directory")
    before = snapshot(source)
    concurrent_exclusions=set()
    model_filter=getattr(args,'model',None)
    if model_filter:
        other='qwen3-4b' if model_filter=='qwen3-1.7b' else 'qwen3-1.7b'
        concurrent_exclusions={f'results/local-nf4-v1/raw/{other}.jsonl',
                               f'results/local-nf4-v1/raw/{other}.errors.jsonl'}
        before={k:v for k,v in before.items() if k not in concurrent_exclusions}
    try:
        if args.command == "audit":
            from .audit import audit
            result = audit(source, args.output)
            print(json.dumps({"coverage": result["coverage"], "runtime": result["runtime"]}, indent=2))
        elif args.command == "review":
            from .review import export_review
            print(json.dumps(export_review(source, args.output), indent=2))
        elif args.command in ("baseline-cv", "jev-cv"):
            from .validation import run_cv
            from .jev import JevClient
            cache = getattr(args, "cache", None) or args.output / "jev-cache"
            client = JevClient(cache) if args.command == "jev-cv" else None
            metrics = run_cv(source, args.output, args.scope, client, args.model)
            print(json.dumps({"scope": metrics["scope"], "summary": metrics["summary"]}, indent=2))
        else:
            from .core import complete_questions
            from .jev import JevClient, FeatureUnavailable, plan_features
            config, manifest, records, rows, _ = load_experiment(source)
            # Development feature collection can precede solver generation, without exposing answers.
            questions = ([r for r in records if r["split"] == "development"] if args.scope == "development"
                         else complete_questions(config, manifest, records, rows, "pilot"))
            cache = (args.cache or args.output / "jev-cache").resolve()
            if cache == source or source in cache.parents:
                parser.error("Feature cache must be outside the frozen source directory")
            plan = plan_features(questions, cache)
            write_json(args.output / f"jev-{args.scope}-request-plan.json", plan)
            if args.command == "jev-plan":
                print(json.dumps({k: v for k, v in plan.items() if k != "requests"}, indent=2))
                print(f"Prepared {len(plan['requests'])} requests. No API calls made.")
            else:
                if args.limit < 1:
                    parser.error("--limit must be positive")
                client = JevClient(cache, live=args.live)
                success, failed, attempted = [], [], 0
                for row in questions:
                    from .jev import request_key, request_body
                    cached = (cache / (request_key(request_body(row["question"], row["language"])) + ".json")).exists()
                    if not cached and attempted >= args.limit:
                        continue
                    if not cached:
                        attempted += 1
                    try:
                        _, metadata = client.extract(row["question"], row["language"])
                        success.append({"problem_id": row["problem_id"], "language": row["language"],
                                        "request_key": metadata["request_key"], "cache_hit": metadata["cache_hit"]})
                    except FeatureUnavailable as error:
                        failed.append({"problem_id": row["problem_id"], "language": row["language"], "error": str(error)})
                report = {"success": success, "failed": failed, "uncached_attempts": attempted,
                          "live_enabled": args.live, "scope": args.scope}
                # Each invocation has its own ledger; do not erase earlier failures when resuming.
                from .core import now
                stamp = now().replace(":", "").replace(".", "-")
                write_json(args.output / "jev-collection-logs" / f"{stamp}.json", report)
                print(json.dumps(report, indent=2))
    finally:
        after = snapshot(source)
        after={k:v for k,v in after.items() if k not in concurrent_exclusions}
        write_json(args.output / "source-preservation-latest.json", {"unchanged": before == after,
                   "concurrent_output_exclusions":sorted(concurrent_exclusions),"before": before, "after": after})
        if before != after:
            raise RuntimeError("Frozen scientific files changed during this command")


if __name__ == "__main__":
    main()
