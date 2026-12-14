#!/usr/bin/env bash
# Run with ordinary g++ on Linux/WSL; no game data or downloads are required.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
"${CXX:-g++}" -std=c++11 -Wall -Wextra -Werror -ffunction-sections -fdata-sections \
    -I"$HERE/casc-stub" "$HERE/test-casc-extract.cpp" -Wl,--gc-sections -o "$TMP/test"
"$TMP/test"
