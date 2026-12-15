#!/usr/bin/env python3
"""Test Emscripten preRun ENV propagation without game data.

Usage: python3 test_prerun.py [emcc] [node]
Requires an activated Emscripten SDK and a Node.js runtime supported by it.
"""
import pathlib
import subprocess
import sys
import tempfile

C = r'''
#include <stdio.h>
#include <stdlib.h>
int main(void) {
    const char *a = getenv("W3_FOWOFF");
    const char *b = getenv("SDL_AUDIODRIVER");
    printf("fow=%s audio=%s\n", a ? a : "<unset>", b ? b : "<unset>");
    return 0;
}
'''
PRE_JS = r'''
Module.ENV = {W3_FOWOFF: "1", SDL_AUDIODRIVER: "dummy"};
Module.preRun = [function() { Object.assign(ENV, Module.ENV); }];
'''

def main():
    if len(sys.argv) > 3:
        raise SystemExit(__doc__)
    emcc = sys.argv[1] if len(sys.argv) > 1 else 'emcc'
    node = sys.argv[2] if len(sys.argv) > 2 else 'node'
    with tempfile.TemporaryDirectory(prefix='emscripten-env-') as tmp:
        tmp = pathlib.Path(tmp)
        source, pre, js = tmp / 'test.c', tmp / 'pre.js', tmp / 'test.js'
        source.write_text(C, encoding='utf-8')
        pre.write_text(PRE_JS, encoding='utf-8')
        subprocess.run([emcc, str(source), '-sENVIRONMENT=node', '-sEXIT_RUNTIME=1',
                        '--pre-js', str(pre), '-o', str(js)], check=True)
        result = subprocess.run([node, str(js)], text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, check=True)
        assert result.stdout.strip() == 'fow=1 audio=dummy', result.stdout + result.stderr
        print('PASS: Emscripten C getenv reads both preRun values')

if __name__ == '__main__':
    main()
