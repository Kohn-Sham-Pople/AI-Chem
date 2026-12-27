"""The workstation adapter is deliberately outside the HPC package."""
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'agent_host'))


@pytest.fixture
def campaign(tmp_path):
    from ai_chem_agent.campaign import Campaign, TEST_CAPS
    from ai_chem_agent.ledger import Ledger
    return Campaign(Ledger.create(tmp_path/'agent', TEST_CAPS), create=True)
