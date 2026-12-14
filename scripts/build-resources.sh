#!/usr/bin/env bash
# Build a new private Russian resource mirror from an existing installation.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
if [ "$#" -ne 2 ]; then
    printf 'Использование: %s <папка Warcraft III> <новая папка результата>\n' "$0" >&2
    exit 2
fi
INSTALL="$1"
requested_output="$2"

missing=()
for tool in git make cmake g++ cc python3 ffmpeg ffprobe; do
    command -v "$tool" >/dev/null 2>&1 || missing+=("$tool")
done
if (( ${#missing[@]} )); then
    printf 'Не найдены инструменты: %s\n' "${missing[*]}" >&2
    printf '%s\n' 'В Ubuntu/WSL установите их командой:' 'sudo apt update && sudo apt install -y git make cmake g++ python3 zlib1g-dev curl ffmpeg' >&2
    exit 1
fi

# Canonicalize before creating anything; reject existing destinations and any
# output inside the installed game, even through a symlinked parent.
OUTPUT="$(python3 - "$INSTALL" "$requested_output" <<'PY'
import os, pathlib, sys
install = pathlib.Path(sys.argv[1]).expanduser().resolve()
out_arg = pathlib.Path(sys.argv[2]).expanduser().absolute()
parent = out_arg.parent.resolve(strict=True)
out = parent / out_arg.name
if not (install / '.build.info').is_file() or not (install / 'Data').is_dir():
    raise SystemExit('Не найдены .build.info и Data/ в указанной установке игры.')
if not parent.is_dir():
    raise SystemExit('Родительская папка результата не существует.')
if os.path.lexists(out):
    raise SystemExit('Папка результата уже существует; выберите новое имя.')
if out == install or install in out.parents or out in install.parents:
    raise SystemExit('Результат должен находиться вне папки игры и её родителей.')
for directory in (parent, *parent.parents):
    if (directory / '.build.info').is_file() and (directory / 'Data').is_dir():
        raise SystemExit('Результат нельзя создавать внутри установки игры.')
print(out)
PY
)"
PARENT="$(dirname "$OUTPUT")"
WORK="$(mktemp -d "$PARENT/.wc3-build.XXXXXXXX")"
success=0
finish() {
    rc=$?
    trap - EXIT
    if [ "$success" = 1 ]; then
        if ! rm -rf -- "$WORK"; then
            printf 'Готовый результат сохранён, но временную папку удалить не удалось: %s\n' "$WORK" >&2
        fi
    else
        printf '\nСборка не завершена. Временные данные и журналы сохранены: %s\n' "$WORK" >&2
        if [ -f "$WORK/prepare.log" ]; then printf 'Журнал подготовки: %s\n' "$WORK/prepare.log" >&2; fi
        if [ -f "$WORK/raw.stage/extraction.log" ]; then printf 'Журнал извлечения: %s\n' "$WORK/raw.stage/extraction.log" >&2; fi
    fi
    exit "$rc"
}
trap finish EXIT

printf 'Результат: %s\nВременная папка: %s\n' "$OUTPUT" "$WORK"
printf '%s\n' 'Потребуется место для нескольких копий ресурсов; ориентируйтесь минимум на 9–12 ГБ, фактический размер зависит от игры.'
printf '%s\n' 'Будет предпринята экспериментальная конвертация моделей; для отдельных моделей может быть потеряна интенсивность теней источников света.'

if ! command -v cargo >/dev/null 2>&1 && [ -f "$HOME/.cargo/env" ]; then
    # shellcheck disable=SC1090
    . "$HOME/.cargo/env"
fi
if ! command -v cargo >/dev/null 2>&1; then
    if ! command -v curl >/dev/null 2>&1; then
        printf '%s\n' 'Для установки Rust нужен curl: sudo apt install -y curl' >&2
        exit 1
    fi
    printf '%s\n' 'Cargo не найден. Устанавливается официальный rustup minimal в домашний каталог пользователя.'
    curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs -o "$WORK/rustup-init.sh"
    sh "$WORK/rustup-init.sh" -y --profile minimal --default-toolchain stable
    # shellcheck disable=SC1090
    . "$HOME/.cargo/env"
fi
command -v rustc >/dev/null 2>&1 || { printf '%s\n' 'Не найден rustc. Установите стабильный Rust через rustup.' >&2; exit 1; }
rust_version="$(rustc --version)"
python3 - "$rust_version" <<'PY'
import re, sys
m = re.match(r'rustc\s+(\d+)\.(\d+)', sys.argv[1])
if not m or tuple(map(int, m.groups())) < (1, 88):
    raise SystemExit('Нужен Rust 1.88 или новее. Обновите установленный toolchain через rustup.')
PY
printf '%s\n' 'Сборка конвертера моделей (cargo --locked)...'
CARGO_TARGET_DIR="$WORK/cargo-target" cargo build --manifest-path "$HERE/tools/mdx-convert/Cargo.toml" --locked --release --jobs 2 >"$WORK/cargo.log" 2>&1 || {
    printf 'Ошибка сборки конвертера. Журнал: %s\n' "$WORK/cargo.log" >&2
    exit 1
}
CONVERTER="$WORK/cargo-target/release/wc3-mdx-convert"
if [ ! -x "$CONVERTER" ]; then printf 'Конвертер не создан: %s\n' "$CONVERTER" >&2; exit 1; fi

printf '%s\n' 'Извлечение ruRU и базовых ресурсов; полный журнал сохраняется локально. Это может занять время.'
WC3_LOCALE=ruRU bash "$HERE/scripts/prepare-data.sh" "$INSTALL" "$WORK/raw" 2>&1 | tee "$WORK/prepare.log" | python3 -u -c '
import os, re, select, sys, time
pending = b""
next_notice = time.monotonic() + 15
pattern = re.compile(r"(?:^\s*\.\.\.\s+\d+\s+files|^extract-list done:|^mirror:|^Audio converted/processed:|^\[\s*\d+%\])")
while True:
    ready, _, _ = select.select([sys.stdin.buffer], [], [], max(0, next_notice-time.monotonic()))
    if ready:
        chunk = os.read(sys.stdin.fileno(), 65536)
        if not chunk:
            break
        pending += chunk
        lines = pending.split(b"\n"); pending = lines.pop()
        for raw in lines:
            line = raw.decode("utf-8", "replace")
            if pattern.search(line):
                print(line, flush=True)
                next_notice = time.monotonic() + 15
        if len(pending) > 1048576:
            pending = pending[-1048576:]
    if time.monotonic() >= next_notice:
        print("Подготовка продолжается; полный журнал записывается...", flush=True)
        next_notice = time.monotonic() + 15
' || {
    printf 'Ошибка подготовки. Журнал: %s\n' "$WORK/prepare.log" >&2
    tail -n 15 "$WORK/prepare.log" >&2 || true
    exit 1
}
printf '%s\n' 'Подготовка таблиц кампаний...'
python3 "$HERE/scripts/generate-campaign-tables.py" "$WORK/raw" >"$WORK/campaign.log" 2>&1 || {
    cat "$WORK/campaign.log" >&2
    exit 1
}
cat "$WORK/campaign.log"

printf '%s\n' 'Конвертация моделей в новую папку; это экспериментальная операция.'
python3 "$HERE/scripts/convert-mirror-models.py" "$WORK/raw" "$WORK/result" \
    --converter "$CONVERTER" >"$WORK/models.log" 2>&1 || {
    tail -n 20 "$WORK/models.log" >&2 || true
    printf 'Журнал моделей: %s\n' "$WORK/models.log" >&2
    exit 1
}
cat "$WORK/models.log"

# Retain the complete extraction log and a compact diagnostic summary in the
# result. The user-provided input is never edited or published.
python3 - "$WORK/raw.stage/extraction.log" "$WORK/raw.stage/audio-conversion.json" "$WORK/raw.stage/audio-discovery.json" "$WORK/result" <<'PY'
import json, os, pathlib, shutil, sys
log = pathlib.Path(sys.argv[1]); audio_report = pathlib.Path(sys.argv[2]); discovery_report = pathlib.Path(sys.argv[3]); root = pathlib.Path(sys.argv[4]); dest = root / '.wc3-build'
if not log.is_file(): raise SystemExit('Не найден полный журнал извлечения: ' + str(log))
if not audio_report.is_file(): raise SystemExit('Не найден отчёт преобразования звука: ' + str(audio_report))
if not discovery_report.is_file(): raise SystemExit('Не найден отчёт поиска звука: ' + str(discovery_report))
dest.mkdir(mode=0o700)
with log.open('rb') as src, (dest / 'extraction.log').open('xb') as target:
    shutil.copyfileobj(src, target)
os.chmod(dest / 'extraction.log', 0o600)
with audio_report.open('rb') as src, (dest / 'audio-conversion.json').open('xb') as target:
    shutil.copyfileobj(src, target)
os.chmod(dest / 'audio-conversion.json', 0o600)
with discovery_report.open('rb') as src, (dest / 'audio-discovery.json').open('xb') as target:
    shutil.copyfileobj(src, target)
os.chmod(dest / 'audio-discovery.json', 0o600)
discovery = json.loads(discovery_report.read_text(encoding='utf-8'))
conversion = json.loads(audio_report.read_text(encoding='utf-8'))
selected = discovery['ogg_selected']; extracted = discovery['ogg_extracted']; converted = conversion['converted']
mp3_selected = discovery['mp3_selected']; mp3_extracted = discovery['mp3_extracted']
audio = [p for p in root.rglob('*') if p.is_file() and p.suffix.lower() in ('.flac', '.wav', '.mp3') and p.stat().st_size]
flac = sum(p.suffix.lower() == '.flac' for p in audio)
wav = sum(p.suffix.lower() == '.wav' for p in audio)
mp3 = sum(p.suffix.lower() == '.mp3' for p in audio)
click_candidates = [root / ('sound/interface/bigbuttonclick' + ext) for ext in ('.flac', '.wav')]
click_ok = any(p.is_file() and p.stat().st_size > 0 for p in click_candidates)
report = json.loads((root / '.mdx-conversion-report.json').read_text(encoding='utf-8'))
counts = report['counts']; unchanged = counts['unchanged']
messages = [f'OGG найдено и выбрано: {selected}',
            f'OGG извлечено: {extracted}',
            f'WAV преобразовано: {converted}',
            f'MP3 найдено и выбрано: {mp3_selected}',
            f'MP3 извлечено: {mp3_extracted}',
            f'Непустых FLAC: {flac}',
            f'Непустых WAV: {wav}',
            f'Непустых MP3: {mp3}',
            'sound/interface/bigbuttonclick (.flac или .wav): ' + ('найден' if click_ok else 'отсутствует или пуст'),
            f'Непреобразованных моделей: {unchanged}',
            'Конвертация моделей экспериментальная; для некоторых моделей потеряна интенсивность теней источников света.']
if not (flac or wav or mp3) or not click_ok: messages.append('ПРЕДУПРЕЖДЕНИЕ: звук может не работать; проверьте extraction.log.')
if extracted < selected: messages.append(f'ПРЕДУПРЕЖДЕНИЕ: не извлечено OGG: {selected - extracted}; см. extraction.log.')
if mp3_extracted < mp3_selected: messages.append(f'ПРЕДУПРЕЖДЕНИЕ: не извлечено MP3: {mp3_selected - mp3_extracted}; см. extraction.log.')
if unchanged: messages.append('ПРЕДУПРЕЖДЕНИЕ: некоторые модели остались неподдерживаемыми; см. .mdx-conversion-report.json.')
text = '\n'.join(messages) + '\n'
(dest / 'summary.txt').write_text(text, encoding='utf-8')
os.chmod(dest / 'summary.txt', 0o600)
print(text, end='')
PY

# Publish only after all previous steps, with Linux atomic RENAME_NOREPLACE.
python3 - "$HERE/scripts/convert-mirror-models.py" "$WORK/result" "$OUTPUT" <<'PY'
import importlib.util, pathlib, sys
spec = importlib.util.spec_from_file_location('wc3_converter', sys.argv[1])
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
module.rename_directory_exclusive(pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]))
PY
success=1
printf '\nГотовая папка: %s\nЖурнал извлечения: %s/.wc3-build/extraction.log\n' "$OUTPUT" "$OUTPUT"
printf '%s\n' 'Импортируйте эту папку на сайте. Работа кампаний и графики не гарантирована.'
