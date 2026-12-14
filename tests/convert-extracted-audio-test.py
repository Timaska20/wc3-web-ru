#!/usr/bin/env python3
"""Synthetic tests; set W3_TEST_FFMPEG/FFPROBE for real-codec checks."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import wave

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/convert-extracted-audio.py'


class AudioConversionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='wc3 audio tests ')
        self.root = Path(self.tmp.name) / 'work.stage' / 'extracted'
        self.base = self.root / 'war3.w3mod'
        self.base.mkdir(parents=True)
        tools = Path(self.tmp.name) / 'bin'
        tools.mkdir()
        self.probe = tools / 'ffprobe'
        self.probe.write_text('''#!/usr/bin/python3
import sys
print(6 if 'six.ogg' in sys.argv[-1] else 1)
''')
        self.encoder = tools / 'ffmpeg'
        self.encoder.write_text('''#!/usr/bin/python3
import sys, wave
args=sys.argv[1:]
if any('fail.ogg' in arg for arg in args):
    print('synthetic decode error', file=sys.stderr)
    sys.exit(1)
channels=2 if '-ac' in args else 1
with wave.open(args[-1], 'wb') as f:
    f.setnchannels(channels); f.setsampwidth(2); f.setframerate(22050)
    f.writeframes(bytes(16 * channels))
''')
        self.encoder.chmod(0o755)
        self.probe.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def file(self, relative, content=b'synthetic ogg'):
        p = self.base / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        return p

    def run_script(self, *extra, ffmpeg=None, ffprobe=None):
        return subprocess.run(['python3', str(SCRIPT), str(self.root), '--locale', 'ruRU',
                               '--ffmpeg', str(ffmpeg or self.encoder),
                               '--ffprobe', str(ffprobe or self.probe), *extra],
                              capture_output=True, text=True)

    def marker(self):
        (self.root / '.wc3-audio-conversion-stage').write_text('wc3-fresh-extracted-stage-v1\n')

    def test_selects_only_base_and_locale_and_retains_sources_by_default(self):
        mono = self.file('sound/one.ogg')
        surround = self.file('_locales/ruru.w3mod/movies/six.ogg')
        hd = self.file('_hd.w3mod/sound/ignore.ogg')
        english = self.file('_locales/enus.w3mod/sound/ignore.ogg')
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(mono.exists())
        self.assertTrue(surround.exists())
        self.assertFalse(hd.with_suffix('.wav').exists())
        self.assertFalse(english.with_suffix('.wav').exists())
        with wave.open(str(mono.with_suffix('.wav'))) as f:
            self.assertEqual((f.getnchannels(), f.getsampwidth(), f.getframerate()), (1, 2, 22050))
        with wave.open(str(surround.with_suffix('.wav'))) as f:
            self.assertEqual((f.getnchannels(), f.getsampwidth()), (2, 2))
        report = json.loads((self.root / '.wc3-audio-conversion.json').read_text())
        self.assertEqual((report['total'], report['converted'], report['failed']), (2, 2, 0))

    def test_removal_requires_marker_and_failure_never_removes_any_sources(self):
        good = self.file('sound/good.ogg')
        bad = self.file('sound/fail.ogg')
        result = self.run_script('--remove-source')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(good.exists() and bad.exists())
        self.marker()
        result = self.run_script('--remove-source')
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(good.exists() and bad.exists())
        self.assertTrue(good.with_suffix('.wav').exists())
        self.assertFalse(bad.with_suffix('.wav').exists())
        self.assertFalse(list(self.base.rglob('.wc3-audio-*.wav')))
        report = json.loads((self.root / '.wc3-audio-conversion.json').read_text())
        self.assertEqual(report['failed'], 1)
        self.assertFalse(report['removed_originals'])

    def test_removal_only_after_full_success_in_marked_stage(self):
        source = self.file('sound/success.ogg')
        self.marker()
        result = self.run_script('--remove-source')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(source.exists())
        self.assertTrue(source.with_suffix('.wav').is_file())
        self.assertTrue((self.root / '.wc3-audio-conversion-stage').is_file())

    def test_existing_output_and_symlink_are_never_overwritten(self):
        source = self.file('sound/existing.ogg')
        target = source.with_suffix('.wav')
        target.write_bytes(b'keep me')
        result = self.run_script()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(target.read_bytes(), b'keep me')
        self.assertTrue(source.exists())
        (self.root / '.wc3-audio-conversion.json').unlink()
        target.unlink()
        (self.base / 'escape').symlink_to(Path(self.tmp.name), target_is_directory=True)
        result = self.run_script()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(target.exists())

    def test_case_collisions_are_refused_before_conversion(self):
        self.file('sound/Sample.ogg')
        self.file('sound/sample.ogg')
        result = self.run_script()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Conflicting', result.stderr)
        self.assertFalse(list(self.base.rglob('*.wav')))

    def test_flac_only_stage_is_successful_and_preserves_files(self):
        original = self.file('sound/already.flac', b'fLaC synthetic')
        self.marker()
        result = self.run_script('--remove-source', ffmpeg='/no/ffmpeg', ffprobe='/no/ffprobe')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('no base or selected-locale OGG', result.stdout)
        self.assertEqual(original.read_bytes(), b'fLaC synthetic')
        report = json.loads((self.root / '.wc3-audio-conversion.json').read_text())
        self.assertEqual((report['total'], report['converted'], report['failed']), (0, 0, 0))
        self.assertFalse(report['removed_originals'])

    def test_actual_ffmpeg_mono_and_surround(self):
        encoder = os.environ.get('W3_TEST_FFMPEG') or shutil.which('ffmpeg')
        probe = os.environ.get('W3_TEST_FFPROBE') or shutil.which('ffprobe')
        if not encoder or not probe:
            self.skipTest('ffmpeg and ffprobe not available')
        for name, layout in [('mono.ogg', 'mono'), ('stereo.ogg', 'stereo'), ('six.ogg', '5.1')]:
            source = self.base / 'sound' / name
            source.parent.mkdir(exist_ok=True)
            subprocess.run([encoder, '-v', 'error', '-f', 'lavfi', '-i',
                            'anullsrc=channel_layout=' + layout + ':sample_rate=44100',
                            '-t', '0.1', '-c:a', 'libvorbis', str(source)], check=True)
        result = self.run_script(ffmpeg=encoder, ffprobe=probe)
        self.assertEqual(result.returncode, 0, result.stderr)
        with wave.open(str(self.base / 'sound/mono.wav')) as data:
            self.assertEqual(data.getnchannels(), 1)
        with wave.open(str(self.base / 'sound/stereo.wav')) as data:
            self.assertEqual(data.getnchannels(), 2)
        with wave.open(str(self.base / 'sound/six.wav')) as data:
            self.assertEqual(data.getnchannels(), 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
