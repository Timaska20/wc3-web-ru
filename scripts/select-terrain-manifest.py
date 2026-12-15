#!/usr/bin/env python3
"""Select base-layer cliff DDS names from a local `wc3casc list` output.

Output is a fresh, deterministic extract-list manifest; it contains names only.
No game resources are opened, extracted, overwritten, or uploaded.
"""
import argparse
import os
from pathlib import Path
import re
import sys

BASE = 'war3.w3mod:'
PREFIX = BASE + 'terrainart\\'
SAFE_COMPONENT = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]*\Z', re.ASCII)
RESERVED = {'con', 'prn', 'aux', 'nul', *(f'com{i}' for i in range(1, 10)),
            *(f'lpt{i}' for i in range(1, 10))}
MAX_NAMES = 20000


def normalize(name):
    return name.replace('/', '\\').lower()


def is_safe_relative(name):
    """Reject names that can escape the extraction root or collide on Windows."""
    parts = name.split('\\')
    for part in parts:
        if (not SAFE_COMPONENT.fullmatch(part) or part in ('.', '..') or
                part.endswith('.') or part.split('.', 1)[0].lower() in RESERVED or
                part.lower().endswith('.w3mod')):
            return False
    return True


def select_names(listing):
    found = {}
    duplicates = 0
    with Path(listing).open(encoding='utf-8', errors='strict') as stream:
        for line in stream:
            size, sep, raw = line.rstrip('\r\n').partition('\t')
            if not sep or not size.isascii() or not size.isdigit():
                continue
            canonical = normalize(raw)
            if not canonical.startswith(PREFIX):
                continue
            tail = canonical[len(BASE):]
            filename = tail.rsplit('\\', 1)[-1]
            if not filename.endswith('.dds') or 'cliff' not in filename:
                continue
            if not is_safe_relative(tail):
                raise ValueError('Unsafe matching terrain path in CASC listing: ' + repr(raw))
            # Keep an exact name from CASC but canonicalise separators for the
            # extractor; deterministic case-insensitive deduplication prevents
            # collisions in the lowercase resource mirror.
            output_name = raw.replace('/', '\\')
            if canonical in found:
                duplicates += 1
                found[canonical] = min(found[canonical], output_name)
            else:
                found[canonical] = output_name
                if len(found) > MAX_NAMES:
                    raise ValueError('Too many terrain names in CASC listing')
    return [found[key] for key in sorted(found)], duplicates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('casc_list', type=Path, help='local wc3casc list output')
    parser.add_argument('output', type=Path, help='new extract-list manifest (never overwritten)')
    args = parser.parse_args()
    names, duplicates = select_names(args.casc_list)
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as stream:
            stream.writelines(name + '\n' for name in names)
    except BaseException:
        try:
            os.unlink(args.output)
        except OSError:
            pass
        raise
    print(f'Selected base cliff DDS: {len(names)}; duplicates ignored: {duplicates}')
    if not names:
        print('WARNING: no base-layer cliff DDS names were listed; this may be an older game version.', file=sys.stderr)
    print('Manifest:', args.output)


if __name__ == '__main__':
    try:
        main()
    except (OSError, UnicodeError, ValueError) as exc:
        print('Terrain selection failed:', exc, file=sys.stderr)
        sys.exit(1)
