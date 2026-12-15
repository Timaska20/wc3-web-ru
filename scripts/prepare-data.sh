#!/usr/bin/env bash
# Adapted from rgnv/wc3-wasm commit 8da85e6203c8c890200af5321330b00fb16da1ed.
# Prepare a mirror from a user's own Reforged-era installation. The installed
# game is read only; nothing from it is uploaded. See PODGOTOVKA-WINDOWS.md.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
WC3="${1:?usage: prepare-data.sh <wc3-install-dir> [empty-out-dir]}"
OUT="${2:-$HOME/wc3-gamedata}"
STAGE="${OUT}.stage"
TP="$HERE/third_party"
CASC_REV=52f2edcfad3bf8ba5d88154ae6a1b79348fbe779
JOBS="${WC3_JOBS:-2}"
LOCALE="${WC3_LOCALE:-enUS}"
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || { echo 'WC3_JOBS must be a positive integer.' >&2; exit 2; }
case "$LOCALE" in
    enUS|ruRU) ;;
    *) echo 'WC3_LOCALE must be enUS or ruRU.' >&2; exit 2 ;;
esac
for tool in ffmpeg ffprobe; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        printf 'Missing %s. In Ubuntu/WSL run: sudo apt install -y ffmpeg\n' "$tool" >&2
        exit 1
    fi
done

# Avoid writing into or over an existing installation or other existing data.
python3 - "$WC3" "$OUT" "$STAGE" <<'PY'
import pathlib, sys
install, out, stage = (pathlib.Path(s).expanduser().resolve() for s in sys.argv[1:])
if not (install / '.build.info').is_file() or not (install / 'Data').is_dir():
    raise SystemExit('Invalid installation: expected .build.info and Data/ in ' + str(install))
for label, path in [('output', out), ('staging', stage)]:
    if path == install or install in path.parents or path in install.parents:
        raise SystemExit(label + ' must be outside the game installation and its parent folders.')
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise SystemExit(label + ' already exists and is not empty: ' + str(path) + '\nChoose another output path; existing files were not touched.')
PY
mkdir -p "$TP" "$OUT" "$STAGE"

# Build a pinned CascLib in this checkout. Reusing another revision is unsafe.
if [ ! -d "$TP/CascLib/.git" ]; then
    if [ -e "$TP/CascLib" ]; then
        echo "CascLib path exists but is not a git checkout: $TP/CascLib" >&2; exit 1
    fi
    git init -q "$TP/CascLib"
    git -C "$TP/CascLib" remote add origin https://github.com/ladislav-zezula/CascLib.git
    git -C "$TP/CascLib" fetch --depth 1 origin "$CASC_REV"
    git -C "$TP/CascLib" checkout -q --detach FETCH_HEAD
fi
if [ "$(git -C "$TP/CascLib" rev-parse HEAD)" != "$CASC_REV" ]; then
    echo 'CascLib checkout is not the required revision; use a clean project checkout.' >&2; exit 1
fi
cmake -S "$TP/CascLib" -B "$TP/CascLib/build" -DCMAKE_BUILD_TYPE=Release
cmake --build "$TP/CascLib/build" --parallel "$JOBS"
g++ -O2 "$HERE/tools/casc-extract/wc3casc.cpp" \
    -I"$TP/CascLib/src" -I"$TP/CascLib/deps" \
    -L"$TP/CascLib/build" -lcasc -lz -lpthread \
    -Wl,-rpath,"$TP/CascLib/build" -o "$TP/wc3casc"

# The upstream list names the English locale. Reuse its relative paths with
# the selected locale, without changing filenames that happen to contain enus.
# Existence and compatibility of individual localized files still depend on
# the installed game; the extraction log records every missing name.
python3 - "$HERE/tools/casc-extract/extract-names.txt" "$STAGE/extract-names.txt" "$LOCALE" <<'PY'
from pathlib import Path
import sys
src, dest, locale = sys.argv[1:]
text = Path(src).read_text(encoding='utf-8')
text = text.replace('_locales\\enus.w3mod:', '_locales\\' + locale.lower() + '.w3mod:')
Path(dest).write_text(text, encoding='utf-8')
PY

# Current versions of WC3 can store the same sounds as OGG files rather than
# the FLAC names present in the old upstream list. Enumerate this particular
# local CASC storage, then select only the base and requested locale layers.
# The discovered list and the enumeration output stay in the private stage.
printf '%s\n' 'Enumerating locally installed audio names...'
"$TP/wc3casc" list "$WC3" "$STAGE/casc-names.txt" >"$STAGE/casc-list.log" 2>&1
if [ ! -s "$STAGE/casc-names.txt" ]; then
    printf 'CASC listing is empty; see %s\n' "$STAGE/casc-list.log" >&2
    exit 1
fi
python3 "$HERE/scripts/audio-manifest.py" "$STAGE/casc-names.txt" \
    "$HERE/tools/casc-extract/extract-names.txt" "$STAGE/audio-names.txt" \
    --locale "$LOCALE" --include-all
cat "$STAGE/audio-names.txt" >> "$STAGE/extract-names.txt"

# Current CASC installations may store classic terrain cliffs as DDS files
# absent from the pinned legacy list. Select only safe base-layer cliff names.
python3 "$HERE/scripts/select-terrain-manifest.py" "$STAGE/casc-names.txt" \
    "$STAGE/terrain-names.txt"
python3 - "$STAGE/extract-names.txt" "$STAGE/terrain-names.txt" <<'PY'
from pathlib import Path
import sys
manifest, terrain = map(Path, sys.argv[1:])
canonical = lambda value: value.replace('/', '\\').lower()
text = manifest.read_text(encoding='utf-8')
existing = {canonical(name) for name in text.splitlines()}
with manifest.open('a', encoding='utf-8', newline='\n') as out:
    if text and not text.endswith(('\n', '\r')):
        out.write('\n')
    for name in terrain.read_text(encoding='utf-8').splitlines():
        key = canonical(name)
        if key not in existing:
            out.write(name + '\n')
            existing.add(key)
PY

# Failed optional names can be normal on some editions; retain diagnostics.
"$TP/wc3casc" extract-list "$WC3" \
    "$STAGE/extract-names.txt" "$STAGE/extracted" 2>&1 | tee "$STAGE/extraction.log"
# The extractor reports per-file failures but returns success overall. Count
# selected and actually extracted audio before the converter removes sources.
python3 - "$STAGE/audio-names.txt" "$STAGE/extracted" "$STAGE/audio-discovery.json" <<'PY'
import json, pathlib, sys
names, root, output = map(pathlib.Path, sys.argv[1:])
selected = {'ogg': 0, 'mp3': 0}
extracted = {'ogg': 0, 'mp3': 0}
for name in names.read_text(encoding='utf-8').splitlines():
    if not name:
        continue
    parts = name.replace('\\', '/').replace(':', '/').split('/')
    if any(part in ('', '.', '..') for part in parts):
        raise SystemExit('Unsafe extracted audio path in generated manifest.')
    extension = pathlib.Path(parts[-1]).suffix.lower().lstrip('.')
    if extension not in selected:
        raise SystemExit('Unexpected extracted audio extension in generated manifest.')
    selected[extension] += 1
    file = root.joinpath(*parts)
    if file.is_file() and file.stat().st_size:
        extracted[extension] += 1
data = {f'{ext}_{kind}': values[ext] for kind, values in [('selected', selected), ('extracted', extracted)] for ext in ('ogg', 'mp3')}
with output.open('x', encoding='utf-8') as stream:
    json.dump(data, stream, ensure_ascii=False)
    stream.write('\n')
for ext in ('ogg', 'mp3'):
    print(f'{ext.upper()} listed/selected: {selected[ext]}; extracted: {extracted[ext]}')
    if extracted[ext] < selected[ext]:
        print(f'WARNING: {selected[ext] - extracted[ext]} listed {ext.upper()} files could not be extracted; see extraction.log.')
PY
# Run on the newly created stage only. The helper removes each original OGG
# only after a successful validated WAV conversion; failure stops preparation.
python3 - "$STAGE/extracted" <<'PY'
from pathlib import Path
import sys
root = Path(sys.argv[1])
if root.is_symlink() or not root.is_dir() or root.name != 'extracted' or not root.parent.name.endswith('.stage'):
    raise SystemExit('Refusing to mark an unexpected extraction stage: ' + str(root))
with (root / '.wc3-audio-conversion-stage').open('x', encoding='ascii', newline='\n') as marker:
    marker.write('wc3-fresh-extracted-stage-v1\n')
PY
python3 "$HERE/scripts/convert-extracted-audio.py" "$STAGE/extracted" \
    --locale "$LOCALE" --remove-source
python3 - "$STAGE/extracted/.wc3-audio-conversion.json" "$STAGE/audio-conversion.json" <<'PY'
from pathlib import Path
import shutil, sys
src, dst = map(Path, sys.argv[1:])
with src.open('rb') as input_file, dst.open('xb') as output_file:
    shutil.copyfileobj(input_file, output_file)
PY
rm -- "$STAGE/extracted/.wc3-audio-conversion-stage" "$STAGE/extracted/.wc3-audio-conversion.json"
python3 "$HERE/scripts/make-mirror.py" "$STAGE/extracted" "$OUT"

# In WC3 3.0.1 the classic cinematic layout can reference an HD-layer DDS.
# Supply just this optional art only when the merged base/locale mirror has
# neither competing BLP nor DDS; keep the original installation read-only.
python3 "$HERE/scripts/prepare-cinematic-fallback.py" "$WC3" "$OUT" "$TP/wc3casc" "$STAGE"

# A successful extractor exit alone is not sufficient: it reports individual
# missing entries but can still exit zero. These are a minimum, not a proof
# that every campaign, voice, map, language or resource works.
python3 - "$OUT" <<'PY'
from pathlib import Path
import sys
root = Path(sys.argv[1])
required = [
    'b64.index.txt',
    'ui/framedef/framedef.toc',
    'ui/framedef/glue/battlenetmain.fdf',
    'ui/framedef/globalstrings.fdf',
    'campaign/classic/roc/human01.w3m',
]
missing = [p for p in required if not (root / p).is_file() or (p != 'b64.index.txt' and not (root / p).stat().st_size)]
if missing:
    raise SystemExit('Mirror appears incomplete; missing or empty: ' + ', '.join(missing) + '\nSee the staging extraction.log; use a fresh output directory to retry.')
PY
printf '\nPrepared mirror: %s\n' "$OUT"
printf 'Staging files and extraction log (not needed by the browser): %s\n' "$STAGE"
printf 'Select only the mirror folder above in the browser. Keep the staging folder until you have confirmed the game works.\n'
printf 'The minimal checks do not guarantee that all resources were extracted.\n'
