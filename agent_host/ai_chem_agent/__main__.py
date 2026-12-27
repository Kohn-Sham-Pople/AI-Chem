"""CLI for a private, local fixture campaign only. No user prompts or live options."""
import json
from pathlib import Path
import sys

from ai_chem_input.config import loads
from ai_chem_input.early_integration import scripted, contracts
from ai_chem_input.early_integration.audit import Audit
from ai_chem_input.provenance import sha256
from . import Stop
from .adapter import Conversation, envelope, normalize
from .campaign import Campaign, SET, TEST_CAPS, corpus
from .fixtures import Fixture
from .ledger import Ledger
from .metrics import aggregate, export
from .readiness import gates
from .profiles import MODELS, arithmetic, PIN, POLICY, Usage, registry, scenarios


def command(action):
    if action == 'readiness':
        return dict(api_synthetic='DISABLED', live_dispatch='HOLD', approved=False,
                    gates=gates(), verified_live_bound='UNVERIFIED',
                    server_compatibility='NOT_RUN', model_eval='NOT_RUN', operational_budget_nusd=0)
    if action == 'models':
        return dict(models=MODELS, effort='medium', service_tier='default',
                    verified_capabilities=False, enabled=False)
    if action == "profiles":
        return dict(profiles=registry())
    if action == 'cost':
        return dict(short_fixture_usd=arithmetic(), forecast_usd=scenarios())
    if action not in ('validate','preview','fixture','init','ledger','plan','status','resume','dry-run','summary','export'):
        raise Stop('API_DISABLED')
    rows = corpus()
    if action == 'validate':
        return dict(contract=contracts.PIN, corpus=SET, price_digest=PIN, policy=POLICY)
    if action in ('preview','fixture'):
        model = MODELS[0]
        conv = Conversation(scripted.session('all',Audit()), model, rows[0]['case_id'])
        try:
            payload = conv.build()
            if action == 'preview':
                # No raw questions, headers or opaque state in CLI output.
                wire = loads(payload)
                return dict(model=model, bytes=len(payload), digest=sha256(payload),
                            tools=[t['name'] for t in wire['tools']], store=wire['store'],
                            parallel_tool_calls=wire['parallel_tool_calls'], format=wire['text']['format'])
            data = envelope(Fixture('yesterday').send(payload,30,lambda:False),model)
            Usage.parse(data['usage'])
            return dict(validated=normalize(data)['type'])
        finally:
            conv.close()
    root = Path.cwd()/'ei-c2a-private'
    if action == 'init':
        Ledger.create(root,TEST_CAPS)
        return dict(initialized=True)
    db = Ledger(root,TEST_CAPS)
    if action == 'ledger':
        return dict(exposure_nusd=db.exposure(), nusd={key:db.totals(key) for key in ('state','model','campaign','day','question')})
    campaign = Campaign(db,create=action=='plan')
    if action in ('plan','status'):
        return campaign.status()
    if action in ('dry-run','resume'):
        status = campaign.resume()
        results = campaign.results()
        return dict(status, fixture_checks=sum(r['correctness'] is True for r in results),
                    virtual_requests=sum(r['model_request_count'] for r in results), model_eval='NOT_RUN')
    if action == 'export':
        export(campaign.results(),root)
        return dict(files=['fixture-report.json','fixture-report.csv'])
    data = aggregate(campaign.results())
    del data['paired_fixtures']
    return data


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    try:
        if len(args)!=1:
            raise Stop('INVALID')
        result = command(args[0])
        code = 4 if 'fixture_checks' in result and result['fixture_checks']!=384 else 0
    except Stop as exc:
        result,code = dict(block='API_DISABLED' if str(exc)=='API_DISABLED' else 'VALIDATION'), 2
    except Exception:
        result,code = dict(block='UNAVAILABLE'), 4
    print(json.dumps(dict(result, offline=True, actual_api_requests=0), ensure_ascii=True,
                     separators=(',',':'), allow_nan=False))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
