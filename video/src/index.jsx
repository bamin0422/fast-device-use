import React from 'react';
import {registerRoot, Composition} from 'remotion';
import {Architecture, ChangeDetection, ModelCalls, Relay, BeforeAfter} from './scenes.jsx';

const SCENES = [
  ['architecture', Architecture, 180],
  ['change-detection', ChangeDetection, 180],
  ['model-calls', ModelCalls, 180],
  ['relay', Relay, 180],
  ['before-after', BeforeAfter, 210],
];

registerRoot(() => (
  <>
    {SCENES.map(([id, component, frames]) => (
      <Composition key={id} id={id} component={component} durationInFrames={frames} fps={30} width={1280} height={720} />
    ))}
  </>
));
