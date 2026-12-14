#!/usr/bin/env python3
"""Synthetic tests for campaign table generation in a working mirror."""
import base64
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts/generate-campaign-tables.py'


class CampaignTablesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='wc3-campaign-test-')
        self.root = Path(self.tmp.name) / 'mirror'
        (self.root / 'ui/framedef').mkdir(parents=True)
        (self.root / 'b64.index.txt').write_text('ui/old.txt\n')
        (self.root / 'ui/campaigninfoclassic.txt').write_text(
            '[Index]\nCampaignList="Human"\n[Human]\nName="CAMP_NAME"\n')
        (self.root / 'ui/framedef/globalstrings.fdf').write_text('    CAMP_NAME "Кампания",\n')

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self):
        return subprocess.run(['python3', str(SCRIPT), str(self.root)], capture_output=True, text=True)

    def test_generates_both_tables_and_their_utf8_sidecars(self):
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        index = (self.root / 'b64.index.txt').read_text().splitlines()
        for name in ('campaignstrings.txt', 'campaignstrings_exp.txt'):
            target = self.root / 'ui' / name
            self.assertIn('Кампания', target.read_text())
            self.assertEqual(base64.b64decode(Path(str(target) + '.b64').read_bytes()), target.read_bytes())
            self.assertIn('ui/' + name, index)

    def test_preserves_nonempty_and_repairs_empty_without_writing_through_hardlink(self):
        keep = self.root / 'ui/campaignstrings.txt'
        keep.write_text('keep unchanged')
        empty = self.root / 'ui/campaignstrings_exp.txt'
        empty.touch()
        other = self.root.parent / 'linked-empty'
        other.hardlink_to(empty)
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(keep.read_text(), 'keep unchanged')
        self.assertEqual(other.read_bytes(), b'')
        self.assertIn('Кампания', empty.read_text())

    def test_existing_both_need_no_source_or_index_changes(self):
        for name in ('campaignstrings.txt', 'campaignstrings_exp.txt'):
            (self.root / 'ui' / name).write_text('keep')
        (self.root / 'ui/campaigninfoclassic.txt').unlink()
        before = (self.root / 'b64.index.txt').read_bytes()
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / 'b64.index.txt').read_bytes(), before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
