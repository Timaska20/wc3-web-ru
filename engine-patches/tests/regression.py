#!/usr/bin/env python3
"""Compile the real engine parser and exercise self-generated placement files.

Usage: CC=gcc python3 regression.py /path/to/engine
Linux/WSL and a C toolchain with --gc-sections are required. No Warcraft files,
third-party modules, or network are used. All temporary files are self-generated.
"""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

U = lambda x: struct.pack('<I', x & 0xffffffff)
F = lambda x: struct.pack('<f', x)
ROOT = Path(__file__).resolve().parent


def header(version, subversion, count):
    return b'W3do' + U(version) + U(subversion) + U(count)


def prefix(raw=b'LTlt'):
    return raw + U(0) + F(10) + F(20) + F(30) + F(1) + F(1) * 3


def doodad(version, skin, raw=b'LTlt'):
    record = prefix(raw)
    if skin:
        record += raw
    if version >= 12:
        record += U(0xffffffff)
    record += bytes((2, 100))
    if version >= 8:
        record += U(0xffffffff) + U(0)
    record += U(7)
    if version >= 12:
        record += bytes(12 if version == 12 else 16)
    return record


def unit(version, subversion, skin, raw=b'hfoo'):
    record = prefix(raw)
    if skin:
        record += raw
    if version >= 12:
        record += U(0xffffffff)
    record += bytes((2,)) + U(1) + bytes(2) + U(0xffffffff) * 2
    if subversion >= 11:
        record += U(0xffffffff)
    record += U(0) + U(12500) + F(-1) + U(1)
    if subversion >= 11:
        record += U(0) * 3
    record += U(0) + U(0) + U(0xffffffff) + U(0xffffffff) * 2 + U(9)
    if version >= 12:
        record += bytes(12)
    return record


def main(engine):
    engine = Path(engine).resolve(strict=True)
    source = engine / 'common/world.c'
    if not source.is_file():
        raise SystemExit('Expected engine/common/world.c')
    cc = os.environ.get('CC', 'cc')
    with tempfile.TemporaryDirectory(prefix='wc3-placement-regression-') as directory:
        tmp = Path(directory)
        binary = tmp / 'placement-probe'
        subprocess.run([cc, '-std=gnu11', '-ffunction-sections', '-fdata-sections',
                        '-I' + str(engine), '-I' + str(engine / 'common'),
                        '-DWC3_WORLD_SOURCE="' + str(source) + '"',
                        str(ROOT / 'placement_probe.c'), '-Wl,--gc-sections', '-o', str(binary)], check=True)
        tail = U(0) + U(0)
        slot0 = U(0) + bytes(32)
        slot1 = U(1) + bytes(32)
        cases = []
        def add(name, mode, data, fmt, major, minor, count, expected=True):
            cases.append((name, mode, data, fmt, major, minor, count, expected))
        for version, major, minor, skin in ((8,1,31,False),(8,1,33,True),(12,2,0,True),(13,3,0,True)):
            fmt = 31 if version == 8 else 39
            add(f'doo v{version} game {major}.{minor}', 'doo', header(version,11,1)+doodad(version,skin)+tail, fmt,major,minor,1)
            add(f'unit v{version} game {major}.{minor}', 'units', header(version,11,1)+unit(version,11,skin)+b'', fmt,major,minor,1)
        for version in (12,13):
            r=doodad(version,True)
            add(f'doo v{version} placeholders before, between and after', 'doo', header(version,11,2)+slot0+r+slot1+r+slot0+slot1+tail,39,3,0,2)
            add(f'doo v{version} zero count', 'doo', header(version,11,0)+tail,39,3,0,0)
        valid=header(12,11,1)+doodad(12,True)+tail
        add('truncated header', 'doo', valid[:12],39,2,0,0,False)
        add('truncated record', 'doo', valid[:40],39,2,0,0,False)
        add('oversized record count', 'doo', b'W3do'+U(12)+U(11)+U(0xffffffff),39,2,0,0,False)
        add('unsupported version', 'doo', header(99,11,1)+doodad(12,True)+tail,39,2,0,0,False)
        add('unknown placement skin', 'doo', header(12,11,1)+doodad(12,True)[:36]+b'ZZZZ'+doodad(12,True)[40:]+tail,39,2,0,0,False)
        add('truncated placeholder', 'doo', header(12,11,1)+slot0[:20],39,2,0,0,False)
        add('unknown tail marker', 'doo', header(12,11,1)+doodad(12,True)+U(2)+bytes(32)+tail,39,2,0,0,False)
        add('ambiguous tail', 'doo', header(12,11,1)+doodad(12,True)+U(0)+U(9)+bytes(28)+bytes(36)*3+tail,39,2,0,0,False)
        valid_unit=header(12,9,1)+unit(12,9,True)
        add('truncated unit', 'units', valid_unit[:-2],39,2,0,0,False)
        add('oversized unit count', 'units', b'W3do'+U(12)+U(9)+U(0xffffffff),39,2,0,0,False)
        add('unknown unit skin', 'units', header(12,9,1)+unit(12,9,True)[:36]+b'ZZZZ'+unit(12,9,True)[40:],39,2,0,0,False)
        for i,(name,mode,data,fmt,major,minor,count,expected) in enumerate(cases):
            fixture=tmp/f'{i}.doo';fixture.write_bytes(data)
            try:
                result=subprocess.run([str(binary),mode,str(fixture),str(fmt),str(major),str(minor),str(count)],capture_output=True,text=True,timeout=2)
            except subprocess.TimeoutExpired:
                raise SystemExit('FAIL '+name+': parser hung')
            if (result.returncode == 0) != expected:
                raise SystemExit(f'FAIL {name}: expected {expected}, status={result.returncode}\n{result.stderr}')
            print('PASS',name)
        print(f'Passed {len(cases)} synthetic placement tests.')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
