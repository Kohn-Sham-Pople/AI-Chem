import sqlite3
from contextlib import closing

import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.queue.simulation.lab import Lab
from queue_support import batch, edge, node, profile


def test_durable_registry_and_rollback():
    lab = Lab.create(profile())
    a, b = node('a'), node('b')
    plan = batch(a, b, edges=[edge(a, b)])
    assert lab.register([plan]) == 'REGISTERED'
    assert Lab(lab.root).register([plan]) == 'EXISTING'
    assert lab.batches() == [plan]

    def fail(_):
        raise OSError('storage failure')

    with pytest.raises(OSError):
        lab.register([batch(node('extra'), bid='more')], fail)
    lab.guard()
    assert lab.batches() == [plan]
    with closing(lab.connect()) as db:
        assert db.execute('SELECT count(*) FROM nodes').fetchone()[0] == 2
        assert db.execute('SELECT count(*) FROM edges').fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO edges VALUES('a','unknown','{}')")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute('INSERT INTO nodes SELECT * FROM nodes')
    with pytest.raises(InputError, match='IDENTITY_CONFLICT'):
        lab.register([batch(node('renamed', stage='a'), bid='other')])


@pytest.mark.parametrize('damage', ['epoch', 'schema', 'missing', 'corruption', 'restore', 'wrong_profile'])
def test_reject_untrusted_store(damage):
    lab = Lab.create(profile())
    original = lab.path.read_bytes()
    lab.register([batch(node('a'))])
    if damage == 'corruption':
        lab.path.write_bytes(b'damaged')
    elif damage == 'missing':
        lab.path.unlink()
    elif damage == 'restore':
        lab.path.write_bytes(original)
    else:
        with closing(lab.connect()) as db, db:
            db.execute(dict(epoch="UPDATE submission_schema_meta SET cluster_epoch='older'",
                            wrong_profile="UPDATE submission_profiles SET sha256='other'",
                            schema='PRAGMA user_version=2')[damage])
    with pytest.raises((InputError, sqlite3.DatabaseError)):
        Lab(lab.root).register([batch(node('b'), bid='second')])


def test_no_arbitrary_path(tmp_path):
    with pytest.raises(InputError, match='NOT_SIMULATION_ROOT'):
        Lab(tmp_path)
    assert not list(tmp_path.iterdir())
