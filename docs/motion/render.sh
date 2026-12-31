#!/bin/sh
# Renders the three README diagrams for every language to ../media/<lang>/<id>.gif.
# Remotion drives a headless Chromium, so run this inside an isolated machine (for example a cua Space), not on a shared desktop.
# Usage: sh render.sh [lang ...]   (default: en ko ja zh-CN). Renders one composition at a time.
set -e
cd "$(dirname "$0")"
langs=${*:-"en ko ja zh-CN"}
for lang in $langs; do
  mkdir -p "../media/$lang"
  for id in flow bars settle; do
    out="../media/$lang/$id.gif"
    npx remotion render src/index.jsx "$id-$lang" "$out" --codec=gif --every-nth-frame=2 --concurrency=2
    if command -v gifsicle >/dev/null 2>&1; then gifsicle -O3 --batch "$out"; fi
    ls -l "$out"
  done
done
