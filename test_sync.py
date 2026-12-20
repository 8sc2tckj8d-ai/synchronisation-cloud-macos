"""Tests isolés, sans toucher à la configuration de la session."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class TestSync(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.a, self.b, self.data = [base / n for n in ('A ', 'B', 'data')]
        for root in (self.a, self.b):
            root.mkdir()
            (root / '.cloud-sync-root').touch()
        self.config = base / 'config.json'
        self.config.write_text(json.dumps(dict(source=str(self.a), destination=str(self.b),
                                               data_directory=str(self.data))))
        self.left = self.a / 'épreuve.txt'
        self.right = self.b / 'épreuve.txt'

    def sync(self, *args, code=0):
        proc = subprocess.run([sys.executable, '-I', str(Path(__file__).with_name('sync.py')),
                               str(self.config), *args], capture_output=True, text=True)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)

    def test_roundtrip(self):
        self.left.write_text('a')
        self.sync('--check')
        self.assertFalse(self.right.exists())
        self.sync()
        self.assertEqual(self.right.read_text(), 'a')
        self.right.write_text('b')
        self.sync()
        self.assertEqual(self.left.read_text(), 'b')
        self.left.unlink()
        self.sync()
        self.assertFalse(self.right.exists())
        self.right.write_text('c')
        self.sync()
        self.assertEqual(self.left.read_text(), 'c')
        self.left.write_text('d')
        self.sync()
        self.assertEqual(self.right.read_text(), 'd')
        self.right.unlink()
        self.sync()
        self.assertFalse(self.left.exists())
        self.assertEqual(sorted(p.read_text() for p in (self.data / 'backups').rglob('*') if p.is_file()),
                         list('abcd'))

    def test_conflicts(self):
        self.left.write_text('base')
        self.sync()
        self.left.write_text('gauche')
        self.right.write_text('droite')
        self.sync(code=1)
        self.sync(code=1)
        self.assertEqual((self.left.read_text(), self.right.read_text()), ('gauche', 'droite'))
        self.right.unlink()
        self.sync(code=1)
        self.assertEqual(self.left.read_text(), 'gauche')
        self.assertFalse(self.right.exists())

    def test_fail_closed(self):
        self.left.write_text('test')
        (self.a / 'second').touch()
        self.sync()
        before = (self.data / 'state.json').read_bytes()
        self.right.unlink()
        marker = self.b / '.cloud-sync-root'
        marker.unlink()
        self.sync(code=2)
        marker.touch()
        (self.b / 'second').unlink()
        self.sync(code=2)
        self.assertTrue(self.left.exists())
        self.assertEqual((self.data / 'state.json').read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
