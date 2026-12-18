#!/bin/sh
# Download the Jaeger binary for a local trace backend and check its SHA-256.
set -eu
cd "$(dirname "$0")/.."
version=2.23.0
sha256=4b7bd152ed31d2205e4e73b873d289c61cd3fabaecc86443070143448d40b753
name=jaeger-$version-linux-amd64
dir=tools/jaeger
mkdir -p "$dir"
curl -fsSL -o "$dir/$name.tar.gz.tmp" \
  "https://github.com/jaegertracing/jaeger/releases/download/v$version/$name.tar.gz"
echo "$sha256  $dir/$name.tar.gz.tmp" | sha256sum -c -
tar -xzf "$dir/$name.tar.gz.tmp" -C "$dir" --strip-components=1 "$name/jaeger"
rm "$dir/$name.tar.gz.tmp"
echo "jaeger $version: $dir/jaeger"
