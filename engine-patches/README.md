# Experimental Warcraft III 3.0 map support

The published engine is based on [rgnv/wc3-wasm](https://github.com/rgnv/wc3-wasm) at `8da85e6203c8c890200af5321330b00fb16da1ed`, whose setup script applies its patch series to `corepunch/open-realm` at `e478da8156d8e7d0e36e9d9a84f79986c047cd22`. Apply `wc3-modern-maps.patch` on top of that prepared source tree. The patch and tests contain no game assets.

The patch adds bounded parsing for W3I v39, W3E v12 terrain, object format v3, and placement formats v12/v13, with conservative validation for uncertain data. It merges Russian map strings over default strings, fixes player-zero sound packets, maps modern neutral owner slots for this 16-slot engine, and adds several JASS natives used during campaign startup. HD water parameters, camera type, HUD skin, and some color, skin, pitch and roll settings are currently ignored; modern maps with more than 12 non-neutral players are not supported correctly.

When specific optional console overlays or the cinematic panel background are absent, the renderer uses transparency instead of a missing-texture checkerboard. Existing files and other missing textures keep their usual behavior. A browser test confirmed the cinematic stripe disappeared; the post-cinematic HUD overlay still needs testing on an actual player system.

Modern scenery skin tables supply missing tree, rock and doodad model paths; local portraits are fetched when shown. The inventory title uses the active theme font, and several unplaced console groups use their parent bounds. In a private browser test of the prologue, trees, rocks, torches and a building appeared, Thrall's portrait file was fetched, and cinematic subtitles moved to the lower panel. Restoring scene objects increases loading and rendering work.

Unit skin model paths now resolve missing character models, and a classic border atlas is no longer drawn as an HD portrait cover. A private browser test showed the Prophet's portrait and its frame during dialogue; the HUD portrait and inventory label still need visual confirmation. An objective message was cramped in the tested browser.

MDX AddAlpha layers now apply layer opacity once before source-alpha additive blending. A controlled browser A/B on the first prologue found that only the Prophet's circle changed within the captured scene; full visual parity remains unverified. Weather still uses a single emitter per effect and can appear much sparser than in the original game.

Private testing parsed W3I and placement data from 79 campaign maps, 208 object files, and W3E terrain from 408 maps. In a browser smoke test the first prologue progressed through Russian dialogue to its objective and HUD; terrain rendering improved, but some cliff textures and UI images were missing and the world view was black after the cinematic. Controls and completion were not confirmed. Other game scripts, cinematic videos, sounds and network play may still be incomplete.

## Synthetic parser checks

After preparing and patching the upstream engine, run on Linux or WSL with a C compiler:

```sh
python3 engine-patches/tests/test_w3i_object.py /path/to/open-realm
python3 engine-patches/tests/regression.py /path/to/open-realm
python3 engine-patches/tests/test_w3e_portable.py /path/to/open-realm
cc -I/path/to/open-realm engine-patches/tests/test_optional_ui.c -o /tmp/wc3-test-optional-ui && /tmp/wc3-test-optional-ui
python3 engine-patches/tests/test_scenery.py /path/to/open-realm
python3 engine-patches/tests/test_inventory_font.py /path/to/open-realm/games/warcraft-3/game/hud/hud_infopanel.c
cc -O0 -ffunction-sections -fdata-sections -Iengine-patches/tests/stubs -I/path/to/open-realm/games/warcraft-3 -I/path/to/open-realm engine-patches/tests/test_portrait.c -Wl,--gc-sections -o /tmp/wc3-test-portrait && /tmp/wc3-test-portrait
cc -O0 -std=gnu11 -ffunction-sections -fdata-sections -I/path/to/open-realm -I/path/to/open-realm/client -I/path/to/open-realm/games/warcraft-3 engine-patches/tests/test_unit_skin.c /path/to/open-realm/games/warcraft-3/sheet/sheet.c -Wl,--gc-sections -o /tmp/wc3-test-unit-skin && /tmp/wc3-test-unit-skin
node engine-patches/tests/test-addalpha.mjs /path/to/open-realm
```

The tests generate their own input; they do not need Warcraft III files. The WebGL test also requires Node.js, `playwright-core`, and a Chromium installation.

## Build used for this bundle

The build used Emscripten `7.0.5` from `emscripten/emsdk@sha256:a6f0feee5de8397aeec44ca9c01010e04b51dab9e78ac913db5f7a58750e99da`. Inside the prepared engine source, with writable `/work`, an empty `/work/empty-data/.wc3-empty`, and the SDK environment active:

```sh
make EMSCRIPTEN=1 EM_FS=browser GL_BACKEND=gles3 -j1 \
  BIN_DIR=/work/bin LIB_DIR=/work/lib SHARE_INSTALL=/work/share \
  EM_PRELOAD="--preload-file /work/share@/share --preload-file /work/empty-data@/data" \
  /work/bin/openwarcraft3.js
```

Asset versions are tracked by the root `version.json`. Rebuilding can produce different bytes when dependencies or build environments differ.
