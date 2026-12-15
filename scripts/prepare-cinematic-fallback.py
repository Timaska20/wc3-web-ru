#!/usr/bin/env python3
"""Add one optional CASC HD panel to a newly made mirror when missing.

The game is read-only. A missing or unsupported optional panel is reported but
does not prevent other game resources being prepared. Existing images are never
changed, including an empty file or a symlink at either image path.
"""
import os
from pathlib import Path
import importlib.util
import secrets
import shutil
import subprocess
import sys
import tempfile

SPEC = importlib.util.spec_from_file_location('restore_cinematic_background', Path(__file__).with_name('restore-cinematic-background.py'))
restore = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(restore)

PARENTS = restore.DIRS
STEM = 'cinematic-panel-background'


def directory_at(root_fd, create):
    fd = os.dup(root_fd)
    try:
        for part in PARENTS:
            # Mirror paths are case-folded by the browser. Refuse ambiguous
            # case-only directory variants rather than making a duplicate tree.
            matching = [name for name in os.listdir(fd) if name.lower() == part]
            if matching and matching != [part]:
                raise ValueError('A case-variant directory already exists: ' + part)
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            try:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except FileNotFoundError:
                os.close(fd)
                return None
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def occupied(fd):
    # Preserve case variants, zero-byte files, symlinks and directories too.
    targets = {STEM + '.blp', STEM + '.dds'}
    return any(name.lower() in targets for name in os.listdir(fd))


def main(game, mirror, extractor, stage):
    game, mirror, extractor, stage = (Path(p).expanduser().resolve(strict=True) for p in (game, mirror, extractor, stage))
    if not (game / '.build.info').is_file() or not (game / 'Data').is_dir():
        raise ValueError('Game install must contain .build.info and Data/')
    if not mirror.is_dir() or not stage.is_dir() or game == mirror or game in mirror.parents or mirror in game.parents:
        raise ValueError('Mirror must be a directory outside the game installation')
    if game == stage or game in stage.parents or stage in game.parents:
        raise ValueError('Staging must be outside the game installation')
    root_fd = os.open(mirror, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = directory_at(root_fd, False)
        if fd is not None:
            try:
                if occupied(fd):
                    print('Cinematic background: existing BLP/DDS preserved')
                    return
            finally:
                os.close(fd)
        with tempfile.TemporaryDirectory(prefix='.wc3-panel-', dir=stage) as temp:
            source = Path(temp) / 'background.dds'
            result = subprocess.run([str(extractor), 'extract', str(game), restore.SOURCE, str(source)],
                                    capture_output=True, text=True, errors='replace')
            if result.returncode or source.is_symlink() or not source.is_file():
                print('WARNING: optional HD cinematic background not extractable; existing fallback kept', file=sys.stderr)
                return
            try:
                restore.validate_dds(source)
            except ValueError:
                print('WARNING: optional HD cinematic background is unsupported or truncated; ignored', file=sys.stderr)
                return
            fd = directory_at(root_fd, True)
            try:
                if occupied(fd):
                    print('Cinematic background: existing BLP/DDS preserved')
                    return
                tmp_name = '.' + STEM + '.' + secrets.token_hex(16) + '.tmp'
                out_fd = os.open(tmp_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
                try:
                    with source.open('rb') as source_stream, os.fdopen(out_fd, 'wb') as dest:
                        shutil.copyfileobj(source_stream, dest)
                        dest.flush()
                        os.fsync(dest.fileno())
                    # Publishing a complete temporary file by link refuses overwrite.
                    # Recheck BLP immediately beforehand; racing external changes can
                    # still create a BLP afterward, which wins at lookup as before.
                    if occupied(fd):
                        print('Cinematic background: existing BLP/DDS preserved')
                        return
                    os.link(tmp_name, STEM + '.dds', src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                    print('Cinematic background: added optional HD DDS')
                finally:
                    os.unlink(tmp_name, dir_fd=fd)
            finally:
                os.close(fd)
    finally:
        os.close(root_fd)


if __name__ == '__main__':
    if len(sys.argv) != 5:
        raise SystemExit('usage: prepare-cinematic-fallback.py <game> <new-mirror> <extractor> <stage>')
    try:
        main(*sys.argv[1:])
    except (OSError, ValueError) as exc:
        raise SystemExit('Cinematic fallback preparation failed: ' + str(exc))
