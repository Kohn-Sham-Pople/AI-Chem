import argparse
from pathlib import Path

from ..config import loads
from ..errors import InputError
from ..paths import read_small
from ..provenance import canonical
from . import replay


def main(argv=None):
    parser = argparse.ArgumentParser(description='Replay a local monitoring case on stdout')
    parser.add_argument('operation', choices=['replay'])
    parser.add_argument('--case', required=True)
    args = parser.parse_args(argv)
    try:
        case = loads(read_small(Path(args.case).absolute(), 32 * 1024 * 1024))
        result = replay(case)
    except (InputError, OSError, ValueError, RecursionError) as exc:
        print(canonical(dict(error=getattr(exc, 'code', 'INVALID_CASE'))).decode())
        return 2
    print(canonical(result).decode())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
