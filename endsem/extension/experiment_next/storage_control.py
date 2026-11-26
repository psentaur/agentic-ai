"""Check host storage at model boundaries without altering scientific inference."""
from pathlib import Path
import shutil

from .checkpoint_control import CheckpointStop


def missing_weights(specification, metadata, cache_home):
    if (metadata['name'] != specification['name'] or metadata['revision'] != specification['revision']):
        raise ValueError('Storage metadata does not match the pinned model revision')
    folder=(Path(cache_home)/'hub'/('models--'+specification['name'].replace('/','--'))/
            'snapshots'/specification['revision'])
    missing=0
    for name,size in metadata['weight_files'].items():
        if Path(name).name != name or type(size) is not int or size < 0:
            raise ValueError('Unexpected model weight metadata')
        path=folder/name
        if not path.is_file() or path.stat().st_size != size:
            missing += size
    return missing


def require_storage(specification, metadata, cache_home, host_path, reserve_bytes=3*1024**3):
    missing=missing_weights(specification,metadata,cache_home)
    available=shutil.disk_usage(host_path).free
    required=missing+reserve_bytes
    if available < required:
        raise CheckpointStop(f'Storage checkpoint: {available/1024**3:.2f} GiB free; '
                             f'{required/1024**3:.2f} GiB needed for uncached weights and reserve. '
                             'Completed responses are preserved; free space before resuming.')
    return {'free_bytes':available,'missing_weight_bytes':missing,'reserve_bytes':reserve_bytes}
