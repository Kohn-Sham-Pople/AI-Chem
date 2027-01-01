"""Offline-only Sol rule. There is no adoption, grant or sender for this release."""
from pathlib import Path

from ai_chem_agent import check
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s312_policy as prior

PARENT = 'ae7556a27545e16e9c34273023c975896ebc9f37'
TREE = 'c754e8259e57d36b28cc6a0cc1ac45f9ec907d9e'
ROOT = 'AI-Chem-B4-B3-13'
BASE = Path(__file__).resolve().parents[2]/'docs/phase_2/ei_c2_b4_b313_policy'
PIN = '3da0156ab4c4af0d295291c31a6fe713e6eae147b32244236b4aa1b5847d9c26'
TEXT = 'f6d4c04f732c67160cf9bfcfa2b88e246183e593b6585a919af9a0e156c5ca6d'
RULE = 'U2-SOL-4'


def specification():
    old = prior.policy()
    return dict(id='EI-S3-SOL-B3.13-v1',parent=PARENT,parent_tree=TREE,
                parent_policy=prior.PIN,parent_text=prior.TEXT,original_rule=prior.RULE,
                rule=RULE,request=old['request'],model=prior.SOL,seq=1,
                equivalent=old['equivalent']+['tools[0].output_schema=null if unrequested'],
                scope='OFFLINE_ONLY',default='STRICT',active=False,retry=False,
                prior_settled_nusd=6682000,prior_unresolved_nusd=104960000,
                new_unresolved_nusd=20480000,reference_only_nusd=1272000,
                provider_bound='UNVERIFIED',operational_budget=0,authorization=False,
                ranking='HOLD',s4='HOLD',live_dispatch='HOLD')


def policy():
    raw,text = (BASE.with_suffix(ext).read_bytes() for ext in ('.json','.md'))
    check(sha256(raw)==PIN and sha256(text)==TEXT and text.count(b'~~~json\n'+raw+b'~~~')==1,
          'SOL_RULE_CHANGED')
    rule = loads(raw)
    check(canonical(rule)==canonical(specification()),'SOL_RULE_SCOPE')
    return rule
