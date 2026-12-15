#!/usr/bin/env python3
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'restore-cliff-dds.py'
FAKE = '''#!/usr/bin/env python3
import os, pathlib, sys
mode, game = sys.argv[1:3]
names = ['war3.w3mod:terrainart\\\\lordaeronsummer\\\\lords_cliff0.dds', 'war3.w3mod:terrainart\\\\lordaeronsummer\\\\lords_cliff1.dds']
if mode == 'list':
    pathlib.Path(sys.argv[3]).write_text(''.join('128\\t' + n + '\\n' for n in names))
elif mode == 'extract-list':
    for i, n in enumerate(pathlib.Path(sys.argv[3]).read_text().splitlines()):
        if os.environ.get('MOCK_MISSING') and i == 1: continue
        p = pathlib.Path(sys.argv[4]).joinpath(*n.replace(':','/').replace('\\\\','/').split('/'))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes((b'BAD ' if os.environ.get('MOCK_BAD') and i == 1 else b'DDS ') + bytes([i])*124)
else: sys.exit(2)
'''


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.root = root
        self.game = root / 'game'
        self.game.mkdir()
        (self.game / 'Data').mkdir()
        (self.game / '.build.info').write_text('synthetic')
        self.mirror = root / 'mirror'
        self.mirror.mkdir()
        (self.mirror / 'untouched').write_text('original')
        self.extractor = root / 'wc3casc'
        self.extractor.write_text(FAKE)
        self.extractor.chmod(0o700)
        self.target = self.mirror / 'terrainart/lordaeronsummer'

    def run_restore(self, extra_env=None):
        env = os.environ.copy()
        env['HOME'] = str(self.root)
        env.update(extra_env or {})
        return subprocess.run([sys.executable, str(SCRIPT), str(self.game), str(self.mirror), '--extractor', str(self.extractor)], capture_output=True, text=True, env=env)

    def test_add_and_idempotent(self):
        first = self.run_restore()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual((self.target / 'lords_cliff0.dds').read_bytes(), b'DDS ' + bytes(124))
        self.assertEqual((self.target / 'lords_cliff1.dds').read_bytes(), b'DDS ' + bytes([1])*124)
        self.assertEqual((self.mirror / 'untouched').read_text(), 'original')
        second = self.run_restore()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn('added: 0; already identical: 2', second.stdout)

    def test_conflict_does_not_add_any_files(self):
        self.target.mkdir(parents=True)
        (self.target / 'lords_cliff1.dds').write_bytes(b'CUSTOM')
        result = self.run_restore()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.target / 'lords_cliff1.dds').read_bytes(), b'CUSTOM')
        self.assertFalse((self.target / 'lords_cliff0.dds').exists())

    def test_incomplete_extraction_does_not_copy(self):
        result = self.run_restore({'MOCK_MISSING': '1'})
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.target.exists())

    def test_bad_dds_does_not_copy(self):
        result = self.run_restore({'MOCK_BAD': '1'})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('signature', result.stderr)
        self.assertFalse(self.target.exists())

    def test_symlink_directory_is_rejected(self):
        outside = self.mirror.parent / 'outside'
        outside.mkdir()
        (self.mirror / 'terrainart').symlink_to(outside, target_is_directory=True)
        result = self.run_restore()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(outside.iterdir()), [])

    def test_mirror_outside_home_is_rejected(self):
        outside_home = self.root / 'different-home'
        outside_home.mkdir()
        result = self.run_restore({'HOME': str(outside_home)})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('inside HOME', result.stderr)
        self.assertFalse(self.target.exists())

    def test_symlink_in_mirror_ancestor_is_rejected(self):
        alias = self.root / 'alias'
        alias.symlink_to(self.mirror, target_is_directory=True)
        self.mirror = alias
        result = self.run_restore()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.target.exists())

    def test_default_repo_extractor(self):
        project = self.root / 'repo'
        (project / 'scripts').mkdir(parents=True)
        (project / 'third_party').mkdir()
        shutil.copy2(SCRIPT, project / 'scripts' / SCRIPT.name)
        shutil.copy2(SCRIPT.with_name('select-terrain-manifest.py'), project / 'scripts' / 'select-terrain-manifest.py')
        shutil.copy2(self.extractor, project / 'third_party' / 'wc3casc')
        env = dict(os.environ, HOME=str(self.root))
        result = subprocess.run([sys.executable, str(project / 'scripts' / SCRIPT.name),
                                 str(self.game), str(self.mirror)], capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.target / 'lords_cliff0.dds').is_file())


if __name__ == '__main__':
    unittest.main()
