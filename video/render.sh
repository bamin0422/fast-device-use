#!/bin/sh
# Renders every composition for every language to ../docs/media/<lang> as mp4 (original) and gif (README preview).
set -e
cd "$(dirname "$0")"
for lang in en ko ja zh-CN; do
  for id in architecture change-detection model-calls relay before-after; do
    npx remotion render src/index.jsx "$id-$lang" "../docs/media/$lang/$id.mp4" --crf=28
    npx remotion render src/index.jsx "$id-$lang" "../docs/media/$lang/$id.gif" --codec=gif --scale=0.5 --every-nth-frame=3
  done
done
uv run --project .. python poster.py ../docs/media
