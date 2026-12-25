import argparse
from pathlib import Path

from ..config import identifier, loads
from ..errors import InputError, require
from ..paths import read_small
from ..provenance import canonical
from .preview import preview


def main(argv=None):
    parser = argparse.ArgumentParser(description='Synthetic queue preview or isolated mock simulation')
    parser.add_argument('operation', choices=['preview', 'simulate'])
    parser.add_argument('--case', required=True)
    args = parser.parse_args(argv)
    try:
        path = Path(args.case).absolute()
        case = loads(read_small(path, 32 * 1024 * 1024))
        if args.operation == 'simulate':
            from .simulation.demo import simulate
            from .preview import INVALID
            import sqlite3
            try:
                result = simulate(case)
            except INVALID + (sqlite3.Error,) as exc:
                raise InputError(getattr(exc, 'code', 'INVALID_SIMULATION')) from None
            print(canonical(result).decode())
            return 2 if 'HOLD_FOR_REVIEW' in result['cycles'][-1]['recovery_action'] else 0
        require(isinstance(case, dict) and case.get('source') == 'synthetic_queue', 'QUEUE_SCHEMA')
        files = {}
        refs = case.get('artifact_refs', [])
        require(isinstance(refs, list) and len(refs) <= 128, 'ARTIFACT_REFS')
        for ref in sorted(set(identifier(r) for r in refs)):
            try:
                files[ref] = read_small(path.parent / 'synthetic-artifacts' / (ref+'.fixture'), 65536)
            except (InputError, OSError):
                # Absence or unsafe paths block only consumers of the required file.
                continue
        result = preview(case, files)
    except (InputError, OSError, ValueError, RecursionError) as exc:
        print(canonical(dict(error=getattr(exc, 'code', 'INVALID_CASE'), live_dispatch_allowed=False)).decode())
        return 2
    print(canonical(result).decode())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
