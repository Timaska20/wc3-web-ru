#!/usr/bin/env python3
"""Synthetic mirror converter tests: no game files or Rust compiler required."""
import errno
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts/convert-mirror-models.py'
SPEC = importlib.util.spec_from_file_location('wc3mirror', SCRIPT)
MIRROR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIRROR)


class MirrorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='wc3-model-test-')
        self.root = Path(self.tmp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        (self.source / 'b64.index.txt').write_text('')
        self.versions = {}
        for name, version in [('strict', 1800), ('light', 1800), ('deep', 1800), ('already', 1000), ('bad', 777)]:
            path = self.source / (name + '.mdx')
            path.write_bytes(b'MDLXVERS\x04\0\0\0' + version.to_bytes(4, 'little') + name.encode())
            self.versions[name] = path.read_bytes()
        self.converter = self.root / 'mock-converter'
        self.converter.write_text('''#!/usr/bin/env python3
import sys
from pathlib import Path
a=sys.argv[1:]
flag=a.pop(0) if a[0].startswith('--') else 'strict'
source, dest=map(Path,a)
name=source.stem
if name=='strict' or (name=='light' and flag=='--allow-lossy-light') or (name=='deep' and flag=='--lossy'):
    dest.write_bytes(b'MDLXVERS\\x04\\0\\0\\0'+(1000).to_bytes(4,'little')+name.encode())
    print('Dropped at chunks[0].lights[0].shadow_intensity',file=sys.stderr)
    sys.exit(0)
dest.write_bytes(b'partial file on failure')
print('intentional test failure',file=sys.stderr)
sys.exit(1)
''')
        self.converter.chmod(0o755)

    def tearDown(self): self.tmp.cleanup()

    def run_tool(self, target, *options):
        return subprocess.run(['python3', str(SCRIPT), str(self.source), str(target), '--converter', str(self.converter), *options], capture_output=True, text=True)

    def verify_source(self):
        for name, data in self.versions.items():
            self.assertEqual((self.source / (name + '.mdx')).read_bytes(), data)

    def test_modes_preserve_source_and_existing_output(self):
        target = self.root / 'result'
        result = self.run_tool(target)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads((target / MIRROR.REPORT).read_text())
        self.assertEqual(report['counts'], {'strict': 1, 'light': 1, 'lossy': 0, 'already-supported': 1, 'unchanged': 2})
        self.assertIn('WARNING', result.stderr)
        self.assertEqual((target / 'deep.mdx').read_bytes(), self.versions['deep'])
        self.assertEqual(MIRROR.model_version(target / 'strict.mdx'), 1000)
        self.assertNotEqual((target / 'strict.mdx').stat().st_ino, (self.source / 'strict.mdx').stat().st_ino)
        self.assertNotEqual((target / 'already.mdx').stat().st_ino, (self.source / 'already.mdx').stat().st_ino)
        (target / 'already.mdx').write_bytes(b'edited independently')
        self.verify_source()
        existing_before = hashlib.sha256((target / 'strict.mdx').read_bytes()).digest()
        self.assertNotEqual(self.run_tool(target).returncode, 0)
        self.assertEqual(hashlib.sha256((target / 'strict.mdx').read_bytes()).digest(), existing_before)
        full = self.root / 'lossy'
        converted = self.run_tool(full, '--allow-lossy')
        self.assertEqual(converted.returncode, 0, converted.stderr)
        counts = json.loads((full / MIRROR.REPORT).read_text())['counts']
        self.assertEqual(counts['lossy'], 1)
        self.assertEqual(counts['unchanged'], 1)
        self.assertIn('shader and texture', converted.stderr)
        self.verify_source()

    def test_hardlinks_are_explicit_and_warn_about_shared_files(self):
        target = self.root / 'hardlinked'
        result = self.run_tool(target, '--hardlink')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('shares unchanged files', result.stderr)
        self.assertEqual((target / 'already.mdx').stat().st_ino, (self.source / 'already.mdx').stat().st_ino)
        self.assertNotEqual((target / 'strict.mdx').stat().st_ino, (self.source / 'strict.mdx').stat().st_ino)
        self.verify_source()

    def test_nested_destination_and_symlinks_refused(self):
        self.assertNotEqual(self.run_tool(self.source / 'nested').returncode, 0)
        (self.source / 'bad-link').symlink_to(self.source / 'strict.mdx')
        target = self.root / 'no-result'
        self.assertNotEqual(self.run_tool(target).returncode, 0)
        self.assertFalse(target.exists())
        self.verify_source()

    def test_destination_inside_installation_is_refused(self):
        game = self.root / 'game'
        (game / 'Data').mkdir(parents=True)
        (game / '.build.info').write_text('synthetic installation')
        target = game / 'output'
        result = self.run_tool(target)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('outside the game installation', result.stderr)
        self.assertFalse(target.exists())
        self.assertEqual(sorted(path.name for path in game.iterdir()), ['.build.info', 'Data'])
        custom = self.root / 'explicit-installation'
        custom.mkdir()
        result = self.run_tool(custom / 'output', '--install-dir', str(custom))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((custom / 'output').exists())
        self.verify_source()

    def test_copy_fallback_and_atomic_no_replace(self):
        target = self.root / 'copy'
        with mock.patch.object(MIRROR.os, 'link', side_effect=OSError(errno.EXDEV, 'cross-device')):
            MIRROR.copy_or_link(self.source / 'strict.mdx', target)
        self.assertEqual(target.read_bytes(), self.versions['strict'])
        one, two = self.root / 'one', self.root / 'two'
        one.mkdir(); two.mkdir()
        with self.assertRaises(OSError): MIRROR.rename_directory_exclusive(one, two)
        self.assertTrue(one.is_dir()); self.assertTrue(two.is_dir())


if __name__ == '__main__': unittest.main(verbosity=2)
