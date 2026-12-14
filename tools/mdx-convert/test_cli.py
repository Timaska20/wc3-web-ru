#!/usr/bin/env python3
"""Synthetic CLI checks; pass the path to the built executable as argv[1]."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='wc3-mdx-cli-') as directory:
    root = Path(directory)
    source = root / 'source.mdx'
    target = root / 'target.mdx'
    model = b'MDLX' + b'VERS' + (4).to_bytes(4, 'little') + (1800).to_bytes(4, 'little')
    source.write_bytes(model)
    result = subprocess.run([str(binary), str(source), str(target)], capture_output=True)
    assert result.returncode == 0, result.stderr
    assert source.read_bytes() == model
    output = target.read_bytes()
    assert output[:12] == model[:12] and int.from_bytes(output[12:16], 'little') == 1000
    assert os.stat(target).st_mode & 0o777 == 0o600
    result = subprocess.run([str(binary), str(source), str(target)], capture_output=True)
    assert result.returncode != 0 and target.read_bytes() == output and source.read_bytes() == model
    bad = root / 'bad.mdx'
    bad.write_bytes(b'not an MDX model')
    rejected = root / 'rejected.mdx'
    result = subprocess.run([str(binary), str(bad), str(rejected)], capture_output=True)
    assert result.returncode != 0 and not rejected.exists()
print('Synthetic MDX CLI checks passed')
