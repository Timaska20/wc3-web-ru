#!/usr/bin/env python3
"""Convert extracted base and selected locale Ogg audio to PCM16 WAV locally.

This script never accesses the game installation.  It normally retains the
Ogg files; removal requires an explicit flag and a fresh-stage marker.  The
browser loader can then resolve requests for old .ogg/.flac paths to the
corresponding real .wav file without duplicating its contents.
"""
import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave

MARKER = '.wc3-audio-conversion-stage'
MARKER_CONTENT = 'wc3-fresh-extracted-stage-v1\n'
REPORT = '.wc3-audio-conversion.json'


def find_sources(root, locale):
    """Return base and selected locale OGG; never follow or traverse symlinks."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError('Extracted root must be an existing directory, not a symlink')
    base = root / 'war3.w3mod'
    if base.is_symlink() or not base.is_dir():
        raise ValueError('Expected extracted/war3.w3mod directory')
    selected = []
    seen = set()
    for directory, dirs, files in os.walk(base, followlinks=False):
        here = Path(directory)
        rel = here.relative_to(base)
        # Never traverse unselected HD/DE/other locale layers; refuse their
        # symlink entries too so no link can be used to redirect a selected path.
        for name in dirs + files:
            if (here / name).is_symlink():
                raise ValueError('Symlink in extracted tree: ' + str(here / name))
        if not rel.parts:
            dirs[:] = [d for d in dirs if not d.lower().endswith('.w3mod')]
        elif rel.parts[0].lower() == '_locales':
            if len(rel.parts) == 1:
                dirs[:] = [d for d in dirs if d.lower() == locale.lower() + '.w3mod']
            elif rel.parts[1].lower() != locale.lower() + '.w3mod':
                dirs[:] = []
                continue
        for name in files:
            path = here / name
            if path.suffix.lower() != '.ogg':
                continue
            if not path.is_file():
                raise ValueError('Not a regular audio file: ' + str(path))
            target = path.with_suffix('.wav')
            key = str(target.relative_to(base)).replace(os.sep, '/').casefold()
            if key in seen:
                raise ValueError('Conflicting case-insensitive output path: ' + key)
            seen.add(key)
            selected.append((path, target))
    return sorted(selected, key=lambda pair: str(pair[0]).casefold())


def audio_channels(probe, source):
    result = subprocess.run([probe, '-v', 'error', '-select_streams', 'a:0',
                             '-show_entries', 'stream=channels', '-of',
                             'default=noprint_wrappers=1:nokey=1', str(source)],
                            capture_output=True, text=True, errors='replace')
    if result.returncode:
        raise ValueError('ffprobe failed: ' + result.stderr.strip()[-1500:])
    try:
        channels = int(result.stdout.strip())
    except ValueError as exc:
        raise ValueError('ffprobe did not report one audio channel count') from exc
    if channels < 1 or channels > 64:
        raise ValueError('Invalid channel count: ' + str(channels))
    return channels


def validate_wav(path):
    with wave.open(str(path), 'rb') as data:
        if (data.getcomptype() != 'NONE' or data.getsampwidth() != 2 or
                data.getnchannels() not in (1, 2) or data.getframerate() < 1 or
                data.getnframes() < 1):
            raise ValueError('Output must be nonempty mono/stereo PCM16 WAV')
        if not data.readframes(1):
            raise ValueError('WAV contains no readable samples')


def write_report(root, report):
    with (root / REPORT).open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write('\n')


def convert_one(item, ffmpeg, ffprobe, base):
    source, target = item
    label = str(source.relative_to(base)).replace(os.sep, '/')
    if os.path.lexists(target):
        return {'path': label, 'status': 'failed', 'error': 'WAV output already exists; not overwritten'}
    temporary = None
    try:
        channels = audio_channels(ffprobe, source)
        fd, temporary = tempfile.mkstemp(prefix='.wc3-audio-', suffix='.wav', dir=target.parent)
        os.close(fd)
        args = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-xerror',
                '-y', '-threads', '1', '-i', str(source), '-map', '0:a:0', '-vn',
                '-sn', '-dn', '-map_metadata', '-1', '-c:a', 'pcm_s16le']
        if channels > 2:
            args += ['-ac', '2']
        args += ['-f', 'wav', temporary]
        result = subprocess.run(args, capture_output=True, text=True, errors='replace')
        if result.returncode:
            raise ValueError('ffmpeg failed: ' + result.stderr.strip()[-1500:])
        validate_wav(temporary)
        # Link commits the completed file atomically without replacing a target
        # that appeared after the initial existence check.
        os.link(temporary, target)
        return {'path': label, 'status': 'converted', 'source_channels': channels,
                'output_channels': min(channels, 2)}
    except (OSError, ValueError, wave.Error, EOFError) as exc:
        return {'path': label, 'status': 'failed', 'error': str(exc)}
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('root', type=Path, help='fresh extracted stage containing war3.w3mod')
    ap.add_argument('--locale', choices=('enUS', 'ruRU'), default='ruRU')
    ap.add_argument('--ffmpeg', default='ffmpeg')
    ap.add_argument('--ffprobe', default='ffprobe')
    ap.add_argument('--remove-source', action='store_true',
                    help='remove OGG only after every conversion succeeds; requires fresh-stage marker')
    args = ap.parse_args()
    root = args.root.expanduser().absolute()
    sources = find_sources(root, args.locale)
    marker = root / MARKER
    if args.remove_source:
        if (marker.is_symlink() or not marker.is_file() or root.name != 'extracted' or
                not root.parent.name.endswith('.stage') or marker.read_text(encoding='utf-8') != MARKER_CONTENT):
            raise ValueError('Removing OGG requires the fresh-stage marker in a *.stage/extracted directory')
    if os.path.lexists(root / REPORT):
        raise ValueError('Audio report already exists; select a fresh stage')
    if not sources:
        report = {'total': 0, 'converted': 0, 'failed': 0,
                  'removed_originals': False, 'files': []}
        write_report(root, report)
        print('WARNING: no base or selected-locale OGG files found; nothing was removed.')
        print('Audio report:', root / REPORT)
        return 0
    for tool in (args.ffmpeg, args.ffprobe):
        if not shutil.which(tool):
            raise ValueError('Required audio tool not found: ' + tool)
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(convert_one, source, args.ffmpeg, args.ffprobe, root / 'war3.w3mod')
                for source in sources]
        for index, job in enumerate(jobs, 1):
            results.append(job.result())
            if index % 250 == 0:
                print(f'Audio converted/processed: {index}/{len(jobs)}', flush=True)
    failures = [r for r in results if r['status'] != 'converted']
    report = {'total': len(results), 'converted': len(results) - len(failures),
              'failed': len(failures), 'removed_originals': False, 'files': results}
    if not failures and args.remove_source:
        for source, _ in sources:
            if source.is_symlink() or not source.is_file():
                raise ValueError('Source changed before cleanup: ' + str(source))
        for source, _ in sources:
            source.unlink()
        report['removed_originals'] = True
    write_report(root, report)
    print(f"Audio: {report['converted']} converted; {report['failed']} failed; "
          f"removed source OGG: {'yes' if report['removed_originals'] else 'no'}")
    print('Audio report:', root / REPORT)
    if failures:
        for row in failures[:10]:
            print('FAIL', row['path'] + ':', row['error'], file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as exc:
        raise SystemExit('Audio conversion failed: ' + str(exc))
