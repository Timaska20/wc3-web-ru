#!/usr/bin/env python3
"""Regression test for the engine W3E reader. Uses only synthetic data.

Usage: python3 test_w3e_portable.py /path/to/engine
Requires a C11 compiler; set CC to override the default `cc`.
"""
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

HARNESS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef void *handle_t;
typedef struct {
    uint16_t accurate_height, waterlevel;
    uint8_t mapedge, ground, ramp, blight, water, boundary;
    uint8_t groundVariation, cliffVariation, level, cliff;
} war3mapVertex_t;
typedef struct {
    uint32_t header, version;
    uint8_t tileset;
    uint32_t custom, *grounds, *cliffs;
    float center[2];
    uint32_t width, height;
    handle_t vertices;
    uint32_t num_grounds, num_cliffs;
} war3map_t;
typedef struct { const uint8_t *data; size_t length, offset; } Input;
/* Match the engine's success-on-short-read semantics. */
static bool SFileReadFile(handle_t file, void *buf, uint32_t size,
                          uint32_t *got, void *overlapped) {
    Input *in = file;
    (void)overlapped;
    size_t n = size;
    if (n > in->length - in->offset) n = in->length - in->offset;
    memcpy(buf, in->data + in->offset, n);
    in->offset += n;
    if (got) *got = (uint32_t)n;
    return true;
}
#include "common/w3e_vertex.h"
static void *allocate(long n) { return malloc((size_t)n); }
static void release(war3map_t *map) {
    free(map->grounds); free(map->cliffs); free(map->vertices);
}
static void put32(uint8_t *buf, size_t *at, uint32_t x) {
    for (int i = 0; i < 4; ++i) buf[(*at)++] = (uint8_t)(x >> (i * 8));
}
static void set32(uint8_t *buf, size_t at, uint32_t x) {
    for (int i = 0; i < 4; ++i) buf[at + i] = (uint8_t)(x >> (i * 8));
}
/* 2x2 vertices; v12 uses palette slot 62 to exercise the upper ground bits. */
static size_t fixture(uint8_t *b, uint32_t version, size_t *cliff_off, size_t *size_off) {
    size_t o = 0;
    const uint32_t grounds = version == 12 ? 64 : 16;
    const uint8_t v11[] = {0x34, 0x12, 0x67, 0x45, 0xfe, 0xa7, 0x92};
    const uint8_t v12[] = {0x34, 0x12, 0x67, 0x45, 0xfe, 0x03, 0x3d, 0x92};
    const uint8_t *vertex = version == 12 ? v12 : v11;
    size_t stride = version == 12 ? sizeof(v12) : sizeof(v11);
    put32(b, &o, 0x21453357u); put32(b, &o, version);
    b[o++] = 'L'; put32(b, &o, 0); put32(b, &o, grounds);
    for (uint32_t i = 0; i < grounds; ++i) put32(b, &o, i);
    *cliff_off = o; put32(b, &o, 2); put32(b, &o, 11); put32(b, &o, 12);
    *size_off = o; put32(b, &o, 2); put32(b, &o, 2);
    put32(b, &o, 0); put32(b, &o, 0);
    for (int i = 0; i < 4; ++i) { memcpy(b + o, vertex, stride); o += stride; }
    return o;
}
static bool read_fixture(const uint8_t *data, size_t length, war3map_t *map) {
    Input in = {data, length, 0};
    memset(map, 0, sizeof(*map));
    return W3E_ReadMap(&in, map, allocate);
}
static void rejected(const uint8_t *data, size_t length) {
    war3map_t map;
    assert(!read_fixture(data, length, &map));
    release(&map);
}
static void test_version(uint32_t version) {
    uint8_t b[1024], copy[1024]; size_t cliff_off, size_off;
    size_t length = fixture(b, version, &cliff_off, &size_off);
    war3map_t map; war3mapVertex_t *v;
    assert(read_fixture(b, length, &map));
    assert(map.version == version && map.width == 2 && map.height == 2);
    assert(map.num_grounds == (version == 12 ? 64u : 16u));
    assert(map.num_cliffs == 2);
    v = (war3mapVertex_t *)map.vertices;
    for (int i = 0; i < 4; ++i) {
        assert(v[i].accurate_height == 0x1234 && v[i].waterlevel == 0x0567);
        assert(v[i].mapedge && v[i].ground == (version == 12 ? 62 : 14));
        assert(v[i].ramp && v[i].blight && v[i].water && v[i].boundary);
        assert(v[i].groundVariation == 7 && v[i].cliffVariation == 5);
        assert(v[i].cliff == 9 && v[i].level == 2);
    }
    release(&map);
    /* Every possible truncated prefix must fail without invalid access. */
    for (size_t i = 0; i < length; ++i) rejected(b, i);
    memcpy(copy, b, length); set32(copy, 0, 0); rejected(copy, length);
    memcpy(copy, b, length); set32(copy, 4, 13); rejected(copy, length);
    memcpy(copy, b, length); set32(copy, 13, 0xffffffffu); rejected(copy, length);
    memcpy(copy, b, length); set32(copy, cliff_off, 0xffffffffu); rejected(copy, length);
    memcpy(copy, b, length); set32(copy, size_off, 0xffffffffu); rejected(copy, length);
    memcpy(copy, b, length); set32(copy, size_off + 4, 0xffffffffu); rejected(copy, length);
    memcpy(copy, b, length); set32(copy, size_off, 4097); set32(copy, size_off + 4, 4097); rejected(copy, length);
}
int main(void) {
    test_version(11); test_version(12);
    puts("W3E v11/v12: synthetic layouts, flags, 6-bit textures, truncation and bounds OK");
    return 0;
}
'''


def main():
    if len(sys.argv) != 2:
        raise SystemExit(f'Usage: {sys.argv[0]} /path/to/engine')
    root = Path(sys.argv[1]).resolve(strict=True)
    header = root / 'common/w3e_vertex.h'
    if not header.is_file():
        raise SystemExit(f'Missing W3E decoder: {header}')
    # Both map-loading paths must actually call the shared tested reader.
    for relative in ('common/world.c', 'games/warcraft-3/renderer/w3m/r_war3map.c'):
        source = (root / relative).read_text(encoding='utf-8')
        if '#include "common/w3e_vertex.h"' not in source or 'W3E_ReadMap(' not in source:
            raise SystemExit(f'{relative} does not use the shared W3E reader')
    cc = shlex.split(os.environ.get('CC', 'cc'))
    with tempfile.TemporaryDirectory(prefix='w3e-regression-') as tmp:
        src = Path(tmp) / 'test.c'
        binary = Path(tmp) / 'test'
        src.write_text(HARNESS, encoding='utf-8')
        try:
            subprocess.run([*cc, '-std=c11', '-Wall', '-Wextra', '-Werror', '-I', str(root),
                            str(src), '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True)
        except FileNotFoundError as exc:
            raise SystemExit(f'C compiler unavailable: {exc}') from exc


if __name__ == '__main__':
    main()
