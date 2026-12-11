import json
import tempfile
import unittest
from pathlib import Path

from reproduce import stress
from sandbox import Sandbox, parse


class GateTests(unittest.TestCase):
    def test_predeclared_stress_outcomes(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(len(stress(Path(folder))), 11)

    def test_account_binding_does_not_change_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / 'gate.sqlite'
            registry = {'AC-1': 'Fictional Co'}
            box = Sandbox(db_path, registry)
            values = dict(company='Fikshun Co', seats=45, budget_eur=None, commitment_date=None,
                          commitment='hold demo')
            raw = json.dumps(values)
            self.assertEqual(box.process('demo', raw, ['AC-1'])[0], 'written')
            box.close()
            box = Sandbox(db_path, registry)
            self.assertEqual(box.process('demo', raw, ['AC-1'])[0], 'duplicate')
            self.assertEqual(box.read_write('demo'),
                             dict(account_id='AC-1', seats=45, budget_eur=None, commitment_date=None,
                                  commitment='hold demo'))
            box.close()

    def test_duplicate_keys_cannot_override_a_value(self):
        self.assertEqual(parse('{"seats":44,"seats":45}'), (None, 'malformed JSON'))

    def test_sqlite_integer_overflow_is_rejected(self):
        payload = dict(company=None, seats=2**63, budget_eur=None, commitment_date=None, commitment=None)
        self.assertEqual(parse(json.dumps(payload)), (None, 'invalid seats'))


if __name__ == '__main__':
    unittest.main()
