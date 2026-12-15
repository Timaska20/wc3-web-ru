#!/usr/bin/env python3
"""Synthetic, private filesystem checks for the cinematic background helper."""
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'restore-cinematic-background.py'
REL = Path('ui/widgets/escmenu/default/cinematic-panel-background.dds')


def dds(width=16, height=8, mip=3):
    header = bytearray(128)
    header[:4] = b'DDS '
    struct.pack_into('<IIII', header, 4, 124, 0x20000, height, width)
    struct.pack_into('<I', header, 28, mip)
    struct.pack_into('<II', header, 76, 32, 4)
    header[84:88] = b'DXT5'
    w, h, size = width, height, 0
    for _ in range(mip):
        size += ((w + 3) // 4) * ((h + 3) // 4) * 16
        w, h = max(1, w // 2), max(1, h // 2)
    return bytes(header) + bytes(range(32)) * (size // 32) + bytes(size % 32)


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='wc3-bg-test-', dir=Path.home())
        self.root = Path(self.tmp.name)
        self.game, self.mirror = self.root / 'game', self.root / 'mirror'
        self.game.mkdir(); (self.game / '.build.info').write_text('dummy')
        (self.game / 'Data').mkdir()
        self.mirror.mkdir(); (self.mirror / 'b64.index.txt').write_text('')
        self.fixture = self.root / 'fixture.dds'
        self.fixture.write_bytes(dds())
        self.tool = self.root / 'fake-casc'
        self.tool.write_text('''#!/usr/bin/env python3
import os, shutil, sys
if len(sys.argv) != 5 or sys.argv[1] != 'extract' or not sys.argv[3].endswith('cinematic-panel-background.dds'):
    sys.exit(3)
if os.environ.get('SIMULATE_ERROR'):
    print('extract unavailable', file=sys.stderr); sys.exit(1)
shutil.copyfile(os.environ['DDS_FIXTURE'], sys.argv[4])
''')
        self.tool.chmod(0o700)

    def tearDown(self):
        self.tmp.cleanup()

    def run_helper(self, mirror=None, game=None, **env):
        return subprocess.run(['python3', str(SCRIPT), str(game or self.game),
                               str(mirror or self.mirror), '--extractor', str(self.tool)],
                              capture_output=True, text=True, env={**os.environ, 'DDS_FIXTURE': str(self.fixture), **env})

    def test_add_and_idempotent_repeat(self):
        first = self.run_helper()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual((self.mirror / REL).read_bytes(), self.fixture.read_bytes())
        self.assertIn('Background added:', first.stdout)
        before = (self.mirror / REL).stat().st_ino
        again = self.run_helper()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn('already present and identical', again.stdout)
        self.assertEqual(before, (self.mirror / REL).stat().st_ino)
        self.assertEqual((self.game / '.build.info').read_text(), 'dummy')

    def test_existing_blp_is_not_shadowed_even_case_variant(self):
        out = self.mirror / REL
        out.parent.mkdir(parents=True)
        conflict = out.parent / 'Cinematic-Panel-Background.BLP'
        conflict.write_bytes(b'existing')
        result = self.run_helper()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('BLP background already exists', result.stderr)
        self.assertEqual(conflict.read_bytes(), b'existing')
        self.assertFalse(out.exists())

    def test_existing_different_dds_not_replaced(self):
        out = self.mirror / REL
        out.parent.mkdir(parents=True)
        out.write_bytes(b'old existing')
        result = self.run_helper()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(out.read_bytes(), b'old existing')

    def test_case_variant_dds_refused(self):
        out = self.mirror / REL
        out.parent.mkdir(parents=True)
        old = out.parent / 'Cinematic-Panel-Background.DDS'
        old.write_bytes(self.fixture.read_bytes())
        result = self.run_helper()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('case-variant', result.stderr)
        self.assertFalse(out.exists())

    def test_symlink_at_destination_is_not_followed(self):
        out = self.mirror / REL
        out.parent.mkdir(parents=True)
        out.symlink_to(self.fixture)
        result = self.run_helper()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(out.is_symlink())
        self.assertEqual(self.fixture.read_bytes(), dds())

    def test_symlink_directory_is_not_followed(self):
        (self.mirror / 'ui').symlink_to(self.game, target_is_directory=True)
        result = self.run_helper()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.game / 'widgets').exists())

    def test_case_variant_parent_directory_is_not_duplicated(self):
        (self.mirror / 'UI').mkdir()
        result = self.run_helper()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('case-variant directory', result.stderr)
        self.assertFalse((self.mirror / 'ui').exists())

    def test_symlink_parent_path_is_refused(self):
        path = self.root / 'link'
        path.symlink_to(self.mirror, target_is_directory=True)
        result = self.run_helper(mirror=path)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('symlinks', result.stderr)

    def test_invalid_or_truncated_texture_refused_without_copy(self):
        cases = [b'DDS ', dds()[:-1], dds()[:84] + b'DX10' + dds()[88:]]
        for value in cases:
            with self.subTest(length=len(value)):
                self.fixture.write_bytes(value)
                result = self.run_helper()
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.mirror / REL).exists())

    def test_extractor_failure_and_game_are_not_modified(self):
        result = self.run_helper(SIMULATE_ERROR='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('extract unavailable', result.stderr)
        self.assertFalse((self.mirror / REL).exists())
        self.assertEqual((self.game / '.build.info').read_text(), 'dummy')

    def test_game_inside_mirror_is_refused(self):
        (self.game / 'b64.index.txt').write_text('')
        result = self.run_helper(mirror=self.game)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('outside the game', result.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
