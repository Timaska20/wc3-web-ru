#!/usr/bin/env python3
"""Exercise orchestration using synthetic tools; no game data or network."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent


class BuildResourcesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='wc3-build-test-')
        self.root = Path(self.tmp.name)
        self.project = self.root / 'project'
        self.scripts = self.project / 'scripts'
        self.scripts.mkdir(parents=True)
        shutil.copy2(ROOT / 'scripts/build-resources.sh', self.scripts)
        (self.project / 'tools/mdx-convert').mkdir(parents=True)
        (self.project / 'tools/mdx-convert/Cargo.toml').write_text('synthetic')
        self.install = self.root / 'game installation'
        (self.install / 'Data').mkdir(parents=True)
        (self.install / '.build.info').write_text('unchanged')
        (self.install / 'Data/sentinel').write_text('game stays unchanged')
        self.home = self.root / 'home'
        self.home.mkdir()
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        for name in ('git', 'make', 'cmake', 'g++', 'cc', 'ffmpeg', 'ffprobe'):
            self.cmd(self.bin / name, '#!/bin/sh\nexit 0\n')
        self.cmd(self.bin / 'rustc', '#!/bin/sh\necho rustc 1.90.0\n')
        self.cmd(self.bin / 'cargo', '''#!/bin/sh
set -eu
printf '%s\\n' "$@" > "$TEST_ROOT/cargo-args"
mkdir -p "$CARGO_TARGET_DIR/release"
printf '#!/bin/sh\\nexit 0\\n' > "$CARGO_TARGET_DIR/release/wc3-mdx-convert"
chmod +x "$CARGO_TARGET_DIR/release/wc3-mdx-convert"
''')
        self.cmd(self.scripts / 'prepare-data.sh', '''#!/bin/sh
set -eu
[ "$WC3_LOCALE" = ruRU ]
if [ "${TEST_FAILURE:-}" = prepare ]; then echo 'synthetic extraction failure' >&2; exit 7; fi
mkdir -p "$2/ui" "$2/sound/interface" "$2.stage"
printf 'synthetic resource' > "$2/ui/test.txt"
if [ "${TEST_NO_SOUND:-}" != 1 ]; then
  if [ "${TEST_WAV_SOUND:-}" = 1 ]; then printf 'sound' > "$2/sound/interface/bigbuttonclick.wav";
  else printf 'sound' > "$2/sound/interface/bigbuttonclick.flac"; fi
fi
if [ "${TEST_MP3_SOUND:-}" = 1 ]; then printf 'sound' > "$2/sound/interface/music.mp3"; fi
printf 'complete failure log\\nFAIL sample\\n' > "$2.stage/extraction.log"
printf '{"converted":1}\\n' > "$2.stage/audio-conversion.json"
if [ "${TEST_PARTIAL_AUDIO:-}" = 1 ]; then
  printf '{"ogg_selected":2,"ogg_extracted":1,"mp3_selected":2,"mp3_extracted":1}\\n' > "$2.stage/audio-discovery.json"
else
  printf '{"ogg_selected":1,"ogg_extracted":1,"mp3_selected":1,"mp3_extracted":1}\\n' > "$2.stage/audio-discovery.json"
fi
printf 'extract-list done: ok=2 fail=1\\n'
''')
        self.cmd(self.scripts / 'generate-campaign-tables.py', '''#!/usr/bin/env python3
import os, pathlib, sys
if os.environ.get('TEST_FAILURE') == 'campaign': sys.exit(4)
(pathlib.Path(sys.argv[1])/'ui/campaignstrings.txt').write_text('synthetic')
''')
        self.cmd(self.scripts / 'convert-mirror-models.py', '''#!/usr/bin/env python3
import json, os, pathlib, shutil, sys
def rename_directory_exclusive(src, dst):
    if dst.exists(): raise FileExistsError(dst)
    os.rename(src, dst)
if __name__ == '__main__':
    assert '--allow-lossy' not in sys.argv
    if os.environ.get('TEST_FAILURE') == 'models': sys.exit(8)
    src, dst = map(pathlib.Path, sys.argv[1:3])
    assert pathlib.Path(sys.argv[4]).is_file()
    shutil.copytree(src, dst)
    (dst/'.mdx-conversion-report.json').write_text(json.dumps({'counts': {'unchanged': 2}}))
''')
        self.env = dict(os.environ, HOME=str(self.home), TEST_ROOT=str(self.root),
                        PATH=str(self.bin) + os.pathsep + os.environ['PATH'])

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def cmd(path, text):
        path.write_text(text)
        path.chmod(0o755)

    def run_build(self, out, **extra):
        return subprocess.run(['bash', str(self.scripts / 'build-resources.sh'), str(self.install), str(out)],
                              env=dict(self.env, **extra), capture_output=True, text=True)

    def test_success_publishes_one_new_output_and_preserves_input(self):
        out = self.home / 'new mirror'
        result = self.run_build(out)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((out / 'ui/campaignstrings.txt').is_file())
        self.assertIn('FAIL sample', (out / '.wc3-build/extraction.log').read_text())
        self.assertIn('"converted":1', (out / '.wc3-build/audio-conversion.json').read_text())
        self.assertIn('"ogg_selected":1', (out / '.wc3-build/audio-discovery.json').read_text())
        self.assertIn('Непреобразованных моделей: 2', (out / '.wc3-build/summary.txt').read_text())
        self.assertIn('Непустых FLAC: 1', result.stdout)
        self.assertIn('OGG найдено и выбрано: 1', result.stdout)
        self.assertIn('OGG извлечено: 1', result.stdout)
        self.assertIn('WAV преобразовано: 1', result.stdout)
        self.assertIn('MP3 найдено и выбрано: 1', result.stdout)
        self.assertIn('MP3 извлечено: 1', result.stdout)
        self.assertIn('--locked', (self.root / 'cargo-args').read_text())
        self.assertIn('--jobs\n2', (self.root / 'cargo-args').read_text())
        self.assertEqual((self.install / 'Data/sentinel').read_text(), 'game stays unchanged')
        self.assertFalse(list(self.home.glob('.wc3-build.*')))
        again = self.run_build(out)
        self.assertNotEqual(again.returncode, 0)
        self.assertTrue((out / 'ui/campaignstrings.txt').is_file())

    def test_failure_retains_private_work_and_publishes_nothing(self):
        for failure in ('prepare', 'campaign', 'models'):
            with self.subTest(failure=failure):
                parent = self.home / failure
                parent.mkdir()
                out = parent / 'result'
                result = self.run_build(out, TEST_FAILURE=failure)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(out.exists())
                work = list(parent.glob('.wc3-build.*'))
                self.assertEqual(len(work), 1)
                self.assertEqual(work[0].stat().st_mode & 0o777, 0o700)
                self.assertTrue((work[0] / 'prepare.log').is_file())
                self.assertEqual((self.install / '.build.info').read_text(), 'unchanged')

    def test_rejects_output_inside_installation(self):
        result = self.run_build(self.install / 'not-allowed')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.install / 'not-allowed').exists())
        self.assertFalse(list(self.install.glob('.wc3-build.*')))

    def test_missing_audio_is_explicitly_reported(self):
        out = self.home / 'no audio'
        result = self.run_build(out, TEST_NO_SOUND='1')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        summary = (out / '.wc3-build/summary.txt').read_text()
        self.assertIn('Непустых FLAC: 0', summary)
        self.assertIn('отсутствует или пуст', summary)
        self.assertIn('звук может не работать', summary)

    def test_wav_audio_counts_as_available(self):
        out = self.home / 'wav audio'
        result = self.run_build(out, TEST_WAV_SOUND='1')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        summary = (out / '.wc3-build/summary.txt').read_text()
        self.assertIn('Непустых FLAC: 0', summary)
        self.assertIn('Непустых WAV: 1', summary)
        self.assertIn('(.flac или .wav): найден', summary)
        self.assertNotIn('звук может не работать', summary)

    def test_partial_audio_extraction_is_reported(self):
        out = self.home / 'partial audio'
        result = self.run_build(out, TEST_PARTIAL_AUDIO='1', TEST_MP3_SOUND='1')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        summary = (out / '.wc3-build/summary.txt').read_text()
        self.assertIn('OGG найдено и выбрано: 2', summary)
        self.assertIn('OGG извлечено: 1', summary)
        self.assertIn('не извлечено OGG: 1', summary)
        self.assertIn('MP3 найдено и выбрано: 2', summary)
        self.assertIn('MP3 извлечено: 1', summary)
        self.assertIn('Непустых MP3: 1', summary)
        self.assertIn('не извлечено MP3: 1', summary)


if __name__ == '__main__':
    unittest.main(verbosity=2)
