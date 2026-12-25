import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.queue.simulation.lab import Lab, text
from ai_chem_input.queue.simulation.server import Server, command
from ai_chem_input.submission.models import DispatchPermit
from ai_chem_input.submission.sge import command_digest
from queue_support import profile, NOW


@pytest.mark.parametrize('mode,accepted', [('ok', 1), ('lost', 1), ('timeout', 1), ('before_accept', 0),
                                          ('delayed', 1), ('timeout_before_accept', 0)])
def test_mock_counts_without_deduplication(mode, accepted):
    lab = Lab.create(profile())
    mock = Server(lab, create=True)
    row = dict(intent_id='sim', token='a'*32, calculation_key='b'*64, request_digest='c'*64,
               record_json=text(dict(calculation_key='b'*64, bundle_path='/SYNTHETIC/mock')))
    spec = command(row)
    for _ in range(2):
        permit = DispatchPermit('sim', command_digest(spec))
        outcome = mock.dispatch(permit, spec, row, NOW, mode)
        if mode == 'delayed':
            assert outcome.finished_at > outcome.started_at
        with pytest.raises(InputError, match='DISPATCH_PERMIT_USED'):
            mock.dispatch(permit, spec, row, NOW, mode)
    metrics = Server(Lab(lab.root)).metrics()
    assert metrics == dict(mock_submit_calls=2, mock_accepted_jobs=2*accepted, duplicate_submit_calls=1,
                           duplicate_accepted_jobs=accepted, duplicate_active_calculations=accepted)
