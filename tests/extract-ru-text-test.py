#!/usr/bin/env python3
"""Synthetic extraction checks; no game resources or CascLib required."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parent.parent


class ExtractRuTextTest(unittest.TestCase):
    def test_only_successful_nonempty_files_are_archived(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            home = root / 'home'
            home.mkdir()
            game = root / 'game'
            (game / 'Data').mkdir(parents=True)
            (game / '.build.info').write_text('synthetic')
            manifest = root / 'manifest.txt'
            prefix = 'war3.w3mod:_locales\\enus.w3mod:'
            manifest.write_text('\n'.join(prefix + x for x in [
                'ui\\good.fdf', 'units\\broken.txt', 'ui\\empty.fdf', 'sound\\large.flac'
            ]) + '\n')
            extractor = root / 'mock-extractor'
            extractor.write_text('''#!/usr/bin/env python3
import pathlib, sys
name, dest = sys.argv[3], pathlib.Path(sys.argv[4])
assert '_locales\\\\ruru.w3mod:' in name
if 'good' in name:
    dest.write_text('synthetic')
elif 'broken' in name:
    dest.write_text('partial and invalid')
    print('simulated extraction failure', file=sys.stderr)
    sys.exit(1)
elif 'empty' in name:
    dest.touch()
else:
    raise AssertionError('unexpected name')
''')
            extractor.chmod(0o755)
            output = home / 'ru-text.zip'
            result = subprocess.run(['python3', str(ROOT / 'scripts/extract-ru-text.py'), str(game),
                                     '--manifest', str(manifest), '--extractor', str(extractor),
                                     '--output', str(output)],
                                    env=dict(os.environ, HOME=str(home)), text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            dirs = list(home.glob('wc3-ru-text-*'))
            self.assertEqual(len(dirs), 1)
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            with zipfile.ZipFile(output) as archive:
                self.assertEqual(archive.namelist(), ['ui/good.fdf'])
                self.assertEqual(archive.read('ui/good.fdf'), b'synthetic')
            log = (dirs[0] / 'extract.log').read_text()
            self.assertIn('FAIL units/broken.txt:', log)
            self.assertIn('FAIL ui/empty.fdf:', log)
            self.assertFalse((dirs[0] / 'files/units/broken.txt').exists())
            self.assertFalse((dirs[0] / 'files/ui/empty.fdf').exists())
            self.assertEqual((game / '.build.info').read_text(), 'synthetic')
            saved = output.read_bytes()
            again = subprocess.run(['python3', str(ROOT / 'scripts/extract-ru-text.py'), str(game),
                                    '--manifest', str(manifest), '--extractor', str(extractor),
                                    '--output', str(output)],
                                   env=dict(os.environ, HOME=str(home)), text=True, capture_output=True)
            self.assertNotEqual(again.returncode, 0)
            self.assertEqual(output.read_bytes(), saved)


if __name__ == '__main__':
    unittest.main(verbosity=2)
