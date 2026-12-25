"""The only field entry. No state store, credentials, shell, submission or cleanup calls."""
import os
from pathlib import Path

from ..config import loads
from ..errors import require
from ..paths import fsync_dir, overlaps, read_small, safe_path, write_new
from ..provenance import canonical
from ..submission import admission, preflight, runner
from ..submission.boundary import protected_target
from ..submission.models import checked
from .capture import FIELD, acquire, profile_check
from .identity import fingerprint


def check(path):
    """Reuse the offline field config and existing reviewed scheduler pins only."""
    raw = loads(read_small(path))
    config = checked(raw, 'draft_config' if raw['profile']['approval']['reviewer'] is None else 'config')
    p = config['profile']
    profile_check(p)
    preflight.validate_config_settings(p)
    runner.validate_target_runtime()
    preflight.verify_runtime_identity(p)
    for name in ('qstat','qacct'):
        client = Path(p[name+'_path'])
        require(client.name == name and protected_target(client).name == name and client.is_file()
                and os.access(client, os.X_OK), 'MONITOR_CLIENT')
    preflight.proof(p, 'dialect_evidence', 'dialect')
    preflight.proof(p, 'scheduler_rqs_evidence', 'rqs')
    return config


def defaults(p):
    records = admission.qstat_defaults(p)
    cell, user = admission.qstat_default_paths(p)
    return {k: None if records[str(path)] is None else records[str(path)].decode('utf-8')
            for k,path in (('cell',cell),('user',user))}


def output_directory(path, p):
    roots = p['roots']
    excluded = roots['protected'] + roots['source'] + [roots[k] for k in ('output','registry','state','lock')]
    require(all(Path(item).anchor == '/' and '..' not in Path(item).parts
                and not overlaps(path, item) for item in excluded), 'OUTPUT_SCOPE')
    require(path.anchor == '/', 'OUTPUT_SCOPE')
    path = safe_path(path)
    parent = path.parent.stat()
    require(parent.st_uid == os.getuid() and not parent.st_mode & 0o077, 'PRIVATE_PARENT_REQUIRED')
    path.mkdir(mode=0o700)
    fsync_dir(path.parent)


def save(directory, name, record):
    write_new(directory/name, canonical(record))
    fsync_dir(directory)


def collect(config_path, dest, ids, ledger=None, policy=None, run_id=None):
    from .assessment import evaluate
    from .metadata import measure
    config = check(config_path)
    profile = config['profile']
    output_directory(dest, profile)
    def metadata(capture):
        return measure(config, capture, run_id, evaluate(capture))
    result = acquire(profile, FIELD, runner.BoundedRunner(profile).query, lambda: defaults(profile),
                     ids=ids, ledger=ledger, policy=policy, metadata=metadata if run_id else None)
    save(dest, 'capture.json', result)
    report = evaluate(result)
    save(dest, 'measured.json', report)
    save(dest, 'digests.json', {k: fingerprint(v) for k,v in
                                (('capture.json',result),('measured.json',report))})
    return report
