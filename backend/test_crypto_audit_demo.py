"""Exercise the terminal demonstration and its machine-readable evidence."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class CryptoAuditDemoTests(unittest.TestCase):
    def test_six_scenarios_and_report_are_reproducible_without_real_keys(self):
        script = Path(__file__).with_name('demo_crypto_audit.py')
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'audit.json'
            command = [sys.executable, str(script), '--output', str(output),
                       '--iterations', '10', '--repeats', '1']
            env = dict(os.environ, CONEXIA_DATA_ENCRYPTION='required',
                       CONEXIA_DATA_KEYS='invalid-real-env-must-be-ignored')
            result = subprocess.run(command, capture_output=True, encoding='utf-8',
                                    env=env, timeout=90)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads(output.read_text(encoding='utf-8'))
            self.assertEqual(report['status'], 'PASS')
            scenarios = report['scenarios']
            self.assertEqual([item['id'] for item in scenarios], list(range(1, 7)))
            self.assertTrue(all(item['status'] == 'PASS' for item in scenarios))
            self.assertEqual(scenarios[1]['evidence']['unauthorized_decrypt_calls'], 0)
            self.assertEqual(scenarios[2]['evidence']['api_http'], 503)
            self.assertEqual(scenarios[3]['evidence']['api_http'], 503)
            self.assertEqual(scenarios[4]['evidence']['migrated_message_key_version'], 'v2')
            self.assertEqual(scenarios[5]['evidence']['summary']['plain']['write']['samples'], 10)
            self.assertIn(hashlib.sha256(output.read_bytes()).hexdigest(), result.stdout)
            self.assertNotIn('accessToken', output.read_text(encoding='utf-8'))
            original = output.read_bytes()
            duplicate = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=10)
            self.assertNotEqual(duplicate.returncode, 0)
            self.assertEqual(output.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
