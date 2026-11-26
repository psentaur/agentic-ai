"""Run real local Laya extraction on development questions only, with durable caches."""
import os
os.environ.update(USE_TF='0', USE_FLAX='0', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                  TOKENIZERS_PARALLELISM='false')
import argparse
import importlib.metadata
import json
from pathlib import Path
import platform
import shutil
import sys
import time

from experiment_next.core import digest, load_experiment, now, read_json, sha, snapshot, write_json
from experiment_next.laya_features import (LayaClient, MODEL, REVISION, SDK_VERSION, SETTINGS,
                                           check_no_truncation, make_protocol, request_body)

ROOT = Path(__file__).resolve().parents[2]
PROBES = [
    ('fraction_or_percent', True, 'A bag contains 20 marbles. One quarter are blue. How many are blue?'),
    ('fraction_or_percent', False, 'A bag contains 20 blue marbles and 5 red marbles. How many marbles are there?'),
    ('rate_or_equal_groups', True, 'Each notebook costs 3 dollars. What do 4 notebooks cost?'),
    ('rate_or_equal_groups', False, 'Anna has 3 dollars and receives 4 more dollars. How much does she have?'),
    ('unit_conversion', True, 'A rope is 2 metres long. How long is it in centimetres?'),
    ('unit_conversion', False, 'A rope is 2 metres long and another is 3 metres long. What is their combined length in metres?'),
    ('comparison_relationship', True, 'Anna has 5 books. Ben has 3 more books than Anna. How many books does Ben have?'),
    ('comparison_relationship', False, 'Anna has 5 books. Ben has 3 books. How many books do they have in total?'),
    ('part_whole', True, 'A basket contains 10 apples. Four apples are removed. How many remain?'),
    ('part_whole', False, 'A car travels at 10 kilometres per hour for 4 hours. What distance does it travel?'),
    ('linked_intermediate', True, 'Anna buys 3 boxes with 4 pencils each and gives away 2 pencils. How many pencils remain?'),
    ('linked_intermediate', False, 'Anna has 3 pencils and gets 4 more. How many pencils does she have?'),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collect', action='store_true', help='Collect all 300 development pairs after the smoke check')
    args = parser.parse_args()
    source = ROOT/'work/laptop-study/frozen'
    output = ROOT/'outputs/experiment-next/laya-development'
    before = snapshot(source)
    output.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    try:
        config, manifest, records, rows, results = load_experiment(source)
        if (results/'freeze.json').exists():
            raise ValueError('Do not add a new feature protocol after final policy freeze')
        assert len(rows) == 4600
        questions = sorted([{'problem_id': r['problem_id'], 'language': r['language'], 'question': r['question']}
                            for r in records if r['split'] == 'development'],
                           key=lambda r: (r['problem_id'], r['language']))
        assert len(questions) == 300
        download = read_json(ROOT/'work/laya-setup/model-download.json')
        assert download['model'] == MODEL and download['revision'] == REVISION
        model_path = Path(download['snapshot_path'])
        for name, metadata in download['files'].items():
            assert sha(model_path/name) == metadata['sha256'], 'Laya model bytes changed: '+name
        versions = {name: importlib.metadata.version(name) for name in
                    ('laya', 'torch', 'transformers', 'tokenizers', 'huggingface-hub', 'safetensors', 'numpy')}
        versions.update(python=sys.version, platform=platform.platform(),
                        wheel_sha256=sha(ROOT/'work/laya-setup/laya-0.3.20-py3-none-any.whl'))
        assert versions['laya'] == SDK_VERSION
        # SDK 0.3.20 normalizes tokenizer metadata for transformers compatibility.
        # Keep upstream bytes intact and record both the original and effective files.
        import torch
        import laya
        from laya.agent import _fix_tokenizer_config
        torch.set_num_threads(SETTINGS['threads'])
        torch.set_num_interop_threads(1)
        torch.manual_seed(SETTINGS['seed'])
        torch.use_deterministic_algorithms(True)
        runtime_path = ROOT/'work/laya-model-cache'/('runtime-'+REVISION)
        runtime_path.mkdir(exist_ok=True)
        for name in download['files']:
            target = runtime_path/name
            target.parent.mkdir(parents=True, exist_ok=True)
            if name == 'model.safetensors':
                if not target.exists():
                    os.link(model_path/name, target)
                assert sha(target) == download['files'][name]['sha256']
            else:
                shutil.copyfile(model_path/name, target)
        _fix_tokenizer_config(str(runtime_path))
        effective = {name: {'sha256': sha(runtime_path/name), 'bytes': (runtime_path/name).stat().st_size}
                     for name in download['files']}
        protocol = make_protocol(download, versions)
        protocol['effective_model_files'] = effective
        protocol['tokenizer_compatibility_patch'] = {
            'method': 'laya.agent._fix_tokenizer_config from the pinned SDK, on a separate runtime copy',
            'changed_files': [name for name in effective if effective[name] != download['files'][name]],
            'upstream_snapshot_unchanged': True}
        protocol_path = output/'protocol.json'
        if protocol_path.exists():
            previous = read_json(protocol_path)
            if 'effective_model_files' not in previous:
                # Initial setup stopped after one synthetic probe and before any MGSM features.
                assert not list((output/'features').glob('*.json'))
                shutil.copyfile(protocol_path, output/'initial-setup-protocol.json')
                write_json(protocol_path, protocol)
            else:
                assert previous == protocol, 'Existing feature protocol changed; do not mix caches'
        else:
            write_json(protocol_path, protocol)
        write_json(output/'status.json', {'stage': 'loading_model', 'checked_at': now(), 'expected': 300,
                                        'model': MODEL, 'revision': REVISION, 'api_charge_usd': 0})
        agent = laya.Agent(str(runtime_path), device=SETTINGS['device'], fast=False, compile=False)
        agent.model.eval()
        assert all(sha(runtime_path/name) == info['sha256'] for name, info in effective.items())
        assert all(sha(model_path/name) == info['sha256'] for name, info in download['files'].items())
        client = LayaClient(output/'features', protocol, agent)
        lengths = []
        for row in questions:
            lengths.append(check_no_truncation(agent, request_body(row['question'], row['language'])))
        write_json(output/'token-budget-audit.json', {'questions_checked': len(questions), 'passed': True,
                    'max_state_tokens': max(r['state_tokens'] for r in lengths),
                    'max_sequence_tokens': max(r['longest_sequence_tokens'] for r in lengths),
                    'settings': SETTINGS})
        # Controlled synthetic checks are not MGSM results or independent human labels.
        probe_client = LayaClient(output/'controlled-probes', protocol, agent)
        probes = []
        for feature, expected, text in PROBES:
            values, metadata = probe_client.extract(text, 'en')
            probability = values['laya_'+feature]
            probes.append({'feature': feature, 'expected_present': expected, 'question': text,
                           'probability_present': probability, 'prediction_matches': (probability >= .5) == expected,
                           'request_key': metadata['request_key']})
        write_json(output/'controlled-probe-results.json', {'purpose': 'Synthetic automatic sanity checks; not a domain calibration estimate',
                    'correct': sum(r['prediction_matches'] for r in probes), 'total': len(probes), 'rows': probes})
        smoke = [next(r for r in questions if r['language'] == language) for language in ('en', 'bn', 'te')]
        smoke_results = []
        for row in smoke:
            values, metadata = client.extract(row['question'], row['language'])
            smoke_results.append({**row, 'features': values, 'request_key': metadata['request_key'],
                                  'latency_seconds': metadata['latency_seconds']})
        write_json(output/'smoke-results.json', {'responses': smoke_results, 'semantic_human_review': 'pending',
                                               'api_charge_usd': 0})
        print(json.dumps({'stage': 'smoke_complete', 'pairs': 3, 'controlled_probe_matches': sum(r['prediction_matches'] for r in probes),
                          'controlled_probe_total': len(probes)}, ensure_ascii=False), flush=True)
        selected = questions if args.collect else smoke
        failures = []
        for index, row in enumerate(selected):
            try:
                values, metadata = client.extract(row['question'], row['language'])
            except Exception as error:
                failures.append({'problem_id': row['problem_id'], 'language': row['language'],
                                 'error_type': type(error).__name__, 'message': str(error)})
            write_json(output/'status.json', {'stage': 'collecting' if args.collect else 'smoke_complete',
                       'checked_at': now(), 'processed': index+1, 'selected': len(selected), 'expected': 300,
                       'saved_feature_records': len(list((output/'features').glob('*.json'))),
                       'failures': failures, 'api_charge_usd': 0, 'test_remains_locked': True})
            if (index+1) % 10 == 0:
                print('Processed', index+1, 'of', len(selected), flush=True)
        offline = LayaClient(output/'features', protocol)
        valid, missing, latency, usage = [], [], [], 0
        for row in questions:
            try:
                _, metadata = offline.extract(row['question'], row['language'])
                valid.append({'problem_id': row['problem_id'], 'language': row['language'],
                              'request_key': metadata['request_key'], 'response_sha256': metadata['response_sha256']})
                latency.append(metadata['latency_seconds'])
                usage += metadata['response']['usage']['input_tokens']
            except Exception:
                missing.append({'problem_id': row['problem_id'], 'language': row['language']})
        complete = len(valid) == 300
        status = {'stage': 'development_features_complete' if complete else 'partial_features', 'checked_at': now(),
                  'saved_feature_records': len(valid), 'expected': 300, 'missing': missing, 'failures': failures,
                  'protocol_sha256': digest(protocol), 'api_charge_usd': 0, 'device': str(agent.device),
                  'input_token_work': usage, 'mean_extraction_seconds': sum(latency)/len(latency),
                  'total_run_seconds': time.perf_counter()-started, 'test_remains_locked': True,
                  'semantic_human_review': 'pending', 'cache_manifest': valid}
        write_json(output/'status.json', status)
        print(json.dumps({k: v for k, v in status.items() if k not in ('cache_manifest', 'missing')}, indent=2), flush=True)
        if args.collect and not complete:
            raise RuntimeError('Some genuine Laya development features are unavailable; comparison must not drop them')
    finally:
        after = snapshot(source)
        write_json(output/'source-preservation.json', {'unchanged': before == after, 'before': before, 'after': after})
        if before != after:
            raise RuntimeError('Scientific source or Qwen responses changed during Laya extraction')


if __name__ == '__main__':
    main()
