"""Tests for the read-aloud CLI without audio and without the model: --read, stop, --save, -l.

run: python3 -I -B tests/test_read_aloud.py
"""
import importlib.machinery
import importlib.util
import json
import os
import re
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
    'wordfreq.py': "def zipf_frequency(word, lang): return {'done': {'en': 5.5, 'it': 3.3}, 'fatto': {'en': 2, 'it': 6}, 'ok': {'en': 5.1, 'it': 5.2}}.get(word, {}).get(lang, 0)",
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

    def run_cli(self, *args, stdin='', script=SCRIPT):
        """Run the script; return (exit code, stdout)."""
        p = subprocess.run([sys.executable, '-B', str(script), *args], input=stdin, env=self.env,
                           capture_output=True, text=True, encoding='utf-8', timeout=30)
        return p.returncode, p.stdout

    def save(self, text, session='s1'):
        self.run_cli('--save', stdin=json.dumps({'session_id': session, 'last_assistant_message': text}))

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


    def test_command_with_nothing_to_read_leaves_the_other_reading_alive(self):
        reading = self.fake_reading('--read')
        self.save('```sh\nls -l\n```')
        self.assertEqual(self.run_cli(), (0, 'Nothing to read: code, links and IDs are skipped.\n'))
        self.assertIsNone(reading.poll())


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

    def test_language_of_short_replies(self):
        for text, lang in (('Done.', 'en'), ('OK', 'en'), ('Fatto.', 'it')):
            self.save(text)
            self.assertIn(f'({lang}, voice', self.run_cli()[1], text)
            self.run_cli('stop')

    def test_stop_works_through_a_symlink_with_another_name(self):
        # a slow load keeps the worker alive until stop
        (self.dir / 'stubs/mlx/core.py').write_text('import time; time.sleep(30)')
        link = self.dir / 'leggi'
        link.symlink_to(SCRIPT)
        self.save('Done.')
        self.assertEqual(self.run_cli(script=link)[0], 0)
        self.assertEqual(self.run_cli('stop', script=link), (0, '■ stopped\n'))
        self.assertEqual([p.name for p in self.dir.glob('job-*')], [])

    def test_numbers_are_not_translated(self):
        self.save('15:53')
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

    def test_another_session_stays_private(self):
        self.save('Private.', session='other')
        for args in ((), ('-l',)):
            self.assertIn('No saved replies for this session', self.run_cli(*args)[1])
        del self.env['CLAUDE_CODE_SESSION_ID']  # outside Claude Code: the newest session
        self.assertEqual(self.run_cli('-l'), (0, ' 1. Private.\n'))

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


class Text(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        loader = importlib.machinery.SourceFileLoader('read_aloud', str(SCRIPT))
        cls.m = importlib.util.module_from_spec(importlib.util.spec_from_loader('read_aloud', loader))
        loader.exec_module(cls.m)

    def test_clean(self):
        for md, spoken in (
            ('Due 31/12/2026 at noon.', 'Due 31/12/2026 at noon.'),
            ('yes/no/maybe', 'yes no maybe'),
            ('from v1.5/v1.6', 'from v1.5/v1.6'),
            ('Costs 1500000 euro, job 1767294123456.', 'Costs 1500000 euro, job.'),
            ('2*3 = 6, 2 * 3, 10~20, HEAD~1', '2 × 3 = 6, 2 × 3, 10 20, HEAD 1'),
            ('**Two** open **PR**s, ~~old~~ *new*', 'Two open PRs, old new'),
            ('Open `src/app/button` and src/app/page.tsx in ~/Code/web.', 'Open button and page.tsx in web.'),
        ):
            self.assertEqual(self.m.clean(md), spoken, md)

    def test_each_line_ends_with_a_pause(self):
        text = self.m.clean('# Title\n- first\n- second:\n- third,\n\nEnd')
        self.assertEqual(self.m.chunks(text), ['Title. first. second: third. End'])

    def test_italian_numbers(self):
        for text, spoken in (('1.500.000 euro.', '1500000 euro.'), ('Costa 1.500.', 'Costa 1500.'),
                             ('1.500,5', '1500 virgola 5'), ('2 × 3', '2 per 3'), ('2.1.287', '2 1 287'), ('0.125', '0 125'),
                             ('192.168.1.100', '192 168 1 100'), ('13.11.2026', '13 11 2026')):
            out = text
            for pattern, new in self.m.GLUED:
                out = re.sub(pattern, new, out)
            self.assertEqual(out, spoken, text)

    def test_long_sentences_are_split_not_cut(self):
        words = [f'palabra{i}' for i in range(120)]
        pieces = self.m.espeak_phonemes(lambda text: (text, None))(', '.join(words))
        self.assertTrue(all(len(p) <= 510 for p in pieces))
        self.assertEqual(re.findall(r'\w+', ' '.join(pieces)), words)


if __name__ == '__main__':
    unittest.main()
