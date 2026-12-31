#!/bin/sh
# Renders the README diagrams for every language to ../media/<lang>/<id>.gif:
# flow, settle and one compare-<platform> per platform with measured rows in src/data.json.
# Remotion drives a headless Chromium, so run this inside an isolated machine (for example a cua Space), not on a shared desktop.
# Usage: sh render.sh [lang ...]   (default: en ko ja zh-CN). Renders one composition at a time.
set -e
cd "$(dirname "$0")"
langs=${*:-"en ko ja zh-CN"}
platforms=$(node -e 'const c=require("./src/data.json").compare;console.log(Object.keys(c).filter(k=>c[k].rows).map(k=>"compare-"+k).join(" "))')
for lang in $langs; do
  mkdir -p "../media/$lang"
  for id in flow $platforms settle; do
    out="../media/$lang/$id.gif"
    npx remotion render src/index.jsx "$id-$lang" "$out" --codec=gif --every-nth-frame=2 --concurrency=2
    if command -v gifsicle >/dev/null 2>&1; then gifsicle -O3 --batch "$out"; fi
    ls -l "$out"
  done
done
