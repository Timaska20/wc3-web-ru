#!/usr/bin/env python3
"""Make a new mirror with missing Russian text restored from a private ZIP.

The input mirror and ZIP are read only. The output must be a new directory.
This repairs text only; it does not convert game models.
By default every file is copied, requiring approximately the size of the
original mirror in free disk space. --hardlink is an explicit opt-in: files
left unchanged are linked, so subsequent edits may affect both mirrors.
"""
import argparse
import base64
import errno
import importlib.util
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import sys
import tempfile
import zipfile

MAX_FILES = 1000
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_TOTAL_SIZE = 64 * 1024 * 1024
MAX_ARCHIVE_SIZE = 128 * 1024 * 1024
ALLOWED_SUFFIXES = ('.txt', '.fdf', '.srt')


def needs_b64(data):
    # Keep this in sync with scripts/make-mirror.py.
    if b'\x00' in data or all(byte < 0x80 for byte in data):
        return False
    try:
        data.decode('utf-8')
    except UnicodeDecodeError:
        return False
    return True


def safe_zip_entries(z):
    entries = {}
    total = 0
    if len(z.infolist()) > MAX_FILES + 100:
        raise ValueError('ZIP has too many entries')
    for info in z.infolist():
        name = info.filename
        parts = name.split('/')
        if (not name or name.startswith('/') or '\\' in name or ':' in name or
                any(part in ('', '.', '..') for part in (parts[:-1] if info.is_dir() else parts))):
            raise ValueError('Unsafe ZIP path: ' + repr(name))
        kind = stat.S_IFMT(info.external_attr >> 16)
        if kind not in (0, stat.S_IFREG, stat.S_IFDIR) or info.flag_bits & 1:
            raise ValueError('ZIP contains a link, special file or encrypted entry: ' + name)
        if info.is_dir():
            continue
        key = str(PurePosixPath(name)).lower()
        if not key.endswith(ALLOWED_SUFFIXES):
            raise ValueError('ZIP contains a non-text resource: ' + name)
        if key in entries:
            raise ValueError('Duplicate ZIP path: ' + name)
        if info.file_size > MAX_FILE_SIZE or info.compress_size > MAX_FILE_SIZE:
            raise ValueError('ZIP file is too large: ' + name)
        total += info.file_size
        if total > MAX_TOTAL_SIZE or len(entries) >= MAX_FILES:
            raise ValueError('ZIP exceeds the size or file count limit')
        entries[key] = info
    if not entries:
        raise ValueError('ZIP has no text files')
    return entries


def check_source(source):
    if source.is_symlink() or not source.is_dir():
        raise ValueError('Source mirror must be a directory, not a symbolic link')
    for directory, dirs, files in os.walk(source, followlinks=False):
        for name in dirs + files:
            path = Path(directory) / name
            mode = path.lstat().st_mode
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise ValueError('Source contains a symbolic link or special file: ' + str(path))
    index = source / 'b64.index.txt'
    if not index.is_file():
        raise ValueError('Source mirror is missing b64.index.txt')
    return {line.strip().lower() for line in index.read_text(encoding='utf-8').splitlines() if line.strip()}


def link_or_copy(src, dst):
    try:
        os.link(src, dst)
    except OSError as exc:
        if exc.errno not in (errno.EXDEV, errno.EPERM, errno.EACCES, errno.EMLINK,
                             errno.EOPNOTSUPP, errno.ENOSYS):
            raise
        shutil.copy2(src, dst)
    return dst


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.repair-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def run(source, archive, output, install=None, hardlink=False):
    original_source = source.expanduser().absolute()
    if original_source.is_symlink():
        raise ValueError('Source mirror cannot be a symbolic link')
    source = original_source.resolve()
    archive = archive.expanduser().resolve()
    output = output.expanduser().absolute()
    parent = output.parent.resolve()
    output = parent / output.name
    if not parent.is_dir():
        raise ValueError('Output parent does not exist: ' + str(parent))
    if os.path.lexists(output):
        raise ValueError('Output already exists: ' + str(output))
    if output == source or source in output.parents or output in source.parents:
        raise ValueError('Output must be outside the source mirror')
    if archive == output or output in archive.parents:
        raise ValueError('Output must be outside the input ZIP path')
    if install is not None:
        installation = install.expanduser().resolve()
        if output == installation or installation in output.parents:
            raise ValueError('Output must be outside the installation directory')
    for directory in (parent, *parent.parents):
        if (directory / '.build.info').is_file() and (directory / 'Data').is_dir():
            raise ValueError('Output must be outside the installation directory')
    index = check_source(source)
    if archive.stat().st_size > MAX_ARCHIVE_SIZE:
        raise ValueError('ZIP archive is too large')
    with zipfile.ZipFile(archive) as z:
        entries = safe_zip_entries(z)
        copy_function = link_or_copy if hardlink else shutil.copy2
        if hardlink:
            print('Warning: unchanged files may be hardlinked; later changes to either mirror can affect both.', file=sys.stderr)
        # Creating a fresh output is atomic; no existing directory is modified.
        output.mkdir(mode=0o700)
        # Copy children separately so copytree never changes the private
        # output root's mode to the source directory's potentially wider mode.
        for child in source.iterdir():
            dest = output / child.name
            if child.is_dir():
                shutil.copytree(child, dest, copy_function=copy_function)
            else:
                copy_function(child, dest)
        repaired = skipped = 0
        for key, info in sorted(entries.items()):
            target = output.joinpath(*PurePosixPath(key).parts)
            if target.exists() and (not target.is_file() or target.stat().st_size > 0):
                skipped += 1
                continue
            data = z.read(info)  # validates CRC; limits were checked above
            if not data:
                skipped += 1
                continue
            atomic_write(target, data)
            index.discard(key)
            if needs_b64(data):
                atomic_write(target.with_name(target.name + '.b64'), base64.b64encode(data))
                index.add(key)
            repaired += 1
        info = output / 'ui/campaigninfoclassic.txt'
        strings = output / 'ui/framedef/globalstrings.fdf'
        campaign_targets = [output / 'ui/campaignstrings.txt', output / 'ui/campaignstrings_exp.txt']
        wanted = [p for p in campaign_targets if not p.exists() or (p.is_file() and not p.stat().st_size)]
        if wanted and all(p.is_file() and p.stat().st_size for p in (info, strings)):
            generator_path = Path(__file__).resolve().with_name('gen-campaign-strings.py')
            spec = importlib.util.spec_from_file_location('wc3_campaign_strings', generator_path)
            generator = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(generator)
            # The upstream generator writes directly to its output; never point
            # it at a hardlinked mirror, or it could truncate source files.
            with tempfile.TemporaryDirectory(prefix='wc3-campaign-', dir=parent) as scratch:
                try:
                    result = generator.generate(info, strings, scratch)
                    if result:
                        print('Warning: some campaign localization keys could not be resolved.')
                    for target in wanted:
                        data = (Path(scratch) / target.name).read_bytes()
                        if not data:
                            raise ValueError('Generated an empty campaign file: ' + target.name)
                        atomic_write(target, data)
                        key = 'ui/' + target.name
                        index.discard(key)
                        if needs_b64(data):
                            atomic_write(target.with_name(target.name + '.b64'), base64.b64encode(data))
                            index.add(key)
                        repaired += 1
                except (OSError, ValueError, KeyError, IndexError) as exc:
                    print('Warning: campaign strings were not fully generated: ' + str(exc))
        elif wanted:
            print('Warning: campaign strings not generated; campaign info or globalstrings.fdf is missing or empty.')
        atomic_write(output / 'b64.index.txt',
                     ('\n'.join(sorted(index)) + ('\n' if index else '')).encode('utf-8'))
    return repaired, skipped


def main():
    ap = argparse.ArgumentParser(
        description='Restore missing Russian text to a NEW local mirror.',
        epilog='By default files are copied: allow free disk space roughly equal to the source mirror. '
               '--hardlink saves space but later edits can change files in both mirrors.')
    ap.add_argument('source', type=Path)
    ap.add_argument('archive', type=Path)
    ap.add_argument('output', type=Path)
    ap.add_argument('--install-dir', type=Path, help='additional game installation path to protect')
    ap.add_argument('--hardlink', action='store_true', help='opt in to hardlinks where possible; later edits may affect both mirrors')
    args = ap.parse_args()
    try:
        repaired, skipped = run(args.source, args.archive, args.output, args.install_dir, args.hardlink)
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as exc:
        ap.exit(1, 'Repair failed: ' + str(exc) + '\nIf an output directory was created, it may be incomplete; choose a new path when retrying.\n')
    print(f'Restored {repaired} files; skipped {skipped} nonempty or empty entries.')
    print('New mirror: ' + str(args.output))
    print('Models were not changed; successful launch is not guaranteed.')


if __name__ == '__main__':
    main()
