"""Verified portable development checkpoint, excluding weights and credentials."""
import hashlib
import json
import os
from pathlib import Path
import zipfile

from .core import EXPECTED_CONTEXT,load_experiment,now,sha,snapshot,write_json


def build_checkpoint(source,target,analysis_dir=None,provenance_dir=None,extra_analysis_dirs=None):
    source,target=Path(source).resolve(),Path(target).resolve()
    if target==source or source in target.parents:
        raise ValueError('Checkpoint must be written outside the scientific source')
    config,manifest,records,rows,results=load_experiment(source)
    from study.results import coverage
    if (results/'freeze.json').exists():
        raise ValueError('This packager is for development before final policy freeze')
    before=snapshot(source)
    inputs=[*sorted((source/'study').glob('*.py')),source/'configs/local-nf4.json',
            source/'data/manifest.json',source/'data/records.jsonl',
            *sorted((source/'data/raw').rglob('*.tsv')),
            *[p for p in sorted((results/'raw').glob('*.json*')) if not p.name.endswith('.errors.jsonl')]]
    for name in ['preflight.json','environment-freeze.txt']:
        if (results/name).exists():
            inputs.append(results/name)
    members={'frozen/'+p.relative_to(source).as_posix():p for p in inputs}
    for p in sorted((results.parent/'resume-launches').glob('*.json')):
        members['provenance/resume-launches/'+p.name]=p
    extension=Path(__file__).resolve().parents[1]
    for p in sorted((extension/'experiment_next').glob('*.py')):
        members['extension/experiment_next/'+p.name]=p
    for name in ['resume_development.py','run_accuracy_control.py','requirements-analysis.txt','requirements-inference.txt','README.md']:
        members['extension/'+name]=extension/name
    for name in ['run_laya_development.py', 'run_laya_comparison.py', 'requirements-laya.txt']:
        if (extension/name).is_file():
            members['extension/'+name]=extension/name
    if analysis_dir:
        analysis_dir=Path(analysis_dir)
        for p in sorted(analysis_dir.rglob('*')):
            if p.is_file() and p.suffix in {'.json','.jsonl','.csv','.md','.png','.svg'}:
                members['analysis/'+p.relative_to(analysis_dir).as_posix()]=p
    for label,directory in (extra_analysis_dirs or {}).items():
        if not label or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-_' for c in label):
            raise ValueError('Extra analysis label must be a simple lowercase name')
        directory=Path(directory).resolve()
        if directory==source or source in directory.parents:
            raise ValueError('Extra analysis must stay outside the frozen scientific source')
        for p in sorted(directory.rglob('*')):
            if p.is_file() and p.suffix in {'.json','.jsonl','.csv','.md','.png','.svg'}:
                members['analysis-extensions/'+label+'/'+p.relative_to(directory).as_posix()]=p
    if provenance_dir:
        provenance_dir=Path(provenance_dir)
        for name in ['laptop-status.json','verification.json']:
            if (provenance_dir/name).exists():
                members['provenance/'+name]=provenance_dir/name
        for pattern in ['*-launch.json','*-stop.json','*-final.json']:
            for p in sorted((provenance_dir/'laptop-runs').glob(pattern)):
                members['provenance/laptop-runs/'+p.name]=p
    payload={name:path.read_bytes() for name,path in members.items()}
    if before!=snapshot(source):
        raise ValueError('Scientific inputs changed during packaging; retry after the worker stops')
    counts=coverage(config,manifest,records,rows)
    full=counts['development']['complete']==counts['development']['expected']
    instructions=f'''# Verified development checkpoint

Created {now()}. Saved responses: {len(rows)} of 4,600 development outputs.
Held-out test outputs: {counts['test']['complete']} of 6,900.
Scientific context: `{EXPECTED_CONTEXT}`.

The `frozen` directory contains exact source bytes, pinned data/configuration,
original environment metadata and genuine saved responses. Preserve LF line endings.
Model weights and API credentials are not included. `bundle-manifest.json` records
the SHA256 of each member. This is a development checkpoint, not a final test-policy freeze.

To recompute the {'full development' if full else 'completed pilot'} router analysis without a GPU:

```bash
cd extension
python -m pip install -r requirements-analysis.txt
python -m experiment_next --source ../frozen --output ../recomputed baseline-cv --scope {'development' if full else 'pilot'}
```

Use the explicit source/output options above. To resume missing development responses
on Linux/CUDA, install `requirements-inference.txt` in an isolated environment, then
run `python resume_development.py --source ../frozen --check-only` before generation.
Final policy selection and a verified freeze/evaluator covering all chosen methods
are still required before test access. Jev is optional. Local Laya development
features, when included under analysis-extensions, can be replayed without an API
key; see that extension's reproduce.md for its explicit comparison command.
'''
    payload['CHECKPOINT.md']=instructions.encode()
    manifest_files={name:hashlib.sha256(data).hexdigest() for name,data in payload.items()}
    payload['bundle-manifest.json']=(json.dumps(manifest_files,indent=2)+'\n').encode()
    target.parent.mkdir(parents=True,exist_ok=True)
    temporary=target.with_name(target.name+f'.{os.getpid()}.tmp')
    with zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED) as archive:
        for name,data in sorted(payload.items()):
            archive.writestr(name,data)
    with zipfile.ZipFile(temporary) as archive:
        if archive.testzip() is not None:
            raise ValueError('Checkpoint CRC verification failed')
        for name,expected in manifest_files.items():
            if hashlib.sha256(archive.read(name)).hexdigest()!=expected:
                raise ValueError('Checkpoint SHA256 verification failed: '+name)
    temporary.replace(target)
    receipt={'created_at':now(),'context_hash':EXPECTED_CONTEXT,'saved_responses':len(rows),
             'coverage':counts,'zip_sha256':sha(target),'member_sha256':manifest_files}
    write_json(target.with_suffix('.manifest.json'),receipt)
    return {'path':str(target),'sha256':receipt['zip_sha256'],'saved_responses':len(rows),
            'bytes':target.stat().st_size}
