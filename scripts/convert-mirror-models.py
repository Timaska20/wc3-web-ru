#!/usr/bin/env python3
"""Make a new mirror with experimental MDX conversion; never edit its source."""
import argparse
import ctypes
import errno
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

REPORT = '.mdx-conversion-report.json'


def rename_directory_exclusive(source, destination):
    # Linux/WSL renameat2 provides atomic, no-replace publication of the
    # completed directory, including when another process creates the target.
    # Fail closed on platforms/filesystems that cannot provide this guarantee.
    if not sys.platform.startswith('linux'):
        raise OSError('atomic no-replace directory rename requires Linux/WSL')
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        renameat2 = libc.renameat2
    except AttributeError as exc:
        raise OSError('renameat2 is unavailable; cannot safely publish destination') from exc
    renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    renameat2.restype = ctypes.c_int
    if renameat2(-100, os.fsencode(source), -100, os.fsencode(destination), 1) != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), str(destination))


def copy_or_link(source, destination):
    try:
        os.link(source, destination)
    except OSError as exc:
        if exc.errno not in (errno.EXDEV, errno.EPERM, errno.EACCES, errno.ENOSYS, errno.ENOTSUP, errno.EMLINK):
            raise
        shutil.copy2(source, destination)
    return destination


def ensure_no_symlinks(source):
    for parent, dirs, files in os.walk(source):
        for name in dirs + files:
            if (Path(parent) / name).is_symlink():
                raise ValueError('Symlink found in source mirror: ' + str(Path(parent) / name))


def model_version(path):
    with path.open('rb') as stream:
        data = stream.read(16)
    if data[:12] != b'MDLXVERS\x04\0\0\0' or len(data) != 16:
        return None
    return int.from_bytes(data[12:], 'little')


def convert_model(converter, source, target, allow_lossy):
    version = model_version(source)
    if version in (800, 900, 1000):
        return {'status': 'already-supported', 'version': version}
    if version != 1800:
        return {'status': 'unchanged', 'reason': 'invalid MDX header or unsupported version', 'version': version}
    attempts = [('strict', []), ('light', ['--allow-lossy-light'])]
    if allow_lossy:
        attempts.append(('lossy', ['--lossy']))
    errors = []
    with tempfile.TemporaryDirectory(prefix='.wc3-mdx-', dir=target.parent) as temp:
        candidate = Path(temp) / 'converted.mdx'
        for name, flags in attempts:
            result = subprocess.run([str(converter), *flags, str(source), str(candidate)],
                                    capture_output=True, text=True, errors='replace')
            if result.returncode == 0 and candidate.is_file() and model_version(candidate) == 1000:
                os.replace(candidate, target)  # replace a hardlink, never write through it
                return {'status': name, 'report': result.stderr.splitlines()}
            errors.append({'attempt': name, 'error': result.stderr.strip()[-2000:] or 'invalid converter output'})
            candidate.unlink(missing_ok=True)
    return {'status': 'unchanged', 'reason': 'conversion failed; original preserved', 'attempts': errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--converter', required=True, type=Path, help='path to the built wc3-mdx-convert executable')
    parser.add_argument('--install-dir', type=Path, help='additional game installation directory to protect')
    parser.add_argument('--allow-lossy', action='store_true', help='allow losses beyond light shadow intensity; may remove shader and texture bindings')
    parser.add_argument('--hardlink', action='store_true', help='save disk space by linking unchanged files; in-place edits may affect both mirrors')
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    converter = args.converter.resolve(strict=True)
    dest = args.destination.absolute()
    dest = dest.parent.resolve(strict=True) / dest.name
    if not source.is_dir() or not (source / 'b64.index.txt').is_file():
        raise ValueError('source must be a prepared game-resource mirror')
    if not converter.is_file() or not os.access(converter, os.X_OK):
        raise ValueError('converter must be an executable file')
    if dest.exists() or dest.is_symlink():
        raise ValueError('destination already exists; nothing was changed')
    if dest == source or source in dest.parents or dest in source.parents:
        raise ValueError('source and destination must be separate trees')
    if args.install_dir is not None:
        installation = args.install_dir.resolve()
        if dest == installation or installation in dest.parents:
            raise ValueError('destination must be outside the game installation')
    for directory in (dest.parent, *dest.parent.parents):
        if (directory / '.build.info').is_file() and (directory / 'Data').is_dir():
            raise ValueError('destination must be outside the game installation')
    if (source / REPORT).exists() or (source / REPORT).is_symlink():
        raise ValueError('source already contains the conversion report file')
    ensure_no_symlinks(source)
    if args.allow_lossy:
        print('WARNING: --allow-lossy may remove shader and texture bindings.', file=sys.stderr)
    if args.hardlink:
        print('WARNING: --hardlink shares unchanged files; in-place edits may affect both mirrors.', file=sys.stderr)
    # A temporary sibling holds the new tree. The default copies every file;
    # when hardlinks are explicitly requested, converted files are atomically
    # replaced with a new inode and never written through the links.
    staging = Path(tempfile.mkdtemp(prefix='.wc3-model-mirror-', dir=dest.parent))
    try:
        mirror = staging / 'mirror'
        shutil.copytree(source, mirror, copy_function=copy_or_link if args.hardlink else shutil.copy2)
        os.chmod(mirror, 0o700)
        records = {}
        counts = {'strict': 0, 'light': 0, 'lossy': 0, 'already-supported': 0, 'unchanged': 0}
        paths = sorted(path for path in source.rglob('*') if path.is_file() and path.suffix.lower() == '.mdx')
        for index, original in enumerate(paths, 1):
            relative = original.relative_to(source)
            result = convert_model(converter, original, mirror / relative, args.allow_lossy)
            records[relative.as_posix()] = result
            counts[result['status']] += 1
            if index % 250 == 0:
                print(f'Processed {index}/{len(paths)} models', flush=True)
        (mirror / REPORT).write_text(json.dumps({'counts': counts, 'models': records}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        rename_directory_exclusive(mirror, dest)
    finally:
        shutil.rmtree(staging)
    print('New mirror:', dest)
    print('Counts:', json.dumps(counts, ensure_ascii=False))
    print('Report:', dest / REPORT)
    if counts['unchanged']:
        print('WARNING: unchanged models may not be supported by the engine.', file=sys.stderr)
    if counts['light'] or counts['lossy']:
        print('WARNING: some models were converted with reported losses.', file=sys.stderr)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        print('Conversion failed:', error, file=sys.stderr)
        raise SystemExit(1)
