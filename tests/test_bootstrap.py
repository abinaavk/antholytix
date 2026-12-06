"""Administrator bootstrap checks using a disposable database and subprocesses."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
IMPORT = "from unittest.mock import patch\nwith patch('dotenv.load_dotenv'):\n import app as host\n"


class BootstrapTests(unittest.TestCase):
    def run_app(self, directory, extra, script=''):
        env = dict(os.environ)
        for key in ['SECRET_KEY', 'ADMIN_PASSWORD']:
            env.pop(key, None)
        env.update(PYTHONPATH=str(ROOT), DATABASE_URL='sqlite:///' + str(Path(directory) / 'test.db'))
        env.update(extra)
        return subprocess.run([sys.executable, '-c', IMPORT + script], cwd=directory,
                              env=env, capture_output=True, text=True, timeout=30)

    def test_missing_signing_key_and_first_admin_password_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            for key in [None, '']:
                env = {} if key is None else {'SECRET_KEY': key}
                result = self.run_app(tmp, env)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Set a private SECRET_KEY', result.stderr)
            for password in [None, '']:
                env = {'SECRET_KEY': 'isolated-test-signing-key'}
                if password is not None:
                    env['ADMIN_PASSWORD'] = password
                result = self.run_app(tmp, env)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Set a private ADMIN_PASSWORD', result.stderr)

    def test_existing_password_and_disabled_status_survive_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {'SECRET_KEY': 'isolated-test-signing-key', 'ADMIN_PASSWORD': 'private-bootstrap-test'}
            result = self.run_app(tmp, env, '''
with host.app.app_context():
 user = host.User.query.filter_by(email='admin').one()
 assert host.bcrypt.checkpw(b'private-bootstrap-test', user.password_hash.encode())
 user.password_hash = host.bcrypt.hashpw(b'changed-test-password', host.bcrypt.gensalt()).decode()
 user.is_active = False
 host.db.session.commit()
''')
            self.assertEqual(result.returncode, 0, result.stderr)
            for password in [None, '', 'different-bootstrap-test']:
                env.pop('ADMIN_PASSWORD', None)
                if password is not None:
                    env['ADMIN_PASSWORD'] = password
                result = self.run_app(tmp, env, '''
with host.app.app_context():
 user = host.User.query.filter_by(email='admin').one()
 assert host.bcrypt.checkpw(b'changed-test-password', user.password_hash.encode())
 assert not user.is_active
''')
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
