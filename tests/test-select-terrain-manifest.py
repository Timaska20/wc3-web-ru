#!/usr/bin/env python3
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'select-terrain-manifest.py'
spec = importlib.util.spec_from_file_location('terrain', SCRIPT)
terrain = importlib.util.module_from_spec(spec)
spec.loader.exec_module(terrain)


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.listing = self.root / 'listing.txt'

    def write(self, lines):
        self.listing.write_text(''.join(lines), encoding='utf-8')

    def test_base_only_case_dedup_and_order_independent(self):
        lines = [
            '123\twar3.w3mod:terrainart\\lordaeronsummer\\lords_cliff1.dds\n',
            '50\twar3.w3mod:terrainart\\lordaeronsummer\\lords_cliff0.dds\n',
            '50\tWAR3.W3MOD:TerrainArt/LordaeronSummer/Lords_Cliff0.DDS\n',
            '9\twar3.w3mod:_hd.w3mod:terrainart\\lordaeronsummer\\lords_cliff0.dds\n',
            '9\twar3.w3mod:_de.w3mod:terrainart\\lordaeronsummer\\lords_cliff0.dds\n',
            '9\twar3.w3mod:_locales\\ruru.w3mod:terrainart\\lordaeronsummer\\lords_cliff0.dds\n',
            '9\twar3.w3mod:terrainart\\cliffdir\\ground.dds\n',
            '9\twar3.w3mod:terrainart\\foo\\cliff.mdx\n',
            '9\tother.w3mod:terrainart\\foo\\cliff.dds\n',
            'malformed\twar3.w3mod:terrainart\\foo\\cliff.dds\n',
        ]
        self.write(lines)
        first, duplicates = terrain.select_names(self.listing)
        self.write(reversed(lines))
        second, duplicates2 = terrain.select_names(self.listing)
        self.assertEqual(first, second)
        self.assertEqual((duplicates, duplicates2), (1, 1))
        self.assertEqual([terrain.normalize(s) for s in first], [
            'war3.w3mod:terrainart\\lordaeronsummer\\lords_cliff0.dds',
            'war3.w3mod:terrainart\\lordaeronsummer\\lords_cliff1.dds',
        ])

    def test_traversal_absolute_nested_controls_and_reserved_rejected(self):
        for rel in ['..\\cliff.dds', 'sub\\..\\cliff.dds', '\\cliff.dds',
                    'x\\_hd.w3mod\\cliff.dds', 'x:alt\\cliff.dds',
                    'con\\cliff.dds', 'x\\cliff.\\cliff.dds',
                    'x\\cliff\x00.dds', 'x\\cliff.dds:stream.dds']:
            with self.subTest(rel=rel):
                self.write(['12\twar3.w3mod:terrainart\\' + rel + '\n'])
                with self.assertRaises(ValueError):
                    terrain.select_names(self.listing)

    def test_cli_never_overwrites_existing_output_and_empty_warns(self):
        output = self.root / 'manifest.txt'
        self.write(['20\twar3.w3mod:terrainart\\x\\cliff.dds\n'])
        first = subprocess.run([sys.executable, str(SCRIPT), str(self.listing), str(output)], capture_output=True)
        self.assertEqual(first.returncode, 0)
        self.assertEqual(output.read_text(), 'war3.w3mod:terrainart\\x\\cliff.dds\n')
        self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        second = subprocess.run([sys.executable, str(SCRIPT), str(self.listing), str(output)], capture_output=True)
        self.assertNotEqual(second.returncode, 0)
        self.assertEqual(output.read_text(), 'war3.w3mod:terrainart\\x\\cliff.dds\n')
        self.write(['20\twar3.w3mod:_hd.w3mod:terrainart\\x\\cliff.dds\n'])
        empty = self.root / 'empty.txt'
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.listing), str(empty)], capture_output=True)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(empty.read_text(), '')
        self.assertIn(b'WARNING', result.stderr)


if __name__ == '__main__':
    unittest.main()
