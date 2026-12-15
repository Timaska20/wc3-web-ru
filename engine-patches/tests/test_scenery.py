#!/usr/bin/env python3
"""Exercise the real skin lookup and scene-row merge with synthetic INI data."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
engine=Path(sys.argv[1]).resolve()
test=Path(__file__).with_name('test_scenery.c')
with tempfile.TemporaryDirectory(prefix='wc3-scenery-skins-') as temp:
    root=Path(temp)
    (root/'doodads').mkdir(); (root/'units').mkdir()
    (root/'doodads/doodadskins.txt').write_text('[LRrk]\nfile=Example/Lords_Rock\nnumVar=10\nfixedRot=-1\ndefScale=1\n')
    (root/'units/destructableskin.txt').write_text('\ufeff[LTlt]\nfile=Example/LordaeronTree\nnumVar=10\ntexFile=Example/LordaeronSummerTree\ntexID=31\nshadow=TreeShadow\nselcircsize=128\n')
    binary=root/'test'
    cmd=[os.environ.get('CC','cc'),'-O0','-std=gnu11','-ffunction-sections','-fdata-sections','-I'+str(engine),'-I'+str(engine/'client'),'-I'+str(engine/'games/warcraft-3'),str(test),str(engine/'games/warcraft-3/sheet/sheet.c'),'-Wl,--gc-sections','-o',str(binary)]
    subprocess.run(cmd,check=True)
    subprocess.run([str(binary),str(root)],check=True)
