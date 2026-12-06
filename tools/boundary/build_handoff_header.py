"""Write a build header to stdout from an independently pinned private node policy."""
import argparse
import json
import re
from pathlib import Path

from ai_chem_input.config import loads
from ai_chem_input.errors import require
from ai_chem_input.paths import overlaps, read_small
from ai_chem_input.provenance import sha256
from ai_chem_input.submission.field import MODE, WAIT_MODE, verify_payload
from ai_chem_input.submission.handoff import check_capture, read_handoff_policy


def header(policy, digest):
    require(policy['shell'] == policy['executables']['shell'], 'HANDOFF_SHELL')
    if policy.get('mode') in (MODE, WAIT_MODE):
        verify_payload(policy)
        require(dict(path='/etc/ld.so.cache', sha256=policy['cache_sha256']) in policy['bootstrap_files'],
                'FIELD_CACHE')
    pins = [policy['python'], *policy['bootstrap_files']]
    require(len({p['path'] for p in pins}) == len(pins), 'HANDOFF_RELEASE')
    for pin in pins:
        path = Path(pin['path'])
        require(str(path) == pin['path'] and '..' not in path.parts, 'HANDOFF_RELEASE')
    require(policy['executables']['rsh'] is not None, 'HANDOFF_PE_WRAPPER')
    require(not any(overlaps(policy['log_dir'], policy[key]) for key in ('cwd', 'source_root')),
            'HANDOFF_LOG_DIRECTORY')
    values = dict(log_dir=policy['log_dir'], spool_root=policy['active_jobs'], wrapper_target=policy['executables']['rsh']['path'],
                  policy_digest=digest, node=policy['host'], python=policy['python']['path'],
                  source=policy['source_root'], script_digest=policy['script_sha256'],
                  job_cwd=policy['cwd'], shell_path=policy['shell']['path'],
                  shell_digest=policy['shell']['sha256'])
    preload = policy['preload']
    if preload:
        check_capture(policy)
    values.update(cache_digest=preload['cache']['sha256'] if preload else '',
                  preload_path=preload['library']['path'] if preload else '',
                  preload_digest=preload['library']['sha256'] if preload else '',
                  config_digest=preload['config']['sha256'] if preload else '')
    # All interpolated strings are schema-constrained paths, identifiers or hex.
    lines = ['static const char '+k+'[] = '+json.dumps(v)+';' for k,v in values.items()]
    if policy.get('mode') == WAIT_MODE:
        lines.append('#define FIELD_WAIT_V3 1')
    lines.append('static const uid_t job_uid = '+str(policy['uid'])+';')
    lines.append('static const struct file_pin release[] = {')
    lines.extend('    {'+json.dumps(p['path'])+', '+json.dumps(p['sha256'])+'},' for p in pins)
    lines.extend(['};', 'static const struct file_pin runtime_files[] = {'])
    # Recheck the same targets in the parent after its validation child exits.
    runtime = [policy['loader'], policy['shell']]
    runtime.extend(pin for pin in policy['executables'].values() if pin is not None)
    for closure in policy['dependencies'].values():
        if closure is not None:
            runtime.extend(closure.values())
    lines.extend('    {'+json.dumps(path)+', '+json.dumps(dig)+'},'
                 for path, dig in sorted({(p['path'], p['sha256']) for p in runtime}))
    lines.extend(['};', 'static const struct file_pin payload[] = {'])
    manifest_path = Path(policy['cwd'])/'provenance/manifest.json'
    raw = read_small(manifest_path)
    require(sha256(raw) == policy['manifest_sha256'], 'BOUNDARY_BUNDLE')
    manifest = loads(raw)
    files = dict(manifest['payload_files'])
    files['provenance/manifest.json'] = {'sha256':policy['manifest_sha256']}
    for relative, meta in sorted(files.items()):
        # Only reviewed bundle paths may become C literals or later file operands.
        require(re.fullmatch(r'[A-Za-z0-9_./-]+', relative) and not Path(relative).is_absolute()
                and '..' not in Path(relative).parts and re.fullmatch('[0-9a-f]{64}', meta['sha256']),
                'BOUNDARY_BUNDLE')
        lines.append('    {'+json.dumps(relative)+', '+json.dumps(meta['sha256'])+'},')
    return '\n'.join(lines + ['};'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy', required=True)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    print(header(read_handoff_policy(args.policy, args.sha256), args.sha256))
