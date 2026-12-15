#!/usr/bin/env python3
"""Exercise the optional full-build fallback without any game files."""
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'scripts/prepare-cinematic-fallback.py'
REL = Path('ui/widgets/escmenu/default/cinematic-panel-background.dds')


def fake_dds():
    header = bytearray(128)
    header[:4] = b'DDS '
    struct.pack_into('<I', header, 4, 124)
    struct.pack_into('<II', header, 12, 4, 4)
    struct.pack_into('<II', header, 76, 32, 4)
    header[84:88] = b'DXT5'
    return bytes(header) + bytes(16)


class FallbackTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='wc3 panel synthetic ')
        self.root = Path(self.temp.name)
        self.game, self.mirror, self.stage = (self.root / name for name in ('game', 'mirror', 'mirror.stage'))
        (self.game / 'Data').mkdir(parents=True)
        (self.game / '.build.info').write_text('synthetic')
        self.mirror.mkdir()
        self.stage.mkdir()
        self.fixture = self.root / 'data.dds'
        self.fixture.write_bytes(fake_dds())
        self.extractor = self.root / 'extractor'
        self.extractor.write_text('''#!/usr/bin/env python3
import os, pathlib, shutil, sys
assert sys.argv[1] == 'extract'
assert sys.argv[3] == r'war3.w3mod:_hd.w3mod:ui\\widgets\\escmenu\\default\\cinematic-panel-background.dds'
pathlib.Path(os.environ['PROBE_CALL']).write_text('called')
if os.environ.get('PROBE_MISSING') == '1': sys.exit(1)
shutil.copyfile(os.environ['PROBE_DATA'], sys.argv[4])
''')
        self.extractor.chmod(0o700)
        self.calls = self.root / 'calls'
        self.env = dict(os.environ, PROBE_DATA=str(self.fixture), PROBE_CALL=str(self.calls))

    def tearDown(self):
        self.temp.cleanup()

    def run_helper(self, **env):
        return subprocess.run(['python3', str(HELPER), str(self.game), str(self.mirror), str(self.extractor), str(self.stage)],
                              capture_output=True, text=True, env=dict(self.env, **env))

    def test_add_then_repeat_is_non_destructive(self):
        before = (self.game / '.build.info').read_bytes()
        r = self.run_helper()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.mirror / REL).read_bytes(), self.fixture.read_bytes())
        self.assertEqual((self.game / '.build.info').read_bytes(), before)
        self.calls.unlink()
        r = self.run_helper()
        self.assertEqual(r.returncode, 0)
        self.assertFalse(self.calls.exists(), 'existing destination should avoid extraction')
        self.assertEqual(list(self.stage.iterdir()), [])
        self.assertEqual(sorted(p.name for p in (self.mirror / REL.parent).iterdir()), [REL.name])

    def test_unavailable_and_unsupported_are_optional(self):
        for mode in ('missing', 'bad_magic', 'bad_format', 'truncated'):
            with self.subTest(mode=mode):
                if mode == 'bad_magic': self.fixture.write_bytes(b'BAD')
                if mode == 'bad_format':
                    data = bytearray(fake_dds()); data[84:88] = b'DX10'; self.fixture.write_bytes(data)
                if mode == 'truncated': self.fixture.write_bytes(fake_dds()[:-1])
                result = self.run_helper(PROBE_MISSING='1' if mode == 'missing' else '0')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('WARNING', result.stderr)
                self.assertFalse((self.mirror / REL).exists())
                self.assertEqual(list(self.stage.iterdir()), [])

    def test_existing_blp_dds_empty_and_case_variants_always_win(self):
        for name in (REL.name, REL.with_suffix('.blp').name, REL.name.upper()):
            with self.subTest(name=name):
                directory = self.mirror / REL.parent
                directory.mkdir(parents=True, exist_ok=True)
                existing = directory / name
                existing.write_bytes(b'')
                r = self.run_helper()
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertFalse(self.calls.exists())
                self.assertEqual(existing.read_bytes(), b'')
                existing.unlink()

    def test_symlink_directory_cannot_escape_mirror(self):
        outside = self.root / 'outside'
        outside.mkdir()
        (self.mirror / 'ui').symlink_to(outside, target_is_directory=True)
        r = self.run_helper()
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse(self.calls.exists())

    def test_output_inside_game_is_rejected(self):
        inside = self.game / 'inside'
        inside.mkdir()
        self.mirror = inside
        r = self.run_helper()
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(self.calls.exists())

    def test_case_variant_directory_is_not_duplicated(self):
        (self.mirror / 'UI').mkdir()
        r = self.run_helper()
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(sorted(p.name for p in self.mirror.iterdir()), ['UI'])
        self.assertFalse(self.calls.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
