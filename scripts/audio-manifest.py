#!/usr/bin/env python3
"""Select actual base and locale audio names from a local CASC listing.

This selects names only; it never reads or extracts audio, changes the game,
or contacts the network.  Its output is suitable for wc3casc extract-list.
"""
import argparse
from collections import Counter
import os
from pathlib import Path
import re
import sys

BASE = 'war3.w3mod:'
OLD_LOCALE = 'war3.w3mod:_locales\\enus.w3mod:'


def canonical(name):
    """Normalize CASC separators and case for comparison, not for output."""
    return name.replace('/', '\\').lower()


def audio_key(name, locale, suffix):
    name = canonical(name)
    wanted_locale = BASE + '_locales\\' + locale.lower() + '.w3mod:'
    if name.startswith(wanted_locale):
        scope, rest = 'locale', name[len(wanted_locale):]
    elif name.startswith(BASE):
        scope, rest = 'base', name[len(BASE):]
    else:
        return None
    # Nested namespaces (_hd/_de/etc.), absolute paths, and traversal are not
    # equivalent to the base or selected locale layers.
    components = rest.split('\\')
    if (not rest.endswith(suffix) or ':' in rest or
            any(part in ('', '.', '..') for part in components) or
            components[0].startswith('_') or any(ord(c) < 32 for c in rest)):
        return None
    return (scope, rest[:-len(suffix)])


def select_names(casc_list, original_manifest, locale, include_all=False):
    if not re.fullmatch(r'[A-Za-z]{4}', locale):
        raise ValueError('Locale must be a four-letter code such as ruRU')
    expected = set()
    for line in original_manifest.read_text(encoding='utf-8').splitlines():
        name = canonical(line.strip())
        if name.startswith(OLD_LOCALE):
            name = BASE + '_locales\\' + locale.lower() + '.w3mod:' + name[len(OLD_LOCALE):]
        key = audio_key(name, locale, '.flac')
        if key:
            expected.add(key)

    found = {}
    duplicates = 0
    with casc_list.open(encoding='utf-8', errors='strict') as source:
        for line in source:
            size, separator, raw_name = line.rstrip('\r\n').partition('\t')
            if not separator or not size.isascii() or not size.isdigit():
                continue
            ogg_key = audio_key(raw_name, locale, '.ogg')
            mp3_key = audio_key(raw_name, locale, '.mp3') if include_all else None
            key = ogg_key or mp3_key
            extension = '.ogg' if ogg_key else '.mp3'
            if key is None or (not include_all and key not in expected):
                continue
            # Keep MP3 and OGG separately when they share the same stem: the
            # engine can request the original MP3 name directly.
            file_key = (*key, extension)
            if file_key in found:
                duplicates += 1
                # Different spelling of the same case-insensitive CASC path.
                # Select in a stable order and never write the name twice.
                found[file_key] = min(found[file_key], raw_name)
            else:
                found[file_key] = raw_name
                if len(found) > 20000:
                    raise ValueError('More than 20000 matching audio names; refusing oversized selection')
    counts = Counter(scope for scope, _ in expected)
    matched = Counter(scope for scope, path, ext in found if ext == '.ogg' and (scope, path) in expected)
    extra = Counter(scope for scope, path, ext in found if ext == '.ogg' and (scope, path) not in expected)
    mp3 = Counter(scope for scope, _, ext in found if ext == '.mp3')
    stats = {'expected': dict(counts), 'matched': dict(matched),
             'missing': {scope: counts[scope] - matched[scope] for scope in ('base', 'locale')},
             'additional': dict(extra), 'selected_mp3': dict(mp3), 'duplicate_matches': duplicates}
    return sorted(found.values(), key=lambda name: (canonical(name), name)), stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('casc_list', type=Path, help='output of wc3casc list')
    parser.add_argument('original_manifest', type=Path, help='pinned extract-names.txt')
    parser.add_argument('output', type=Path, help='new manifest, never overwritten')
    parser.add_argument('--locale', default='ruRU')
    parser.add_argument('--include-all', action='store_true', help='include all base/locale OGG and MP3 names beyond the old FLAC manifest')
    args = parser.parse_args()
    names, stats = select_names(args.casc_list, args.original_manifest, args.locale, args.include_all)
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as output:
            for name in names:
                output.write(name + '\n')
    except BaseException:
        try:
            os.unlink(args.output)
        except OSError:
            pass
        raise
    print('Expected:', stats['expected'])
    print('Matched:', stats['matched'])
    print('Missing:', stats['missing'])
    print('Additional:', stats['additional'])
    print('Selected MP3:', stats['selected_mp3'])
    print('Duplicate names ignored:', stats['duplicate_matches'])
    print('Audio manifest:', args.output)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, UnicodeError, ValueError) as exc:
        print('Audio manifest failed:', exc, file=sys.stderr)
        raise SystemExit(1)
