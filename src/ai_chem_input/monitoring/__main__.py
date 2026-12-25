"""Offline by default. Only capture --field can instantiate the read-only client."""
import argparse
from pathlib import Path

from ..config import loads
from ..errors import InputError, require
from ..paths import read_small
from ..provenance import canonical
from . import replay
from .identity import fingerprint


def read(path, mib=32):
    raw = read_small(Path(path).absolute(), mib * 1024 * 1024)
    data = loads(raw)
    if len(raw) > 32 * 1024 * 1024:
        require(isinstance(data, dict) and data.get('source') in ('field_sge','synthetic_capture'),
                'SOURCE_LIMIT')
    return data


def run(args):
    if args.operation == 'check':
        from .field import check
        p = check(Path(args.config).absolute())['profile']
        return dict(profile_sha256=fingerprint(p), status='READ_ONLY_PROFILE_VERIFIED',
                    max_queries=p['max_queries'], live_dispatch_allowed=False), 0
    if args.operation == 'capture':
        from .field import collect
        report = collect(Path(args.config).absolute(), Path(args.out).absolute(), args.job_id,
                         read(args.ledger) if args.ledger else None,
                         read(args.policy, 1) if args.policy else None, args.metadata_run)
    else:
        case = read(args.case, 128)
        if args.operation == 'replay' and isinstance(case, dict) and case.get('source') not in (
                'field_sge','synthetic_capture'):
            return replay(case), 0
        from .assessment import evaluate, compare
        if args.operation == 'compare':
            report = compare(case, read(args.report))
        elif args.operation == 'inspect':
            from ..queue import preview
            from ..queue.observed import observation_case
            full = evaluate(case)
            report = dict(observation_id=full['observation_id'], quality=full['quality'],
                          anomalies=full['anomalies'], queue=preview(observation_case(case)),
                          exit_code=full['exit_code'], live_dispatch_allowed=False)
        else:
            report = evaluate(case)
    return report, report['exit_code']


def main(argv=None):
    parser = argparse.ArgumentParser(description='Read-only monitoring', allow_abbrev=False)
    modes = parser.add_subparsers(dest='operation', required=True)
    for name in ('check','capture','replay','compare','inspect'):
        command = modes.add_parser(name, allow_abbrev=False)
        if name in ('check','capture'):
            command.add_argument('--config',required=True)
        else:
            command.add_argument('--case',required=True)
        if name == 'capture':
            command.add_argument('--field',action='store_true',required=True)
            command.add_argument('--out',required=True)
            command.add_argument('--job-id',action='append',default=[])
            command.add_argument('--ledger')
            command.add_argument('--policy')
            command.add_argument('--metadata-run')
        if name == 'compare':
            command.add_argument('--report',required=True)
    args = parser.parse_args(argv)
    try:
        result, rc = run(args)
        print(canonical(result).decode())
        return rc
    except (InputError, OSError, ValueError, RecursionError, TypeError, KeyError,
            AttributeError, IndexError, OverflowError) as exc:
        print(canonical(dict(error=getattr(exc, 'code', 'INVALID_CASE'))).decode())
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
