#!/usr/bin/env python3
"""Generate campaign tables in a temporary build mirror owned by the caller."""
import argparse
import base64
import importlib.util
import os
from pathlib import Path
import tempfile

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def atomic_replace(path, data):
    fd, temporary = tempfile.mkstemp(prefix='.wc3-campaign-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mirror', type=Path, help='temporary working mirror, NOT the original installation')
    args = parser.parse_args()
    mirror = args.mirror.resolve(strict=True)
    info = mirror / 'ui/campaigninfoclassic.txt'
    strings = mirror / 'ui/framedef/globalstrings.fdf'
    index_path = mirror / 'b64.index.txt'
    targets = [mirror / 'ui/campaignstrings.txt', mirror / 'ui/campaignstrings_exp.txt']
    if not index_path.is_file():
        raise ValueError('Required base64 index is missing: ' + str(index_path))
    wanted = []
    for target in targets:
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError('Campaign output must be a regular file: ' + str(target))
        if not target.is_file() or not target.stat().st_size:
            wanted.append(target)
    if not wanted:
        print('Both campaign tables already exist; preserved unchanged.')
        return 0
    for required in (info, strings):
        if not required.is_file() or not required.stat().st_size:
            raise ValueError('Required campaign input is missing or empty: ' + str(required))
    generator = load('campaign_generator', HERE / 'gen-campaign-strings.py')
    mirror_tools = load('mirror_tools', HERE / 'make-mirror.py')
    index = {line.strip().lower() for line in index_path.read_text(encoding='utf-8').splitlines() if line.strip()}
    with tempfile.TemporaryDirectory(prefix='.wc3-campaign-', dir=mirror.parent) as scratch:
        result = generator.generate(info, strings, scratch)
        if result:
            print('WARNING: some campaign localization keys are unresolved.')
        data = [(target, (Path(scratch) / target.name).read_bytes()) for target in wanted]
        if any(not contents for _, contents in data):
            raise ValueError('A generated campaign table is empty')
        for target, contents in data:
            # Only missing or empty files are replaced; atomic rename avoids
            # modifying any pre-existing hardlink from another mirror.
            atomic_replace(target, contents)
            key = 'ui/' + target.name
            index.discard(key)
            if mirror_tools.needs_b64(contents):
                atomic_replace(Path(str(target) + '.b64'), base64.b64encode(contents))
                index.add(key)
    atomic_replace(index_path, ('\n'.join(sorted(index)) + ('\n' if index else '')).encode('utf-8'))
    print(f'Generated {len(wanted)} missing or empty campaign table(s) and updated the base64 index.')
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, IndexError) as exc:
        raise SystemExit('Campaign generation failed: ' + str(exc))
