"""Check captured qconf -srqs and -sql stdout for the effective HPC user."""
import argparse
import json
import os
import pwd

from ai_chem_input.errors import InputError
from ai_chem_input.paths import read_small
from ai_chem_input.provenance import sha256
from ai_chem_input.submission.evidence import check_non_ar_rule


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rule-listing', required=True, help='absolute path to the complete enabled set')
    parser.add_argument('--queue-listing', required=True, help='absolute path to unfiltered qconf -sql stdout')
    args = parser.parse_args()
    try:
        owner = pwd.getpwuid(os.geteuid()).pw_name
        rules = read_small(args.rule_listing)
        queues = read_small(args.queue_listing)
        check_non_ar_rule(rules, owner, queues, submission_queue='all.q')
    except (InputError, OSError, KeyError) as error:
        print(json.dumps(dict(rqs_coverage='FAIL', issue_code=getattr(error, 'code', 'CAPTURE_UNAVAILABLE'))))
        return 4
    print(json.dumps(dict(rqs_coverage='PASS', non_ar_running_slot_cap=320,
                          rule_listing_sha256=sha256(rules), queue_listing_sha256=sha256(queues))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
