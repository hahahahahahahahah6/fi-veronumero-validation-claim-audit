import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from fi_veronumero_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        subjects = ('Finnish Veronumero', 'Finland Veronumero', 'FI Veronumero', 'fi.veronumero',
                    'Finnish individual tax number', 'Finland individual tax number')
        for subject in subjects:
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate Veronumero', 'We check individual tax number'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```\nvalidate Finnish Veronumero\n```\n~~~\ncheck FI Veronumero\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.fi.veronumero\nstdnum.fi.veronumero.validate(x)',
                       'import stdnum.fi.veronumero as c\nc.is_valid(x)',
                       'from stdnum.fi import veronumero as c\nc.validate(x)',
                       'from stdnum.fi.veronumero import validate as v\nv(x)',
                       'validate_fi_veronumero(x)', 'is_valid_finnish_veronumero(x)',
                       'check_finland_veronumero(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('validate_veronumero(x)',
                       'from stdnum.fi.veronumero import validate\nvalidate = other\nvalidate(x)',
                       'from stdnum.fi import veronumero as c\nc = other\nc.validate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.fi.alv', 'stdnum.fi.associationid', 'stdnum.fi.hetu', 'stdnum.fi.ytunnus'):
            for source in (f'import {module}\n{module}.validate(x)',
                           f'import {module} as c\nc.is_valid(x)',
                           f'from {module} import validate as validate_fi_veronumero\nvalidate_fi_veronumero(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Finnish Veronumero.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.fi.veronumero import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'fi_veronumero_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-fi-veronumero-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Finnish Veronumero.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.fi.veronumero import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-fi-veronumero-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check Finnish Veronumero.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'fi_veronumero_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'fi_veronumero_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        import pkgutil
        import stdnum.fi
        from stdnum.fi import veronumero
        self.assertEqual({m.name for m in pkgutil.iter_modules(stdnum.fi.__path__)}, {'alv', 'associationid', 'hetu', 'veronumero', 'ytunnus'})
        for name in ('compact', 'validate', 'is_valid'):
            self.assertTrue(callable(getattr(veronumero, name)))
        for name in ('format', 'checksum', 'calc_check_digit', 'calc_check_digits', 'info', 'split', 'mask', 'get_type'):
            self.assertFalse(hasattr(veronumero, name))

    def test_values(self):
        from stdnum.fi import veronumero
        for value, expected in (('123456789123', '123456789123'), ('  123456789123  ', '123456789123'), ('1234 5678 9123', '123456789123'), ('12 3456789123', '123456789123'), ('000000000000', '000000000000'), ('１２３４５６７８９１２３', '123456789123')):
            with self.subTest(value=value):
                self.assertEqual(veronumero.compact(value), expected)
                self.assertEqual(veronumero.validate(value), expected)
                self.assertTrue(veronumero.is_valid(value))
        for value in ('1234-5678-9123', '1234.5678.9123', '+123456789123', '1234\t56789123', '1234\n56789123'):
            self.assertEqual(veronumero.compact(value), value)

    def test_errors(self):
        from stdnum.fi import veronumero
        from stdnum.exceptions import InvalidFormat, InvalidLength
        cases = ((InvalidFormat, ('', '            ', '12345678912A', '1234-5678-9123', '1234.5678.9123', '+123456789123', '1234\t56789123', '1234\n56789123', '123A', '12345678912345A')),
                 (InvalidLength, ('12345678912', '1234567891234', '12345678912 ', ' 1 2 3 ', '１２３')))
        for error, values in cases:
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        veronumero.validate(value)
                    self.assertFalse(veronumero.is_valid(value))
