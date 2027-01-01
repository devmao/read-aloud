"""Tests for the read-aloud CLI without audio and without the model: --read, stop, --save, -l.

run: python3 -I -B tests/test_read_aloud.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'bin' / 'read-aloud'

# stand-ins for the heavy imports of the script, so that --read reaches the worker
STUBS = {
    'langdetect.py': """
class DetectorFactory: pass
def detect_langs(text): return [type('Lang', (), {'lang': 'en'})]
""",
    'mlx/__init__.py': '',
    'mlx/core.py': 'def set_cache_limit(size): pass',
    'numpy.py': '',
    # closing the stream is slow, and records whether the reading was still in the PIDFILE
    'sounddevice.py': """
import os, time
from pathlib import Path
class OutputStream:
    def __init__(self, **kwargs): pass
    def __enter__(self): return self
    def __exit__(self, *exc):
        time.sleep(0.5)
        home = Path(os.environ['READ_ALOUD_HOME'])
        (home / 'closed').write_text(str((home / 'worker.pid').exists()))
""",
    'mlx_audio/__init__.py': '',
    'mlx_audio/tts/__init__.py': '',
    # LOAD_ERROR makes the load fail; otherwise the synthesis fails
    'mlx_audio/tts/utils.py': """
import builtins, os
class Model:
    sample_rate = 24000
    def generate(self, *args, **kwargs): raise RuntimeError('synthesis failed')
def load_model(name):
    if 'LOAD_ERROR' in os.environ:
        raise getattr(builtins, os.environ['LOAD_ERROR'])('load failed')
    return Model()
""",
}


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.pidfile = self.dir / 'worker.pid'
        self.env = {**os.environ, 'READ_ALOUD_HOME': str(self.dir), 'CLAUDE_CODE_SESSION_ID': 's1'}
        self.env.pop('READ_ALOUD_NO_SAVE', None)

    def run_cli(self, *args, stdin=''):
        """Run the script; return (exit code, stdout)."""
        p = subprocess.run([sys.executable, '-B', str(SCRIPT), *args], input=stdin, env=self.env,
                           capture_output=True, text=True, encoding='utf-8', timeout=30)
        return p.returncode, p.stdout

    def start(self, *command):
        """A process in its own group, written in the PIDFILE as the current reading."""
        p = subprocess.Popen(command, start_new_session=True)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.pidfile.write_text(str(p.pid))
        return p

    def fake_reading(self, flag):
        fake = self.dir / 'read-aloud'
        fake.write_text('import time\ntime.sleep(30)\n')
        return self.start(sys.executable, str(fake), flag)


class Read(Case):
    def test_nothing_to_read_leaves_the_other_reading_alive(self):
        reading = self.fake_reading('--read')
        for text in ('', '  \n', '```sh\nls -l\n```\n'):
            self.assertEqual(self.run_cli('--read', stdin=text), (3, ''), repr(text))
        self.assertIsNone(reading.poll())
        self.assertEqual(self.pidfile.read_text(), str(reading.pid))


class Worker(Case):
    def setUp(self):
        super().setUp()
        for name, code in STUBS.items():
            path = self.dir / 'stubs' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(code)
        self.env['PYTHONPATH'] = str(self.dir / 'stubs')

    def read(self):
        """--read on the stubs; return (exit code, last line of worker.log)."""
        code, _ = self.run_cli('--read', stdin='Hello.')
        return code, (self.dir / 'worker.log').read_text().splitlines()[-1]

    def test_synthesis_error_waits_for_the_player(self):
        code, line = self.read()
        self.assertEqual(code, 5)
        self.assertIn('RuntimeError: synthesis failed', line)
        self.assertEqual((self.dir / 'closed').read_text(), 'True')
        self.assertFalse(self.pidfile.exists())

    def test_only_a_missing_file_means_missing_model(self):
        for error, expected, logged in (('FileNotFoundError', 4, 'ModelMissing'), ('ValueError', 5, 'ValueError')):
            self.env['LOAD_ERROR'] = error
            code, line = self.read()
            self.assertEqual(code, expected, error)
            self.assertIn(f' {logged}: ', line)


    def test_numbers_are_not_translated(self):
        data = json.dumps({'session_id': 's1', 'last_assistant_message': '15:53'})
        self.run_cli('--save', stdin=data)
        code, out = self.run_cli('it')
        self.run_cli('stop')
        self.assertEqual((code, out.splitlines()[0]), (0, '▶ #1 (it, voice if_sara): 15:53'))


class Stop(Case):
    def test_kills_a_reading(self):
        for flag in ('--read', '--worker'):
            reading = self.fake_reading(flag)
            self.assertEqual(self.run_cli('stop'), (0, '■ stopped\n'), flag)
            self.assertEqual(reading.wait(timeout=5), -9, flag)
            self.assertFalse(self.pidfile.exists())

    def test_spares_a_foreign_process(self):
        other = self.start('sleep', '30')
        self.assertEqual(self.run_cli('stop'), (0, 'nothing to stop\n'))
        with self.assertRaises(subprocess.TimeoutExpired):
            other.wait(timeout=0.5)
        self.assertFalse(self.pidfile.exists())

    def test_without_reading(self):
        self.assertEqual(self.run_cli('stop'), (0, 'nothing to stop\n'))


class History(Case):
    def test_save_then_list(self):
        for text in ('First message.', '**Second** message.'):
            data = json.dumps({'session_id': 's1', 'last_assistant_message': text})
            self.assertEqual(self.run_cli('--save', stdin=data), (0, ''))
        self.assertEqual(self.run_cli('-l'), (0, ' 1. Second message.\n 2. First message.\n'))

    def test_old_sessions_go_and_home_is_private(self):
        home = self.dir / 'home'
        self.env['READ_ALOUD_HOME'] = str(home)
        for name, days in (('old', 31), ('recent', 29)):
            folder = home / 'history' / name
            self.run_cli('--save', stdin=json.dumps({'session_id': name, 'last_assistant_message': 'Hi.'}))
            then = time.time() - days * 86400
            os.utime(folder, (then, then))
        self.run_cli('--save', stdin=json.dumps({'session_id': 's1', 'last_assistant_message': 'Hi.'}))
        self.assertEqual(sorted(p.name for p in (home / 'history').iterdir()), ['recent', 's1'])
        self.assertEqual(home.stat().st_mode & 0o777, 0o700)


if __name__ == '__main__':
    unittest.main()
