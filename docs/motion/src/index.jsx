import React from 'react';
import {registerRoot, Composition} from 'remotion';
import {Flow, Bars, Settle, W, H, FPS, FRAMES} from './scenes.jsx';
import strings from './i18n.json';

export const SCENES = [
  ['flow', Flow],
  ['bars', Bars],
  ['settle', Settle],
];

registerRoot(() => (
  <>
    {Object.keys(strings).flatMap((lang) =>
      SCENES.map(([id, component]) => (
        <Composition key={`${id}-${lang}`} id={`${id}-${lang}`} component={component} defaultProps={{lang}} durationInFrames={FRAMES} fps={FPS} width={W} height={H} />
      )),
    )}
  </>
));
