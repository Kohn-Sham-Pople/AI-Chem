"""Compare retained OGE job environments offline. This diagnostic never approves execution."""
import argparse
import json
import re

from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import read_small
from ai_chem_input.provenance import sha256
from ai_chem_input.submission.sge import job_path_value


def job_environment(raw, job_id):
    # Read only the named fields. Other values may contain newlines or '='.
    keys = (b'JOB_ID', b'QUEUE', b'SGE_TASK_ID', b'PATH', b'TMPDIR')
    require(raw.endswith(b'\0'), 'ENV_CAPTURE_INCOMPLETE')
    env = {}
    for entry in raw[:-1].split(b'\0'):
        key, sep, value = entry.partition(b'=')
        require(key and sep, 'ENV_CAPTURE_INVALID')
        if key in keys:
            require(key not in env, 'ENV_CAPTURE_AMBIGUOUS')
            env[key] = value
    require(re.fullmatch(r'[1-9][0-9]*', job_id) and env.get(b'JOB_ID') == job_id.encode(),
            'CAPTURE_JOB_MISMATCH')
    require(env.get(b'QUEUE') == b'all.q' and env.get(b'SGE_TASK_ID') == b'undefined',
            'CAPTURE_JOB_SCOPE_UNKNOWN')
    require(env.get(b'PATH'), 'CAPTURE_PATH_MISSING')
    return env


def compare(baseline_raw, candidate_raw, baseline_job, candidate_job, baseline_path_sha256):
    require(baseline_job != candidate_job, 'CAPTURE_JOB_ALIAS')
    baseline = job_environment(baseline_raw, baseline_job)[b'PATH']
    candidate = job_environment(candidate_raw, candidate_job)
    require(sha256(baseline) == baseline_path_sha256, 'BASELINE_PATH_PIN_MISMATCH')
    try:
        directories = baseline.decode('ascii').split(':')
    except UnicodeDecodeError:
        raise InputError('JOB_PATH_INVALID') from None
    job_path_value({'job_path': directories})
    require(all(d != '/tmp' and not d.startswith('/tmp/') for d in directories),
            'BASELINE_CONTAINS_SCRATCH')

    # Check the independently recorded variable, then compare the entire byte
    # sequence forward. Never strip an element or use the prefix as a filename.
    tmpdir = candidate.get(b'TMPDIR')
    expected_tmpdir = b'/tmp/' + candidate_job.encode() + b'.1.all.q'
    require(tmpdir == expected_tmpdir, 'JOB_TMPDIR_UNVERIFIED')
    require(candidate[b'PATH'] == tmpdir + b':' + baseline, 'TMPDIR_PATH_MISMATCH')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline-env0', required=True, help='absolute path to a NUL-delimited environment capture')
    parser.add_argument('--candidate-env0', required=True)
    parser.add_argument('--baseline-job', required=True, help='job ID from an independent scheduler record')
    parser.add_argument('--candidate-job', required=True)
    parser.add_argument('--baseline-path-sha256', required=True, help='independently retained baseline PATH digest')
    args = parser.parse_args(argv)
    report = dict(scientific_gate='PENDING', dispatch_allowed=False)
    try:
        baseline = read_small(args.baseline_env0)
        candidate = read_small(args.candidate_env0)
        compare(baseline, candidate, args.baseline_job, args.candidate_job, args.baseline_path_sha256)
    except (InputError, OSError) as error:
        report.update(path_comparison='UNVERIFIED', issue_code=getattr(error, 'code', 'CAPTURE_UNAVAILABLE'))
        code = 4
    else:
        report.update(path_comparison='EXACT_SINGLE_JOB_TMPDIR_PREFIX',
                      baseline_capture_sha256=sha256(baseline), candidate_capture_sha256=sha256(candidate))
        code = 0
    print(json.dumps(report, sort_keys=True))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
