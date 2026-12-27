"""No arbitrary tool, input, clock, account, path or service selection."""
import json
from pathlib import Path
import sys


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    disk = args[-1:] == ['--audit']
    if disk:
        args.pop()
    if len(args) != 3 or args[1] != '--scenario' or args[0] not in ('demo', 'scripted'):
        print('{"reason":"SCHEMA","status":"INVALID"}')
        return 2
    try:
        from .audit import Audit
        if args[0] == 'scripted':
            from .scripted import demo, SCENARIOS as choices
        else:
            from .report import demo
            choices = ('missing-ledger', 'accounting-only', 'draft-two-spins')
        if args[2] not in choices:
            print('{"reason":"SCHEMA","status":"INVALID"}')
            return 2
        audit = Audit(Path.cwd() / 'ei-audit' if disk else None)
        try:
            report = demo(args[2], audit)
        finally:
            audit.close()
        print(json.dumps(report, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False))
        return {'INVALID': 2, 'DENIED': 3, 'UNAVAILABLE': 4, 'REVIEW_REQUIRED': 4}.get(report.get('status'), 0)
    except Exception:
        print('{"reason":"INTERNAL_ERROR","status":"UNAVAILABLE"}')
        return 4


if __name__ == '__main__':
    raise SystemExit(main())
