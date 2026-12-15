#!/usr/bin/env python3
"""Read-only name comparison of a CASC listing, an existing mirror and an external fallback list.

This intentionally does not bundle any third-party list. A CASC directory listing
may contain remote/unavailable files; matching names do not establish that bytes
can be extracted, are compatible, or are required by the current game.
"""
import argparse
from collections import Counter
from pathlib import Path
import os
import sys

GROUPS = ('base', 'deprecated', 'ruRU', 'DE', 'HD')
FORMATS = ('.mdx', '.mdl', '.dds', '.blp', '.fdf', '.txt', '.ogg', '.wav', '.flac', '.mp3', '.w3m', '.w3x')
LAYER_PREFIX = {
    '_deprecated.w3mod:': 'deprecated', '_locales\\ruru.w3mod:': 'ruRU',
    '_de.w3mod:': 'DE', '_hd.w3mod:': 'HD',
}


def normalize_name(name):
    return name.strip().replace('/', '\\').lower()


def classify(name):
    name = normalize_name(name)
    prefix = 'war3.w3mod:'
    if not name.startswith(prefix):
        return None
    suffix = name[len(prefix):]
    for layer, group in LAYER_PREFIX.items():
        if suffix.startswith(layer):
            return group, suffix[len(layer):].replace('\\', '/')
    if suffix.startswith('_locales\\') or '.w3mod:' in suffix:
        return None
    return 'base', suffix.replace('\\', '/')


def mirror_files(root):
    files = set()
    for parent, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d != '.wc3-build' and not os.path.islink(os.path.join(parent, d))]
        for name in names:
            path = Path(parent) / name
            if path.is_file() and path.stat().st_size:
                files.add(path.relative_to(root).as_posix().lower())
    return files


def has_equivalent(rel, files):
    """Name-only heuristic: loader/converter can map these; not an integrity check."""
    if rel in files:
        return 'exact'
    suffix = Path(rel).suffix
    other = {'.ogg': ('.wav',), '.flac': ('.wav',), '.mdl': ('.mdx',), '.blp': ('.dds',)}.get(suffix, ())
    return 'alternate' if any(rel[:-len(suffix)] + ext in files for ext in other) else 'missing'


def compare(listing, mirror, fallback):
    if not listing.is_file() or not fallback.is_file() or not mirror.is_dir():
        raise ValueError('Укажите существующие: CASC-список, папку ресурсов и файл списка Toolkit.')
    files = mirror_files(mirror)
    candidate_names = {g: set() for g in GROUPS}
    by_format = {g: Counter() for g in GROUPS}
    with listing.open(encoding='utf-8', errors='strict') as source:
        for line in source:
            _, sep, name = line.rstrip('\r\n').partition('\t')
            parsed = classify(name) if sep else None
            if not parsed:
                continue
            group, rel = parsed
            if not rel or rel in candidate_names[group]:
                continue
            candidate_names[group].add(rel)
            ext = Path(rel).suffix
            by_format[group][ext if ext in FORMATS else 'другое'] += 1
    fallbacks = set()
    for line in fallback.read_text(encoding='utf-8-sig').splitlines():
        name = line.strip().replace('\\', '/').lower()
        if name and not name.startswith('#'):
            fallbacks.add(name)
    totals = Counter()
    examples = []
    for name in sorted(fallbacks):
        layer, sep, relative = name.partition('/')
        group = {'_de.w3mod': 'DE', '_hd.w3mod': 'HD'}.get(layer)
        if not sep or group is None:
            totals['неизвестный слой'] += 1
            continue
        if relative not in candidate_names[group]:
            totals['нет имени в CASC-списке'] += 1
            continue
        if name in files:
            totals['имя в CASC; в папке с путём слоя'] += 1
        elif relative in files:
            totals['имя в CASC; в папке только без слоя'] += 1
        else:
            totals['имя в CASC; в папке нет обоих путей'] += 1
            if len(examples) < 10:
                examples.append(name)
    print('Список CASC:', listing)
    print('Папка ресурсов:', mirror)
    print('Список Toolkit:', fallback)
    print('В папке найдено непустых файлов:', len(files))
    print('\nИмена в CASC-списке по слоям (не гарантия локальной доступности):')
    for group in GROUPS:
        pairs = ', '.join(f'{ext}={count}' for ext, count in by_format[group].most_common(8))
        print(f'  {group}: {len(candidate_names[group])}' + (f' ({pairs})' if pairs else ''))
    print('\nСовпадения имён базовых и русских файлов с готовой папкой:')
    for group in ('base', 'deprecated', 'ruRU'):
        counts = Counter(has_equivalent(name, files) for name in candidate_names[group])
        print(f'  {group}: точные={counts["exact"]}, с другим расширением={counts["alternate"]}, не найдены={counts["missing"]}')
    print('\nЯвные кандидаты Toolkit для запасных DE/HD ресурсов:', len(fallbacks))
    for label in ('имя в CASC; в папке с путём слоя', 'имя в CASC; в папке только без слоя',
                  'имя в CASC; в папке нет обоих путей', 'нет имени в CASC-списке', 'неизвестный слой'):
        print(' ', label + ':', totals[label])
    if examples:
        print('  Примеры имён без совпадения в папке (не более 10):')
        for name in examples:
            print('   ', name)
    print('\nВажно: совпадение имён и расширений не проверяет содержимое файлов, версию, доступность CASC или необходимость ресурса.')
    print('Некоторые имена из CASC могут быть доступны только онлайн; WAV/MDX и DDS считаются только возможными аналогами.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('listing', type=Path)
    parser.add_argument('mirror', type=Path)
    parser.add_argument('fallback', type=Path)
    args = parser.parse_args()
    try:
        compare(args.listing.expanduser(), args.mirror.expanduser(), args.fallback.expanduser())
    except (OSError, UnicodeError, ValueError) as exc:
        parser.exit(1, f'Ошибка сравнения: {exc}\n')


if __name__ == '__main__':
    main()
