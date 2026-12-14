# MDX compatibility experiment

This experimental command converts **one locally supplied** Warcraft III MDX
model from version 1800 to version 1000. It uses the `wc3` Rust crate's typed
format conversion; it does not upload models, install any game data or modify
the input. The destination must be a new file. The browser port's rendering of
converted assets and gameplay remain unverified.

Install a recent stable Rust toolchain (Rust 1.88 or newer) and a C linker,
then from this directory run:

```sh
cargo build --locked --release
target/release/wc3-mdx-convert input.mdx output.mdx
```

The default **strict** mode refuses a model if converting it would discard
non-default data. `--allow-lossy-light` allows only drops of light
`shadow_intensity`. `--lossy` allows other losses too, which can remove shader
and texture bindings. Both lossy modes print their report to stderr. Unknown
chunks still cause failure. The command does not convert texture files.
Keep the report and original files; successful conversion and re-reading of a
model do not establish that the target engine renders it correctly.

The first Cargo build downloads open-source dependencies from crates.io;
locally selected game files are not sent there. `Cargo.lock` fixes the package
versions used in this experiment.

To create an experimental **new** prepared mirror on Linux or WSL, run from
this directory after building:

```sh
python3 ../../scripts/convert-mirror-models.py \
  "$HOME/wc3-gamedata-ru" "$HOME/wc3-gamedata-mdx-test" \
  --converter "$PWD/target/release/wc3-mdx-convert"
```

The destination must not exist. The script tries strict conversion first and
then permits only the light-shadow loss above. Models that still fail are kept
unchanged and listed in `.mdx-conversion-report.json`. The optional
`--allow-lossy` also attempts conversions with other losses and warns that
shader and texture data may be lost. These reports do not prove that converted
models render. The script runs only on Linux/WSL and requires a filesystem
supporting an atomic no-replace directory rename.

By default the script copies every file, so the two mirrors can be edited
independently. This requires enough disk space for another full mirror.
The optional `--hardlink` saves space by sharing unchanged files (copies are
used when linking is unavailable). With that option, **do not edit unchanged
files in either mirror in place**: shared hardlinks refer to the same bytes.
Removing a mirror does not remove the other mirror's files. These operations
use local files only.

The command's source is covered by the repository MIT licence. The `wc3`
crate and `wc3-derive` are available under MIT OR Apache-2.0; their project is
<https://github.com/jonathanvdc/wc3>. Other Cargo dependencies have their own
licences; see their package metadata and include their notices if distributing
a compiled binary. This repository does not contain Blizzard assets.
