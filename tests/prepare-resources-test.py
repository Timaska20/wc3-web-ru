#!/usr/bin/env python3
"""Synthetic-only tests of WC3 mirror preparation; no Blizzard assets required."""
import base64
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
MIRROR = ROOT / 'scripts' / 'make-mirror.py'
EXPECTED_REV = '52f2edcfad3bf8ba5d88154ae6a1b79348fbe779'


def digest_tree(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


class MirrorTest(unittest.TestCase):
    def test_layers_bytes_map_index_and_repeatability(self):
        with tempfile.TemporaryDirectory(prefix='wc3 synthetic spaces ') as tmp:
            root = Path(tmp)
            src = root / 'input' / 'war3.w3mod'
            base = src / 'UI'
            locale = src / '_locales' / 'enus.w3mod' / 'ui'
            maps = src / 'Maps' / 'FrozenThrone'
            for directory in (base, locale, maps):
                directory.mkdir(parents=True)
            (base / 'old.txt').write_text('Русский базовый', encoding='utf-8')
            (locale / 'old.txt').write_text('English override', encoding='utf-8')
            (base / 'new.txt').write_text('base', encoding='utf-8')
            (locale / 'new.txt').write_text('Текущая локаль', encoding='utf-8')
            (base / 'binary.bin').write_bytes(bytes([0, 127, 128, 255]))
            (maps / 'A.W3X').write_bytes(b'synthetic map')
            (maps / 'B.W3M').write_bytes(b'second synthetic map')
            (maps / 'ignore.txt').write_text('not a map', encoding='utf-8')
            before = digest_tree(root / 'input')
            out = root / 'mirror with spaces'
            out.mkdir()
            for _ in range(2):
                subprocess.run(['python3', str(MIRROR), str(root / 'input'), str(out)], check=True, capture_output=True)
                self.assertEqual((out / 'ui/old.txt').read_bytes(), b'English override')
                index = (out / 'b64.index.txt').read_text(encoding='utf-8').splitlines()
                self.assertNotIn('ui/old.txt', index)
                self.assertEqual(index.count('ui/new.txt'), 1)
                self.assertEqual(base64.b64decode((out / 'ui/new.txt.b64').read_bytes()), 'Текущая локаль'.encode())
                self.assertEqual((out / 'ui/binary.bin').read_bytes(), bytes([0, 127, 128, 255]))
                self.assertEqual((out / 'maps.index.txt').read_text().splitlines(),
                                 ['maps/frozenthrone/a.w3x', 'maps/frozenthrone/b.w3m'])
                self.assertEqual(digest_tree(root / 'input'), before, 'source data changed')

    def test_missing_base_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix='wc3 synthetic missing ') as tmp:
            root = Path(tmp)
            result = subprocess.run(['python3', str(MIRROR), str(root / 'absent'), str(root / 'out')], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('no war3.w3mod', result.stderr)


class ShellTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='wc3 prepare shell spaces ')
        self.root = Path(self.tmp.name)
        self.project = self.root / 'project'
        for directory in ['scripts', 'tools/casc-extract', 'third_party/CascLib/.git', 'bin']:
            (self.project / directory).mkdir(parents=True)
        for rel in ['scripts/prepare-data.sh', 'scripts/make-mirror.py', 'scripts/audio-manifest.py', 'scripts/select-terrain-manifest.py', 'scripts/prepare-cinematic-fallback.py', 'scripts/restore-cinematic-background.py', 'tools/casc-extract/wc3casc.cpp']:
            shutil.copy2(ROOT / rel, self.project / rel)
        (self.project / 'tools/casc-extract/extract-names.txt').write_text(
            'dummy only\nwar3.w3mod:_locales\\enus.w3mod:ui\\test-enus.txt\n'
            'war3.w3mod:sound\\interface\\bigbuttonclick.flac\n')
        self.install = self.root / 'Warcraft III synthetic'
        (self.install / 'Data').mkdir(parents=True)
        (self.install / '.build.info').write_text('fake, not game data')
        (self.install / 'Data' / 'sentinel').write_text('do not touch')
        self.bin = self.project / 'bin'
        self._cmd('git', f'#!/bin/sh\nprintf "%s\\n" {EXPECTED_REV}\n')
        self._cmd('cmake', '#!/bin/sh\nexit 0\n')
        self._cmd('ffmpeg', '#!/bin/sh\nexit 0\n')
        self._cmd('ffprobe', '#!/bin/sh\nexit 0\n')
        # This is a mock compiler: create an extractor that emits tiny synthetic
        # files; no game files are read or included in the test.
        self._cmd('g++', '''#!/bin/sh
while [ "$#" -gt 0 ]; do
  if [ "$1" = -o ]; then shift; cp "$MOCK_EXTRACTOR" "$1"; chmod +x "$1"; exit 0; fi
  shift
done
exit 2
''')
        self.extractor = self.root / 'mock-extractor'
        self.extractor.write_text('''#!/bin/sh
set -eu
if [ "$1" = extract ]; then
  if [ "${WC3_TEST_PANEL:-missing}" = missing ]; then exit 1; fi
  cp "$WC3_TEST_PANEL_FILE" "$4"
  exit 0
fi
if [ "$1" = list ]; then
  if [ "${WC3_TEST_NO_OGG:-0}" = 1 ]; then
    printf '42\\twar3.w3mod:sound\\\\interface\\\\bigbuttonclick.flac\\n' > "$3"
  else
    printf '42\\twar3.w3mod:sound\\\\interface\\\\bigbuttonclick.ogg\\n' > "$3"
    printf '8\\twar3.w3mod:sound\\\\interface\\\\bigbuttonclick.mp3\\n' >> "$3"
  fi
  if [ "${WC3_TEST_CLIFF:-0}" = 1 ]; then
    printf '128\\twar3.w3mod:terrainart\\\\lordaeronsummer\\\\lords_cliff0.dds\\n' >> "$3"
    printf '128\\twar3.w3mod:_hd.w3mod:terrainart\\\\lordaeronsummer\\\\lords_cliff0.dds\\n' >> "$3"
  fi
  exit 0
fi
out="$4/war3.w3mod"
mkdir -p "$out/ui/framedef/glue" "$out/campaign/classic/roc" "$out/maps" "$out/sound/interface"
printf synthetic > "$out/ui/framedef/framedef.toc"
printf synthetic > "$out/ui/framedef/glue/battlenetmain.fdf"
if [ "${WC3_TEST_NO_STRINGS:-0}" != 1 ]; then printf synthetic > "$out/ui/framedef/globalstrings.fdf"; fi
if [ "${WC3_TEST_PARTIAL:-0}" != 1 ]; then printf synthetic > "$out/campaign/classic/roc/human01.w3m"; fi
printf synthetic > "$out/maps/test.w3m"
if [ "${WC3_TEST_CLIFF:-0}" = 1 ]; then
  mkdir -p "$out/terrainart/lordaeronsummer"
  printf 'DDS synthetic' > "$out/terrainart/lordaeronsummer/lords_cliff0.dds"
fi
if [ "${WC3_TEST_PANEL_BLP:-0}" = 1 ]; then
  mkdir -p "$out/ui/widgets/escmenu/default"
  printf 'locale blp' > "$out/ui/widgets/escmenu/default/cinematic-panel-background.blp"
fi
if [ "${WC3_TEST_PANEL_LOCALE:-0}" = 1 ]; then
  mkdir -p "$out/_locales/ruru.w3mod/ui/widgets/escmenu/default"
  printf 'russian blp' > "$out/_locales/ruru.w3mod/ui/widgets/escmenu/default/cinematic-panel-background.blp"
fi
if [ "${WC3_TEST_NO_OGG:-0}" = 1 ]; then
  printf 'synthetic flac' > "$out/sound/interface/bigbuttonclick.flac"
else
  printf 'synthetic ogg' > "$out/sound/interface/bigbuttonclick.ogg"
  printf 'synthetic mp3' > "$out/sound/interface/bigbuttonclick.mp3"
fi
printf 'extract-list done: ok=4 fail=0\\n'
''')
        self.extractor.chmod(0o755)
        self.panel_data = self.root / 'synthetic-panel.dds'
        panel_header = bytearray(128)
        panel_header[:4] = b'DDS '
        struct.pack_into('<I', panel_header, 4, 124)
        struct.pack_into('<II', panel_header, 12, 4, 4)
        struct.pack_into('<II', panel_header, 76, 32, 4)
        panel_header[84:88] = b'DXT5'
        self.panel_data.write_bytes(bytes(panel_header) + bytes(16))
        converter = self.project / 'scripts/convert-extracted-audio.py'
        converter.write_text('''#!/usr/bin/env python3
import json, os, pathlib, sys
root = pathlib.Path(sys.argv[1])
assert sys.argv[2:] == ['--locale', os.environ.get('WC3_LOCALE', 'enUS'), '--remove-source']
marker = root / '.wc3-audio-conversion-stage'
assert marker.read_text() == 'wc3-fresh-extracted-stage-v1\\n'
if os.environ.get('WC3_TEST_AUDIO_FAIL') == '1': sys.exit(7)
audio = root / 'war3.w3mod/sound/interface/bigbuttonclick.ogg'
if os.environ.get('WC3_TEST_NO_OGG') == '1':
    assert not audio.exists()
    converted = 0
else:
    assert audio.read_bytes() == b'synthetic ogg'
    audio.with_suffix('.wav').write_bytes(b'synthetic wav')
    audio.unlink()
    converted = 1
(root / '.wc3-audio-conversion.json').write_text(json.dumps({'converted': converted}))
''')
        converter.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ['PATH'],
                        MOCK_EXTRACTOR=str(self.extractor), WC3_TEST_PANEL_FILE=str(self.panel_data), WC3_JOBS='2')

    def tearDown(self):
        self.tmp.cleanup()

    def _cmd(self, name, content):
        p = self.bin / name
        p.write_text(content)
        p.chmod(0o755)

    def _run(self, install, output, **overrides):
        env = dict(self.env, **overrides)
        return subprocess.run(['bash', str(self.project / 'scripts/prepare-data.sh'), str(install), str(output)],
                              cwd=self.project, env=env, capture_output=True, text=True)

    def test_success_source_unchanged_and_repeat_refused(self):
        out = self.root / 'prepared mirror'
        before = digest_tree(self.install)
        result = self._run(self.install, out)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((out / 'maps.index.txt').read_text().splitlines(), ['maps/test.w3m'])
        names = Path(str(out) + '.stage/extract-names.txt').read_text()
        self.assertIn('war3.w3mod:sound\\interface\\bigbuttonclick.ogg', names)
        self.assertIn('war3.w3mod:sound\\interface\\bigbuttonclick.mp3', names)
        self.assertEqual((out / 'sound/interface/bigbuttonclick.wav').read_bytes(), b'synthetic wav')
        self.assertFalse((out / 'sound/interface/bigbuttonclick.ogg').exists())
        self.assertEqual((out / 'sound/interface/bigbuttonclick.mp3').read_bytes(), b'synthetic mp3')
        self.assertFalse((out / '.wc3-audio-conversion-stage').exists())
        self.assertTrue(Path(str(out) + '.stage/audio-conversion.json').is_file())
        self.assertFalse((out / '.stage').exists())
        self.assertTrue(Path(str(out) + '.stage/extraction.log').is_file())
        self.assertEqual(digest_tree(self.install), before)
        after = digest_tree(out)
        again = self._run(self.install, out)
        self.assertNotEqual(again.returncode, 0)
        self.assertIn('already exists', again.stderr)
        self.assertEqual(digest_tree(out), after, 'rerun modified existing output')

    def test_partial_and_invalid_install_are_rejected(self):
        out = self.root / 'partial'
        partial = self._run(self.install, out, WC3_TEST_PARTIAL='1')
        self.assertNotEqual(partial.returncode, 0)
        self.assertIn('campaign/classic/roc/human01.w3m', partial.stderr)
        invalid = self._run(self.root / 'missing install', self.root / 'new mirror')
        self.assertNotEqual(invalid.returncode, 0)
        self.assertFalse((self.root / 'new mirror').exists())

    def test_missing_menu_strings_is_rejected(self):
        result = self._run(self.install, self.root / 'missing strings', WC3_TEST_NO_STRINGS='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ui/framedef/globalstrings.fdf', result.stderr)

    def test_casc_cliff_manifest_is_merged_into_preparation(self):
        out = self.root / 'cliff mirror'
        result = self._run(self.install, out, WC3_TEST_CLIFF='1')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        expected = 'war3.w3mod:terrainart\\lordaeronsummer\\lords_cliff0.dds'
        stage = Path(str(out) + '.stage')
        self.assertEqual((stage / 'terrain-names.txt').read_text().splitlines(), [expected])
        self.assertIn(expected, (stage / 'extract-names.txt').read_text().splitlines())
        self.assertEqual((out / 'terrainart/lordaeronsummer/lords_cliff0.dds').read_bytes(), b'DDS synthetic')

    def test_hd_panel_added_to_full_new_mirror_when_missing(self):
        out = self.root / 'panel mirror'
        before = digest_tree(self.install)
        result = self._run(self.install, out, WC3_TEST_PANEL='present')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        panel = out / 'ui/widgets/escmenu/default/cinematic-panel-background.dds'
        self.assertEqual(panel.read_bytes(), self.panel_data.read_bytes())
        self.assertEqual(digest_tree(self.install), before)

    def test_hd_panel_does_not_replace_merged_base_or_locale_blp(self):
        for key, expected in [('WC3_TEST_PANEL_BLP', b'locale blp'), ('WC3_TEST_PANEL_LOCALE', b'russian blp')]:
            with self.subTest(layer=key):
                out = self.root / ('panel ' + key)
                result = self._run(self.install, out, WC3_TEST_PANEL='present', WC3_LOCALE='ruRU', **{key:'1'})
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                path = out / 'ui/widgets/escmenu/default/cinematic-panel-background.blp'
                self.assertEqual(path.read_bytes(), expected)
                self.assertFalse(path.with_suffix('.dds').exists())

    def test_hd_panel_unsupported_or_unavailable_does_not_abort_full_build(self):
        for mode in ('missing', 'bad'):
            with self.subTest(mode=mode):
                out = self.root / ('panel ' + mode)
                if mode == 'bad': self.panel_data.write_bytes(b'bad')
                result = self._run(self.install, out, WC3_TEST_PANEL=mode)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('WARNING: optional HD cinematic background', result.stderr)
                self.assertFalse((out / 'ui/widgets/escmenu/default/cinematic-panel-background.dds').exists())

    def test_casc_cliff_does_not_duplicate_original_manifest(self):
        original = self.project / 'tools/casc-extract/extract-names.txt'
        with original.open('a') as stream:
            stream.write('WAR3.W3MOD:TerrainArt/LordaeronSummer/Lords_Cliff0.DDS\n')
        out = self.root / 'dedup mirror'
        result = self._run(self.install, out, WC3_TEST_CLIFF='1')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = Path(str(out) + '.stage/extract-names.txt').read_text().splitlines()
        canonical = [line.replace('/', '\\').lower() for line in lines]
        self.assertEqual(canonical.count('war3.w3mod:terrainart\\lordaeronsummer\\lords_cliff0.dds'), 1)

    def test_audio_failure_preserves_stage_and_never_publishes_mirror(self):
        out = self.root / 'bad audio'
        result = self._run(self.install, out, WC3_TEST_AUDIO_FAIL='1')
        self.assertNotEqual(result.returncode, 0)
        stage = Path(str(out) + '.stage/extracted')
        self.assertEqual((stage / 'war3.w3mod/sound/interface/bigbuttonclick.ogg').read_bytes(), b'synthetic ogg')
        self.assertTrue((stage / '.wc3-audio-conversion-stage').is_file())
        self.assertFalse((out / 'b64.index.txt').exists())

    def test_old_flac_only_game_does_not_require_ogg(self):
        out = self.root / 'older game'
        result = self._run(self.install, out, WC3_TEST_NO_OGG='1')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((out / 'sound/interface/bigbuttonclick.flac').read_bytes(), b'synthetic flac')
        self.assertIn('OGG listed/selected: 0; extracted: 0', result.stdout)
        self.assertIn('MP3 listed/selected: 0; extracted: 0', result.stdout)
        self.assertEqual(Path(str(out) + '.stage/audio-names.txt').read_text(), '')

    def test_refuses_installation_subdirectory(self):
        before = digest_tree(self.install)
        result = self._run(self.install, self.install / 'do-not-write')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(digest_tree(self.install), before)

    def test_locale_manifest_and_invalid_locale(self):
        out = self.root / 'russian mirror'
        result = self._run(self.install, out, WC3_LOCALE='ruRU')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        names = Path(str(out) + '.stage/extract-names.txt').read_text()
        self.assertIn('_locales\\ruru.w3mod:ui\\test-enus.txt', names)
        invalid = self._run(self.install, self.root / 'invalid locale', WC3_LOCALE='bad')
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn('WC3_LOCALE must be', invalid.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
