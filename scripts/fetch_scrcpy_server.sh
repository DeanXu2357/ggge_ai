#!/bin/sh
# Download scrcpy-server for the device service and check its SHA-256.
# The device service speaks the protocol of this version only.
set -eu
cd "$(dirname "$0")/.."
version=5.0.1
sha256=764eb6f79811d5211fe9df341120882ba9994c7a61b897d7bf3fb662e53bc536
out=device/third_party/scrcpy-server
mkdir -p "$(dirname "$out")"
curl -fsSL -o "$out.tmp" \
  "https://github.com/Genymobile/scrcpy/releases/download/v$version/scrcpy-server-v$version"
echo "$sha256  $out.tmp" | sha256sum -c -
mv "$out.tmp" "$out"
echo "scrcpy-server $version: $out"
