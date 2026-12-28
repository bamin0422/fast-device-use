#!/bin/sh
# Renders every composition to ../docs/media as mp4 (original) and gif (README preview).
set -e
cd "$(dirname "$0")"
for id in architecture change-detection model-calls relay before-after; do
  npx remotion render src/index.jsx "$id" "../docs/media/$id.mp4" --crf=28
  npx remotion render src/index.jsx "$id" "../docs/media/$id.gif" --codec=gif --scale=0.5 --every-nth-frame=3
done
