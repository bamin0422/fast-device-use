// All content here is synthetic. No screen captures.
import React from 'react';
import {AbsoluteFill, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import data from './data.json';
import strings from './i18n.json';

const BLUE = '#2f6bff';
const INK = '#14213d';
const GRAY = '#8a94a6';
const LINE = '#d5ddec';
const CLAMP = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'};

const useIn = (at) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  return spring({frame: frame - at, fps, config: {damping: 200}});
};

const Scene = ({lang, title, sub, children}) => (
  <AbsoluteFill lang={lang} style={{background: '#f5f7fc', fontFamily: strings[lang].font, color: INK}}>
    <Img src={staticFile('icon.png')} style={{position: 'absolute', left: 48, top: 32, width: 72, height: 72}} />
    <div style={{position: 'absolute', left: 136, top: 34, fontSize: 38, fontWeight: 800}}>{title}</div>
    <div style={{position: 'absolute', left: 136, top: 84, fontSize: 22, color: GRAY}}>{sub}</div>
    {children}
  </AbsoluteFill>
);

const Box = ({x, y, w = 240, h = 100, at = 0, label, note, hot}) => {
  const p = useIn(at);
  return (
    <div
      style={{
        position: 'absolute', left: x, top: y, width: w, height: h, opacity: p,
        transform: `translateY(${(1 - p) * 16}px)`, borderRadius: 18, boxSizing: 'border-box',
        background: hot ? BLUE : '#fff', color: hot ? '#fff' : INK, border: `2px solid ${hot ? BLUE : LINE}`,
        display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', textAlign: 'center',
      }}
    >
      <div style={{fontSize: 25, fontWeight: 700}}>{label}</div>
      {note ? <div style={{fontSize: 17, opacity: 0.75, marginTop: 4}}>{note}</div> : null}
    </div>
  );
};

/** A line with a dot travelling along it while `on` is true. */
const Wire = ({from, to, at = 0, period = 30, on = true, color = BLUE}) => {
  const frame = useCurrentFrame();
  const t = (((frame - at) % period) + period) % period / period;
  const dot = [from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t];
  return (
    <svg width={1280} height={720} style={{position: 'absolute', opacity: interpolate(frame, [at, at + 10], [0, 1], CLAMP)}}>
      <line x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]} stroke={LINE} strokeWidth={4} />
      {on && frame >= at ? <circle cx={dot[0]} cy={dot[1]} r={9} fill={color} /> : null}
    </svg>
  );
};

const Text = ({x, y, at = 0, size = 22, color = GRAY, children}) => (
  <div style={{position: 'absolute', left: x, top: y, fontSize: size, color, opacity: useIn(at)}}>{children}</div>
);

export const Architecture = ({lang}) => {
  const t = strings[lang].arch;
  const box = ([label, note]) => ({label, note});
  return (
    <Scene lang={lang} title={t.title} sub={t.sub}>
      <Wire from={[300, 220]} to={[500, 340]} at={30} />
      <Wire from={[300, 370]} to={[500, 370]} at={30} />
      <Wire from={[300, 520]} to={[500, 400]} at={30} />
      <Wire from={[780, 340]} to={[980, 220]} at={60} />
      <Wire from={[780, 370]} to={[980, 370]} at={60} />
      <Wire from={[780, 400]} to={[980, 520]} at={60} />
      <Box x={60} y={170} at={0} {...box(t.app)} />
      <Box x={60} y={320} at={6} {...box(t.browser)} />
      <Box x={60} y={470} at={12} {...box(t.agent)} />
      <Box x={500} y={250} w={280} h={240} at={20} hot {...box(t.engine)} />
      <Box x={980} y={170} at={45} {...box(t.win)} />
      <Box x={980} y={320} at={51} {...box(t.android)} />
      <Box x={980} y={470} at={57} {...box(t.iphone)} />
      <Text x={300} y={620} at={90}>{t.foot}</Text>
    </Scene>
  );
};

const Screen = ({t, x, label, changedAt, sent, judgedAt}) => {
  const frame = useCurrentFrame();
  const changed = frame >= changedAt;
  return (
    <>
      <div style={{position: 'absolute', left: x, top: 190, width: 250, height: 170, borderRadius: 14, background: '#fff', border: `2px solid ${LINE}`}}>
        <div style={{position: 'absolute', left: 16, top: 18, width: 180, height: 14, background: LINE}} />
        <div style={{position: 'absolute', left: 16, top: 46, width: 130, height: 14, background: LINE}} />
        {changed ? <div style={{position: 'absolute', left: 60, top: 100, width: 170, height: 44, borderRadius: 10, background: BLUE, color: '#fff', fontSize: 18, textAlign: 'center', lineHeight: '44px'}}>{t.popup}</div> : null}
      </div>
      <Text x={x} y={372}>{label}</Text>
      <Text x={x} y={404} at={judgedAt} color={sent ? BLUE : GRAY}>{sent ? t.sent : t.same}</Text>
    </>
  );
};

const fill = (text, ...values) => values.reduce((out, v, i) => out.replace(`{${i}}`, v), text);

export const ChangeDetection = ({lang}) => {
  const t = strings[lang].change;
  const d = data.stream;
  return (
    <Scene lang={lang} title={t.title} sub={t.sub}>
      <Screen t={t} x={80} label={t.first} changedAt={999} judgedAt={10} sent />
      <Screen t={t} x={370} label={`${t.f} 2`} changedAt={999} judgedAt={25} />
      <Screen t={t} x={660} label={`${t.f} 3`} changedAt={999} judgedAt={40} />
      <Screen t={t} x={950} label={`${t.f} 4`} changedAt={60} judgedAt={65} sent />
      <Box x={140} y={490} w={460} h={140} at={90} label={`${t.poll}  ${d.poll_ms} ms`} note={fill(t.cpu, d.poll_cpu)} />
      <Box x={680} y={490} w={460} h={140} at={105} hot label={`${t.stream}  ${d.stream_ms} ms`} note={fill(t.cpu2, d.stream_cpu)} />
    </Scene>
  );
};

export const ModelCalls = ({lang}) => {
  const frame = useCurrentFrame();
  const t = strings[lang].calls;
  const row = (y, n, at, hot) =>
    Array.from({length: n}, (_, i) => (
      <Box key={`${y}-${i}`} x={250 + i * 190} y={y} w={170} h={90} at={at + i * 12} hot={hot} label={`${t.call} ${i + 1}`} />
    ));
  return (
    <Scene lang={lang} title={t.title} sub={t.sub}>
      <Text x={60} y={222} size={28} color={INK}>{t.one}</Text>
      {row(195, data.calls.before, 10, false)}
      <Text x={60} y={392} size={28} color={INK}>fast-computer-use</Text>
      {row(365, data.calls.after, 80, true)}
      <Text x={250} y={500} at={120} size={30} color={INK}>
        {fill(t.tokens, data.calls.tokens_before.toLocaleString('en-US'), data.calls.tokens_after.toLocaleString('en-US'))}
      </Text>
      <Text x={250} y={550} at={135}>{t.foot}</Text>
      <div style={{position: 'absolute', left: 250, top: 620, height: 8, borderRadius: 4, background: BLUE, width: interpolate(frame, [0, 170], [0, 780], CLAMP)}} />
    </Scene>
  );
};

export const Relay = ({lang}) => {
  const t = strings[lang].relay;
  return (
    <Scene lang={lang} title={t.title} sub={t.sub}>
      <Wire from={[340, 270]} to={[500, 270]} at={20} />
      <Wire from={[780, 270]} to={[940, 270]} at={30} />
      <Wire from={[940, 490]} to={[780, 490]} at={60} color={INK} />
      <Wire from={[500, 490]} to={[340, 490]} at={70} color={INK} />
      <Box x={60} y={200} w={280} h={140} at={0} label={t.device} note="SCStream / PrintWindow / X11 / adb" />
      <Box x={500} y={200} w={280} h={140} at={10} hot label={t.engine} note={t.gate} />
      <Box x={940} y={200} w={280} h={140} at={20} label={t.view} note="MJPEG" />
      <Box x={940} y={420} w={280} h={140} at={40} label={t.input} note="POST /api/input" />
      <Box x={500} y={420} w={280} h={140} at={50} hot label={t.engine} note={t.guard} />
      <Box x={60} y={420} w={280} h={140} at={60} label={t.target} note="CGEvent / SendInput / XTest / adb" />
    </Scene>
  );
};

const Bars = ({t, y, label, before, after, unit, at}) => {
  const p = useIn(at);
  const max = Math.max(before, after);
  const bar = (dy, v, color, name) => (
    <>
      <Text x={300} y={y + dy} size={20}>{name}</Text>
      <div style={{position: 'absolute', left: 390, top: y + dy + 2, height: 24, borderRadius: 6, background: color, width: (v / max) * 620 * p}} />
      <Text x={400 + (v / max) * 620 * p} y={y + dy} size={20} color={INK}>{v.toLocaleString()}{unit}</Text>
    </>
  );
  return (
    <>
      <Text x={60} y={y + 14} size={26} color={INK}>{label}</Text>
      {bar(0, before, GRAY, t.before)}
      {bar(32, after, BLUE, t.after)}
    </>
  );
};

export const BeforeAfter = ({lang}) => {
  const t = strings[lang].ba;
  return (
    <Scene lang={lang} title={t.title} sub={t.note}>
      {data.bars.map((b, i) => (
        <Bars key={b.key} t={t} y={150 + i * 110} at={i * 25} label={t.bars[i]} before={b.before} after={b.after} unit={b.unit ? t[b.unit] : ''} />
      ))}
    </Scene>
  );
};
