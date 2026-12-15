#!/usr/bin/env python3
"""Add one missing cinematic background from a local Warcraft III installation.

The game is read-only; no existing resource is replaced. A competing BLP is
reported rather than shadowed. Rerunning skips an identical DDS. Browser copies
must be imported again after the mirror is changed.
"""
import argparse
import hashlib
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile

SOURCE = r'war3.w3mod:_hd.w3mod:ui\widgets\escmenu\default\cinematic-panel-background.dds'
DIRS = ('ui', 'widgets', 'escmenu', 'default')
TARGET = 'cinematic-panel-background.dds'
BLP = 'cinematic-panel-background.blp'
NOFOLLOW = os.O_NOFOLLOW | os.O_NONBLOCK


def open_directory(parent, component):
    # Browser import folds paths to lower case. Refuse a case-only alternate
    # instead of creating ambiguous trees on a case-sensitive filesystem.
    matching = [name for name in os.listdir(parent) if name.lower() == component]
    if matching and matching != [component]:
        raise ValueError('A case-variant directory already exists: ' + component)
    try:
        os.mkdir(component, 0o700, dir_fd=parent)
    except FileExistsError:
        pass
    return os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)


def digest_fd(fd):
    digest = hashlib.sha256()
    while True:
        data = os.read(fd, 1024 * 1024)
        if not data:
            return digest.digest()
        digest.update(data)


def validate_dds(path):
    """Validate DXT5 header and all declared mip payloads used by renderer."""
    with path.open('rb') as stream:
        head = stream.read(128)
    length = path.stat().st_size
    if len(head) != 128 or head[:4] != b'DDS ':
        raise ValueError('Extracted background is not a complete DDS header')
    header_size, flags, height, width = struct.unpack_from('<IIII', head, 4)
    pixel_size, pixel_flags = struct.unpack_from('<II', head, 76)
    if header_size != 124 or pixel_size != 32 or not pixel_flags & 4 or head[84:88] != b'DXT5':
        raise ValueError('Extracted DDS is not a supported DXT5 texture')
    if not (1 <= width <= 16384 and 1 <= height <= 16384):
        raise ValueError('DDS dimensions are invalid or too large')
    count = struct.unpack_from('<I', head, 28)[0] if flags & 0x20000 else 1
    count = count or 1
    if count > max(width, height).bit_length():
        raise ValueError('DDS mip count is invalid')
    need, w, h = 128, width, height
    for _ in range(count):
        need += ((w + 3) // 4) * ((h + 3) // 4) * 16
        w, h = max(1, w // 2), max(1, h // 2)
    if length < need:
        raise ValueError('DDS pixel data is truncated')
    return width, height


def validate_paths(game, mirror, extractor):
    home = Path.home().resolve(strict=True)
    mirror = mirror.expanduser().absolute()
    try:
        parts = mirror.relative_to(home).parts
    except ValueError:
        raise ValueError('Mirror must be an existing user-owned directory under HOME')
    if not parts or any(part in ('.', '..') for part in parts):
        raise ValueError('Mirror must be an existing user-owned directory under HOME')
    current = home
    for part in parts:
        current /= part
        if current.is_symlink():
            raise ValueError('Mirror path must not contain symlinks')
    mirror = mirror.resolve(strict=True)
    game = game.expanduser().resolve(strict=True)
    extractor = extractor.expanduser().resolve(strict=True)
    if home not in mirror.parents or not mirror.is_dir() or mirror.stat().st_uid != os.getuid():
        raise ValueError('Mirror must be an existing user-owned directory under HOME')
    if not (game / '.build.info').is_file() or not (game / 'Data').is_dir():
        raise ValueError('Game must contain .build.info and Data/')
    if game == mirror or game in mirror.parents or mirror in game.parents:
        raise ValueError('Mirror must be outside the game directory and its parent folders')
    if not extractor.is_file() or not os.access(extractor, os.X_OK):
        raise ValueError('Extractor must be an executable file')
    index = mirror / 'b64.index.txt'
    if index.is_symlink() or not index.is_file():
        raise ValueError('Mirror is missing the regular b64.index.txt file')
    return game, mirror, extractor


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    parser.add_argument('mirror', type=Path)
    parser.add_argument('--extractor', type=Path,
                        default=Path(__file__).resolve().parents[1] / 'third_party' / 'wc3casc')
    args = parser.parse_args()
    game, mirror, extractor = validate_paths(args.game, args.mirror, args.extractor)
    # The directory beside the mirror is on the same device as the target.
    # All extraction happens in a private directory removed after use.
    with tempfile.TemporaryDirectory(prefix='.wc3-background-', dir=mirror.parent) as temp:
        source = Path(temp) / 'background.dds'
        result = subprocess.run([str(extractor), 'extract', str(game), SOURCE, str(source)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                text=True, errors='replace')
        if result.returncode:
            raise ValueError('CASC extraction failed: ' + result.stderr.strip()[-1000:])
        if source.is_symlink() or not source.is_file():
            raise ValueError('Extractor did not provide a regular DDS file')
        width, height = validate_dds(source)
        with source.open('rb') as stream:
            expected = digest_fd(stream.fileno())
        root_fd = os.open(mirror, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        directory = os.dup(root_fd)
        try:
            for part in DIRS:
                child = open_directory(directory, part)
                os.close(directory)
                directory = child
            entries = os.listdir(directory)
            # Browser keys are case insensitive; refuse ambiguity and BLP shadowing.
            blps = [x for x in entries if x.lower() == BLP]
            dds = [x for x in entries if x.lower() == TARGET]
            if blps:
                raise ValueError('A BLP background already exists; it takes priority. No file was replaced.')
            if dds:
                if dds != [TARGET]:
                    raise ValueError('A case-variant or duplicate DDS exists. No file was replaced.')
                fd = os.open(TARGET, os.O_RDONLY | NOFOLLOW, dir_fd=directory)
                try:
                    if not stat.S_ISREG(os.fstat(fd).st_mode) or digest_fd(fd) != expected:
                        raise ValueError('Existing DDS differs from the installation. No file was replaced.')
                finally:
                    os.close(fd)
                print('Background already present and identical; no file replaced.')
            else:
                os.link(source, TARGET, dst_dir_fd=directory, follow_symlinks=False)
                print(f'Background added: {"/".join(DIRS + (TARGET,))} ({width}x{height}, DXT5).')
        finally:
            os.close(directory)
            os.close(root_fd)
    print('Re-select the updated resource folder on the website to refresh its browser copy.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, UnicodeError, ValueError) as exc:
        print('Не удалось добавить фон:', exc, file=sys.stderr)
        sys.exit(1)
