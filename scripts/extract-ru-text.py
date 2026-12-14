#!/usr/bin/env python3
"""Extract a small, private diagnostic archive of Russian locale text.

Uses the existing wc3casc extract command once per file, so even older
extractors cannot accidentally include output from a failed extraction. The
game installation and any existing mirror are read only.
"""
import argparse
import os
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent.parent
PREFIX = 'war3.w3mod:_locales\\enus.w3mod:'
RU_PREFIX = 'war3.w3mod:_locales\\ruru.w3mod:'
SUFFIXES = ('.txt', '.fdf', '.srt')


def candidates(manifest):
    found = {}
    for line in manifest.read_text(encoding='utf-8').splitlines():
        if not line.startswith(PREFIX) or not line.lower().endswith(SUFFIXES):
            continue
        relative = line[len(PREFIX):].replace('\\', '/').lower()
        path = PurePosixPath(relative)
        if not relative or path.is_absolute() or any(part in ('', '.', '..') for part in relative.split('/')):
            raise ValueError('Unsafe path in manifest: ' + relative)
        if relative in found:
            raise ValueError('Duplicate path in manifest: ' + relative)
        found[relative] = RU_PREFIX + line[len(PREFIX):]
    if not found:
        raise ValueError('No locale text entries found in manifest.')
    return found


def main():
    ap = argparse.ArgumentParser(description='Extract Russian text into a new private diagnostic ZIP.')
    ap.add_argument('install', type=Path, help='installation directory containing .build.info and Data/')
    ap.add_argument('--extractor', type=Path, default=ROOT / 'third_party/wc3casc')
    ap.add_argument('--manifest', type=Path, default=ROOT / 'tools/casc-extract/extract-names.txt')
    ap.add_argument('--output', type=Path, help='new ZIP path; existing files are never overwritten')
    args = ap.parse_args()
    install = args.install.expanduser().resolve()
    extractor = args.extractor.expanduser().resolve()
    if not (install / '.build.info').is_file() or not (install / 'Data').is_dir():
        ap.error('installation must contain .build.info and Data/')
    if not extractor.is_file():
        ap.error('extractor not found: ' + str(extractor))
    archive = None
    if args.output is not None:
        output_path = args.output.expanduser().absolute()
        parent = output_path.parent.resolve()
        if not parent.is_dir():
            ap.error('ZIP parent directory does not exist: ' + str(parent))
        if parent == install or install in parent.parents:
            ap.error('ZIP must be outside the game installation')
        archive = parent / output_path.name
        if os.path.lexists(archive):
            ap.error('ZIP already exists: ' + str(archive))
    try:
        entries = candidates(args.manifest)
    except (ValueError, OSError) as exc:
        ap.error(str(exc))

    output = Path(tempfile.mkdtemp(prefix='wc3-ru-text-', dir=Path.home()))
    files_dir = output / 'files'
    files_dir.mkdir(mode=0o700)
    accepted = []
    failed = 0
    with (output / 'extract.log').open('w', encoding='utf-8') as log:
        for number, (relative, name) in enumerate(sorted(entries.items()), 1):
            dest = files_dir.joinpath(*PurePosixPath(relative).parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                result = subprocess.run([str(extractor), 'extract', str(install), name, str(dest)],
                                        capture_output=True, text=True, errors='replace')
                ok = result.returncode == 0 and dest.is_file() and dest.stat().st_size > 0
            except OSError as exc:
                ok = False
                result = None
                log.write('FAIL ' + relative + ': ' + str(exc) + '\n')
            if ok:
                accepted.append((relative, dest))
                log.write('OK ' + relative + '\n')
            else:
                failed += 1
                if result is not None:
                    detail = (result.stderr.strip() or 'empty output or extractor returned ' + str(result.returncode))
                    log.write('FAIL ' + relative + ': ' + detail + '\n')
                dest.unlink(missing_ok=True)
            print(f'[{number}/{len(entries)}] {relative}: {"OK" if ok else "FAIL"}', flush=True)

    if not accepted:
        print('No nonempty files were extracted. Log: ' + str(output / 'extract.log'))
        return 1
    if archive is None:
        archive = output / 'ru-text.zip'
    try:
        fd = os.open(archive, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except OSError as exc:
        print('Could not create ZIP (existing files were not replaced): ' + str(exc))
        print('Log: ' + str(output / 'extract.log'))
        return 1
    try:
        with os.fdopen(fd, 'wb') as stream:
            with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for relative, dest in accepted:
                    z.write(dest, relative)
    except Exception:
        archive.unlink(missing_ok=True)
        raise
    print(f'Extracted: {len(accepted)}; failed: {failed}')
    print('ZIP: ' + str(archive))
    print('Log: ' + str(output / 'extract.log'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
