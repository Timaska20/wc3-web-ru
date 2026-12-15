#!/usr/bin/env python3
"""Add missing base cliff textures to an existing private browser mirror.

Run beside select-terrain-manifest.py, passing the original game directory,
the existing resource mirror, and a built wc3casc executable. Existing files
are never replaced. Identical files are skipped; differing files stop the run.
Directories may be created during preflight. An I/O failure during installation
may leave some files already added; rerun to continue safely. The game directory
is read-only. Select the updated folder again in the site.
"""
import argparse
import hashlib
import importlib.util
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

SPEC = importlib.util.spec_from_file_location('terrain_selector', Path(__file__).with_name('select-terrain-manifest.py'))
selector = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(selector)


def digest_fd(fd):
    digest = hashlib.sha256()
    while True:
        data = os.read(fd, 1024 * 1024)
        if not data:
            return digest.digest()
        digest.update(data)


def open_directory(parent, component):
    try:
        os.mkdir(component, mode=0o700, dir_fd=parent)
    except FileExistsError:
        pass
    return os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)


def target_directory(root_fd, parts):
    fd = os.dup(root_fd)
    try:
        for part in parts:
            child = open_directory(fd, part)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    parser.add_argument('mirror', type=Path)
    parser.add_argument('--extractor', type=Path,
                        default=Path(__file__).resolve().parents[1] / 'third_party' / 'wc3casc')
    args = parser.parse_args()
    args.mirror = args.mirror.expanduser().absolute()
    if args.mirror.is_symlink() or not args.mirror.is_dir():
        raise ValueError('Mirror must be an existing, non-symlink directory')
    user_home = Path.home().resolve(strict=True)
    try:
        mirror_parts = args.mirror.relative_to(user_home).parts
    except ValueError:
        raise ValueError('Mirror must be a user-owned directory inside HOME')
    if not mirror_parts or any(part in ('.', '..') for part in mirror_parts):
        raise ValueError('Mirror must be a user-owned directory inside HOME')
    current = user_home
    for part in mirror_parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('Mirror path must not contain symlinks')
    mirror, game, extractor = (p.expanduser().resolve(strict=True) for p in (args.mirror, args.game, args.extractor))
    if user_home not in mirror.parents:
        raise ValueError('Mirror must resolve inside HOME')
    if mirror.stat().st_uid != os.getuid():
        raise ValueError('Mirror must be owned by the current user')
    if not (game / '.build.info').is_file() or not (game / 'Data').is_dir():
        raise ValueError('Game directory must contain .build.info and Data/')
    if game == mirror or game in mirror.parents or mirror in game.parents:
        raise ValueError('Mirror must be outside the game directory and its parent folders')
    if not extractor.is_file() or not os.access(extractor, os.X_OK):
        raise ValueError('wc3casc extractor must be an executable file')
    # Staging beside the mirror ensures atomic hard links stay on one filesystem.
    with tempfile.TemporaryDirectory(prefix='.wc3-cliffs-', dir=mirror.parent) as temp:
        temp = Path(temp)
        listing, manifest, extracted = temp / 'casc-list.txt', temp / 'terrain-names.txt', temp / 'extracted'
        listed = subprocess.run([str(extractor), 'list', str(game), str(listing)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if listed.returncode:
            raise ValueError('CASC listing failed: ' + listed.stderr.strip()[-1000:])
        names, _ = selector.select_names(listing)
        if not names:
            raise ValueError('No base-layer cliff DDS names found')
        manifest.write_text(''.join(n + '\n' for n in names), encoding='utf-8')
        result = subprocess.run([str(extractor), 'extract-list', str(game), str(manifest), str(extracted)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if result.returncode:
            raise ValueError('CASC extraction failed: ' + result.stderr.strip()[-1000:])
        files = []
        for name in names:
            rel = name[len(selector.BASE):].replace('\\', '/')
            source = extracted.joinpath(*name.replace(':', '/').replace('\\', '/').split('/'))
            if not source.is_file() or source.is_symlink() or source.stat().st_size < 128:
                raise ValueError('Listed cliff DDS missing or too short after extraction: ' + rel)
            with source.open('rb') as stream:
                if stream.read(4) != b'DDS ':
                    raise ValueError('Extracted texture lacks DDS signature: ' + rel)
            with source.open('rb') as stream:
                checksum = digest_fd(stream.fileno())
            files.append((source, rel.lower().split('/'), checksum))
        root_fd = os.open(mirror, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            pending, same = [], 0
            # Preflight every destination before installing any new file.
            for source, parts, checksum in files:
                directory = target_directory(root_fd, parts[:-1])
                try:
                    try:
                        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
                    except FileNotFoundError:
                        pending.append((source, parts))
                        continue
                    try:
                        if not stat.S_ISREG(os.fstat(fd).st_mode) or digest_fd(fd) != checksum:
                            raise ValueError('Existing destination differs; no files changed: ' + '/'.join(parts))
                        same += 1
                    finally:
                        os.close(fd)
                finally:
                    os.close(directory)
            installed = 0
            for source, parts in pending:
                directory = target_directory(root_fd, parts[:-1])
                try:
                    # link() refuses an existing destination and installs a fully
                    # extracted file atomically. A retry skips identical files.
                    os.link(source, parts[-1], dst_dir_fd=directory, follow_symlinks=False)
                    installed += 1
                finally:
                    os.close(directory)
        finally:
            os.close(root_fd)
    print(f'Cliff DDS selected: {len(names)}; added: {installed}; already identical: {same}')
    print('Choose this same resource folder again on the website to refresh browser storage.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, UnicodeError, ValueError) as exc:
        print('Cliff restore failed:', exc, file=sys.stderr)
        sys.exit(1)
