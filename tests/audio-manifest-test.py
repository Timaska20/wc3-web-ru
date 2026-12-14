#!/usr/bin/env python3
"""Synthetic tests for selecting installed base and Russian sound names."""
import importlib.util
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts/audio-manifest.py'
spec = importlib.util.spec_from_file_location('audio_manifest', SCRIPT)
audio = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audio)


class AudioManifestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='wc3 audio test ')
        self.root = Path(self.tmp.name)
        self.original = self.root / 'original.txt'
        self.casc = self.root / 'casc.txt'
        self.output = self.root / 'new output.txt'
        self.original.write_text('\n'.join([
            r'war3.w3mod:sound\interface\bigbuttonclick.flac',
            r'war3.w3mod:sound\interface\missing.flac',
            r'war3.w3mod:_locales\enus.w3mod:units\human\peasant\peasantwhat1.flac',
            r'war3.w3mod:_locales\enus.w3mod:units\human\peasant\missing.flac',
            r'war3.w3mod:..\outside.flac',
            r'war3.w3mod:_de.w3mod:sound\interface\exclude.flac',
        ]) + '\n', encoding='utf-8')
        self.casc.write_text('\n'.join([
            '42\t' + r'war3.w3mod:sound\interface\bigbuttonclick.ogg',
            '42\t' + r'WAR3.W3MOD:sound\interface\bigbuttonclick.OGG',
            '12\t' + r'war3.w3mod:_locales\ruru.w3mod:units\human\peasant\peasantwhat1.ogg',
            '12\t' + r'war3.w3mod:_locales\enus.w3mod:units\human\peasant\peasantwhat1.ogg',
            '12\t' + r'war3.w3mod:_hd.w3mod:sound\interface\bigbuttonclick.ogg',
            '12\t' + r'war3.w3mod:_de.w3mod:sound\interface\bigbuttonclick.ogg',
            '12\t' + r'war3.w3mod:sound\interface\unexpected.ogg',
            '12\t' + r'war3.w3mod:_locales\ruru.w3mod:units\human\peasant\newvoice.ogg',
            '8\t' + r'war3.w3mod:sound\interface\bigbuttonclick.mp3',
            '9\t' + r'war3.w3mod:_locales\ruru.w3mod:units\human\peasant\newvoice.mp3',
            '9\t' + r'war3.w3mod:_locales\enus.w3mod:units\human\peasant\newvoice.mp3',
            '9\t' + r'war3.w3mod:_de.w3mod:sound\interface\bigbuttonclick.mp3',
            '12\t' + r'war3.w3mod:..\outside.ogg',
            'not-a-number\t' + r'war3.w3mod:sound\interface\missing.ogg',
        ]) + '\n', encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def test_scope_collisions_and_actual_names(self):
        names, stats = audio.select_names(self.casc, self.original, 'ruRU')
        self.assertEqual(len(names), 2)
        self.assertEqual(stats['expected'], {'base': 2, 'locale': 2})
        self.assertEqual(stats['matched'], {'base': 1, 'locale': 1})
        self.assertEqual(stats['missing'], {'base': 1, 'locale': 1})
        self.assertEqual(stats['duplicate_matches'], 1)
        self.assertTrue(any('_locales\\ruru.w3mod:' in n.lower() for n in names))
        self.assertTrue(any('bigbuttonclick.ogg' in n.lower() for n in names))
        self.assertFalse(any('_hd.w3mod:' in n.lower() or '_de.w3mod:' in n.lower() for n in names))

    def test_include_all_adds_only_base_and_selected_locale(self):
        names, stats = audio.select_names(self.casc, self.original, 'ruRU', include_all=True)
        self.assertEqual(len(names), 6)
        self.assertEqual(stats['additional'], {'base': 1, 'locale': 1})
        self.assertEqual(stats['selected_mp3'], {'base': 1, 'locale': 1})
        self.assertEqual(stats['matched'], {'base': 1, 'locale': 1})
        self.assertFalse(any('_hd.w3mod:' in n.lower() or '_de.w3mod:' in n.lower() or
                             '_locales\\enus.w3mod:' in n.lower() for n in names))

    def test_cli_writes_private_new_file_and_never_replaces(self):
        command = [sys.executable, str(SCRIPT), str(self.casc), str(self.original), str(self.output)]
        first = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        before = self.output.read_bytes()
        self.assertEqual(len(before.splitlines()), 2)
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o600)
        again = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(again.returncode, 0)
        self.assertEqual(self.output.read_bytes(), before)

    def test_bad_locale_fails_before_creating_output(self):
        command = [sys.executable, str(SCRIPT), str(self.casc), str(self.original), str(self.output), '--locale', '../ru']
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.output.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
