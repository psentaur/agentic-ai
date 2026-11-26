"""Verified pre-test or in-flight held-out backups; retain only complete JSON lines."""
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile

from .core import EXPECTED_CONTEXT, now, read_json, sha, write_json
from .final_protocol import load_source


def build_final_checkpoint(source, target, analysis=None):
    source,target=Path(source).resolve(),Path(target).resolve()
    if target==source or source in target.parents:
        raise ValueError('Backup must be outside the scientific source')
    config,manifest,records,results=load_source(source)
    from study.results import verify_freeze,load_scored,coverage
    freeze=verify_freeze(results/'freeze.json',EXPECTED_CONTEXT)
    freeze_hash=sha(results/'freeze.json')
    seal=read_json(results/'final-freeze-seal.json')
    if seal['freeze_sha256']!=freeze_hash or 'final_evaluation' not in freeze:
        raise ValueError('Complete sealed final lock required for held-out backups')
    static=[*sorted((source/'study').glob('*.py')),source/'configs/local-nf4.json',
            source/'data/manifest.json',source/'data/records.jsonl',
            *sorted((source/'data/raw').rglob('*.tsv')),results/'freeze.json',results/'final-freeze-seal.json',
            *[results/a['path'] for a in freeze['artifacts']]]
    static += [p for p in [results/'preflight.json',results/'environment-freeze.txt'] if p.is_file()]
    before={str(p):sha(p) for p in static}
    payload={'frozen/'+p.relative_to(source).as_posix():p.read_bytes() for p in static}
    for path in sorted((results/'raw').glob('*.json*')):
        content=path.read_bytes()
        if path.suffix=='.jsonl':
            content=content[:content.rfind(b'\n')+1]
        payload['frozen/'+path.relative_to(source).as_posix()]=content
    for path in sorted((results.parent/'test-launches').glob('*.json')):
        payload['provenance/test-launches/'+path.name]=path.read_bytes()
    # Validate the exact bytes going into the ZIP, not a later mutable raw file.
    with tempfile.TemporaryDirectory() as folder:
        staged=Path(folder)/'results'
        prefix='frozen/results/local-nf4-v1/'
        for name,data in payload.items():
            if name.startswith(prefix):
                path=staged/name.removeprefix(prefix)
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(data)
        rows=load_scored(config,manifest,records,staged)
        from .provenance_audit import audit_rows
        audit=audit_rows(rows,config,read_json(staged/'raw/environment.json'))
        if not audit['passed']:
            raise ValueError('Checkpoint output provenance validation failed')
        counts=coverage(config,manifest,records,rows)
    package=Path(__file__).parent
    for path in sorted(package.glob('*.py')):
        payload['extension/experiment_next/'+path.name]=path.read_bytes()
    for name in ['resume_test.py','collect_laya_test.py','requirements-analysis.txt','requirements-laya.txt',
                 'requirements-inference.txt','README.md']:
        payload['extension/'+name]=(package.parent/name).read_bytes()
    if analysis:
        analysis=Path(analysis).resolve()
        if analysis==source or source in analysis.parents:
            raise ValueError('Derived analysis must be outside the source')
        for path in sorted(analysis.rglob('*')):
            if path.is_file() and path.suffix in {'.json','.jsonl','.csv','.md','.png','.svg'} and 'staged-' not in path.as_posix():
                if path==analysis/'laya-test/status.json':
                    continue  # Do not contend with the live Windows status writer.
                payload['analysis/'+path.relative_to(analysis).as_posix()]=path.read_bytes()
    if before!={str(p):sha(p) for p in static}:
        raise ValueError('Frozen scientific inputs/artifacts changed during backup')
    feature_prefix='analysis/laya-test/features/'
    feature_members={name.removeprefix(feature_prefix):data for name,data in payload.items()
                     if name.startswith(feature_prefix) and name.endswith('.json')}
    validated_features=0
    if feature_members:
        from .laya_features import LayaClient,request_body
        protocol=read_json(results/'router/final/laya-protocol.json')
        with tempfile.TemporaryDirectory() as folder:
            cache=Path(folder)
            for name,data in feature_members.items():
                if Path(name).name!=name:
                    raise ValueError('Unexpected nested feature-cache member')
                (cache/name).write_bytes(data)
            client=LayaClient(cache,protocol)
            for question in records:
                if question['split']=='test':
                    key=client.request_key(request_body(question['question'],question['language']))
                    if (cache/(key+'.json')).exists():
                        client.extract(question['question'],question['language'])
                        validated_features+=1
        if validated_features!=len(feature_members):
            raise ValueError('Unknown/unmatched local test feature record in backup')
    status={'created_at':now(),'freeze_sha256':freeze_hash,'coverage':counts,'provenance_audit':audit,
            'laya_test_feature_records':validated_features,
            'raw_policy':'Only complete newline-terminated records copied; source files not repaired or rewritten',
            'model_weights_included':False,'credentials_included':False}
    payload['CHECKPOINT.md']=(
        '# Sealed held-out study checkpoint\n\n'
        f"Development: {counts['development']['complete']}/4,600. Held-out: {counts['test']['complete']}/6,900.\n\n"
        'The frozen directory has exact scientific source, pinned data/config, sealed fitted policies, '
        'feature definitions and every complete saved response captured by this backup. '
        'Weights and credentials are excluded. Never retrain or alter the protocol using test outcomes. '
        'Local Laya test feature caches, if collected, are under analysis/laya-test/features.\n\n'
        'For offline verification, install extension/requirements-analysis.txt and run from extension:\n\n'
        '```bash\npython -m experiment_next.final_protocol --source ../frozen --output ../recomputed verify\n```\n\n'
        'Final scoring requires all 6,900 Qwen responses and 450 genuine local feature records. '
        'An incomplete checkpoint is not a completed final experiment.\n').encode()
    payload['checkpoint-status.json']=(json.dumps(status,indent=2)+'\n').encode()
    hashes={name:hashlib.sha256(data).hexdigest() for name,data in payload.items()}
    payload['bundle-manifest.json']=(json.dumps(hashes,indent=2)+'\n').encode()
    target.parent.mkdir(parents=True,exist_ok=True)
    temporary=target.with_suffix(target.suffix+'.tmp')
    with zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED) as archive:
        for name,data in sorted(payload.items()):
            archive.writestr(name,data)
    with zipfile.ZipFile(temporary) as archive:
        if archive.testzip() is not None:
            raise ValueError('Backup CRC validation failed')
        for name,expected in hashes.items():
            if hashlib.sha256(archive.read(name)).hexdigest()!=expected:
                raise ValueError('Backup member checksum failed: '+name)
    temporary.replace(target)
    receipt={**status,'path':str(target),'sha256':sha(target),'bytes':target.stat().st_size}
    write_json(target.with_suffix('.manifest.json'),receipt)
    return receipt
