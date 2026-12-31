import React from 'react';
import {registerRoot, Composition} from 'remotion';
import {Flow, Compare, Settle, W, H, FPS, FRAMES} from './scenes.jsx';
import strings from './i18n.json';
import data from './data.json';

// One comparison diagram per platform that has measured rows; tools are compared only within a platform.
const comparePlatforms = Object.keys(data.compare).filter((k) => data.compare[k].rows);

export const SCENES = [
  ['flow', Flow, {}],
  ...comparePlatforms.map((p) => [`compare-${p}`, Compare, {platform: p}]),
  ['settle', Settle, {}],
];

registerRoot(() => (
  <>
    {Object.keys(strings).flatMap((lang) =>
      SCENES.map(([id, component, props]) => (
        <Composition key={`${id}-${lang}`} id={`${id}-${lang}`} component={component} defaultProps={{lang, ...props}} durationInFrames={FRAMES} fps={FPS} width={W} height={H} />
      )),
    )}
  </>
));
