#!/usr/bin/env python3
"""Non-Blizzard synthetic regression fixtures for the experimental parser.

Usage: python3 test_w3i_object.py /path/to/open-realm
Requires a native C compiler; all fixtures are generated in a temporary dir.
"""
from pathlib import Path
import os
import struct
import subprocess
import sys
import tempfile

SOURCE = Path(sys.argv[1]).resolve(strict=True)
HARNESS = Path(__file__).with_name('w3i_object_harness.c')

def u(x): return struct.pack('<I', x)
def s(x): return x.encode() + b'\0'

def info_fixture(version, major):
    b = bytearray(u(version)+u(1)+u(7000))
    if version >= 28: b += u(major)+u(0)+u(1)+u(1)
    b += s('synthetic map')+s('author')+s('description')+s('two players')
    b += bytes(48)+u(64)+u(64)+u(0)+b'L'+u(0)
    if version >= 39: b += u(2)
    b += s('')+s('')+s('')+s('')+u(0)+s('')+s('')+s('')+s('')
    b += bytes(20)
    if version >= 39: b += bytes(24)
    b += bytes(4)+s('')+b'L'+bytes(4)
    if version >= 28: b += u(0)
    if version >= 31: b += u(3)+u(0)
    if version >= 32: b += u(1800)+u(2200)
    if version >= 33: b += u(1500)
    if version >= 39: b += bytes(40)
    players_offset = len(b); b += u(2)
    for slot, race in [(0,1),(2,2)]:
        b += u(slot)+u(1)+u(race)
        if version >= 39 and major >= 3: b += u(64)
        b += u(1)+s('player')+bytes(8)+u(0)+u(0)
        if version >= 31: b += u(0)+u(0)
    teams_offset=len(b);b += u(1)+u(0)+u(5)+s('team')
    upgrades_offset=len(b);b += u(0)+u(0)+u(0)
    if version >= 25: b += u(0)
    return b, {'players':players_offset,'teams':teams_offset,'upgrades':upgrades_offset}

def object_fixture(version,extended):
    b=bytearray(u(version)+u(1)+b'hfoo'+bytes(4))
    metadata_offset=None
    if version >= 3:
        metadata_offset=len(b);b += u(1)+u(0)
    mods_offset=len(b);b += u(1)+b'utst'+u(0)
    if extended:b += u(2)+u(1)
    b += u(123)+bytes(4)+u(0)
    return b, {'objects':4,'metadata':metadata_offset,'mods':mods_offset}

with tempfile.TemporaryDirectory(prefix='wc3-synthetic-regression-') as tmp:
    root=Path(tmp);binary=root/'harness'
    cc=os.environ.get('CC','cc')
    cmd=[cc,'-std=gnu11','-O2','-ffunction-sections','-fdata-sections',f'-I{SOURCE}',f'-I{SOURCE}/common',str(HARNESS),'-Wl,--gc-sections','-o',str(binary)]
    subprocess.run(cmd,check=True)
    def run(data,mode):
        path=root/'fixture.bin';path.write_bytes(data)
        return subprocess.run([str(binary),mode,str(path)],capture_output=True,text=True,timeout=2)
    for version,major in [(31,2),(39,2),(39,3)]:
        data,offsets=info_fixture(version,major)
        for mode in ('setup','full'):
            got=run(data,mode)
            assert got.returncode==0,(version,major,mode,got.stderr)
            assert got.stdout.strip()==f'v={version} major={major} used=2 teams=1',got.stdout
        for field in ('players','teams','upgrades'):
            bad=bytearray(data);off=offsets[field];bad[off:off+4]=u(0xffffffff)
            got=run(bad,'full');assert got.returncode!=0 and 'invalid' in got.stderr,(version,major,field,got.stdout,got.stderr)
    for version in (2,3):
        for extended in (False,True):
            data,offsets=object_fixture(version,extended);mode='extended' if extended else 'obj'
            got=run(data,mode);assert not got.stderr and got.stdout.strip()=='orig=1 custom=0 mods=1',(version,mode,got.stdout,got.stderr)
            for field,off in offsets.items():
                if off is None:continue
                bad=bytearray(data);bad[off:off+4]=u(0xffffffff)
                got=run(bad,mode);assert 'Invalid or unsupported' in got.stderr and 'orig=0 custom=0 mods=0' in got.stdout,(version,mode,field,got.stdout,got.stderr)
    print('PASS: W3I v31/v39 major2/v39 major3, malformed counts, object v2/v3 basic and extended')
