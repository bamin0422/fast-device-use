// README diagrams. Every number comes from data.json; every label from i18n.json.
// All content is drawn here. No screen captures, logos or characters.
import React from 'react';
import {AbsoluteFill, interpolate, useCurrentFrame} from 'remotion';
import data from './data.json';
import strings from './i18n.json';

export const W = 1200;
export const H = 630;
export const FPS = 30;
export const FRAMES = 240; // 8 s

// Loop: the finished diagram shows first (README poster, and the frame a paused GIF shows),
// fades out, builds again, and holds the finished diagram until the loop restarts.
const HOLD_START = 30;
const FADE_END = 40;
const DONE = 10_000; // "animation finished" for the opening hold

const INK = '#1f2328';
const SUB = '#59636e';
const LINE = '#d1d9e0';
const BEFORE = '#9aa4ae';
const AFTER = '#0969da';
const CLAMP = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'};

/** Animation clock: DONE during the opening hold, then 0.. from the rebuild. */
const useClock = () => {
  const t = useCurrentFrame();
  if (t < FADE_END) return {f: DONE, opacity: interpolate(t, [HOLD_START, FADE_END], [1, 0], CLAMP)};
  return {f: t - FADE_END, opacity: 1};
};

const appear = (f, at, len = 10) => interpolate(f, [at, at + len], [0, 1], CLAMP);
const fill = (text, ...values) => values.reduce((out, v, i) => out.replace(`{${i}}`, v), text);
const num = (v) => v.toLocaleString('en-US');

const Frame = ({lang, title, opacity, children}) => (
  <AbsoluteFill lang={lang} style={{background: '#ffffff', fontFamily: strings[lang].font, color: INK}}>
    <div style={{position: 'absolute', inset: 0, border: `3px solid ${LINE}`, borderRadius: 0}} />
    <div style={{position: 'absolute', inset: 0, opacity}}>
      <div style={{position: 'absolute', left: 48, top: 34, fontSize: 44, fontWeight: 700, letterSpacing: -0.5}}>{title}</div>
      {children}
    </div>
  </AbsoluteFill>
);

const Text = ({x, y, size = 30, color = INK, weight = 500, o = 1, w, align = 'left', wrap = false, children}) => (
  <div style={{position: 'absolute', left: x, top: y, width: w, textAlign: align, fontSize: size, fontWeight: weight, color, opacity: o, whiteSpace: wrap ? 'normal' : 'nowrap', lineHeight: 1.25, wordBreak: 'keep-all', overflowWrap: 'anywhere'}}>
    {children}
  </div>
);

/* (가) 흐름 비교 ------------------------------------------------------------------ */

const Thumb = ({crop}) => (
  <div style={{position: 'relative', width: 76, height: 50, border: `3px solid ${INK}`, borderRadius: 6, background: crop ? '#fff' : BEFORE}}>
    {crop ? <div style={{position: 'absolute', left: 36, top: 18, width: 26, height: 18, background: AFTER, borderRadius: 3}} /> : null}
  </div>
);

const Call = ({x, y, o, label, crop, hot}) => (
  <div
    style={{
      position: 'absolute', left: x, top: y, width: 150, height: 120, opacity: o, transform: `translateY(${(1 - o) * 14}px)`,
      border: `3px solid ${hot ? AFTER : LINE}`, borderRadius: 16, boxSizing: 'border-box', background: '#fff',
      display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 10,
    }}
  >
    <div style={{fontSize: 30, fontWeight: 700}}>{label}</div>
    <Thumb crop={crop} />
  </div>
);

const Lane = ({y, title, sub, color = INK}) => (
  <div style={{position: 'absolute', left: 48, top: y, width: 290, height: 120, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 4}}>
    <div style={{fontSize: 30, fontWeight: 700, color, lineHeight: 1.2, wordBreak: 'keep-all', overflowWrap: 'anywhere'}}>{title}</div>
    <div style={{fontSize: 26, color: SUB}}>{sub}</div>
  </div>
);

export const Flow = ({lang}) => {
  const {f, opacity} = useClock();
  const t = strings[lang].flow;
  const d = data.flow;
  const x0 = 360;
  const step = 162;
  const full = 700;
  const tokenAt = 120;
  const grow = (at) => interpolate(f, [at, at + 24], [0, 1], CLAMP);
  return (
    <Frame lang={lang} title={t.title} opacity={opacity}>
      <Lane y={120} title={t.lane_before} sub={t.full} />
      {Array.from({length: d.calls_before}, (_, i) => (
        <Call key={`b${i}`} x={x0 + i * step} y={120} o={appear(f, 6 + i * 12)} label={fill(t.call, i + 1)} />
      ))}
      <Lane y={270} title={t.lane_after} sub={t.crop} color={AFTER} />
      {Array.from({length: d.calls_after}, (_, i) => (
        <Call key={`a${i}`} x={x0 + i * step} y={270} o={appear(f, 70 + i * 14)} label={fill(t.call, i + 1)} crop hot />
      ))}
      <Text x={x0 + d.calls_after * step + 8} y={292} w={1152 - (x0 + d.calls_after * step + 8)} wrap size={26} color={SUB} o={appear(f, 100)}>{t.after_note}</Text>

      <Text x={48} y={430} w={x0 - 64} wrap size={30} weight={700} o={appear(f, tokenAt)}>{t.tokens}</Text>
      <div style={{position: 'absolute', left: x0, top: 428, height: 34, borderRadius: 6, background: BEFORE, width: full * grow(tokenAt)}} />
      <Text x={x0 + full * grow(tokenAt) + 14} y={426} size={30} weight={700} o={appear(f, tokenAt + 20)}>{num(d.tokens_before)}</Text>
      <div style={{position: 'absolute', left: x0, top: 478, height: 34, borderRadius: 6, background: AFTER, width: full * (d.tokens_after / d.tokens_before) * grow(tokenAt + 12)}} />
      <Text x={x0 + full * (d.tokens_after / d.tokens_before) + 14} y={476} size={30} weight={700} color={AFTER} o={appear(f, tokenAt + 32)}>{num(d.tokens_after)}</Text>

      <Text x={48} y={560} w={1104} wrap size={24} color={SUB}>{t.foot}</Text>
    </Frame>
  );
};

/* (나) 측정값 막대 ---------------------------------------------------------------- */

export const Bars = ({lang}) => {
  const {f, opacity} = useClock();
  const t = strings[lang].bars;
  const rows = data.bars.rows;
  const x0 = 360;
  const full = 560;
  const rowH = 84;
  const y0 = 140;
  const gap = 24; // space between the stability rows and the speed rows
  const fmt = (r, v) => (r.unit === 'count' ? fill(t.count, num(v)) : r.unit === 's' ? `${v.toFixed(r.digits ?? 2)} s` : `${num(v)} ms`);
  const rowY = (i) => y0 + i * rowH + (rows.slice(0, i + 1).some((r) => r.group !== rows[0].group) ? gap : 0);
  const last = rowY(rows.length - 1) + 62;
  return (
    <Frame lang={lang} title={t.title} opacity={opacity}>
      <div style={{position: 'absolute', right: 48, top: 46, display: 'flex', gap: 24, fontSize: 26, color: SUB, alignItems: 'center'}}>
        <span style={{width: 22, height: 22, background: BEFORE, borderRadius: 4}} />{t.before}
        <span style={{width: 22, height: 22, background: AFTER, borderRadius: 4, marginLeft: 8}} />{t.after}
      </div>
      {rows.map((r, i) => {
        const y = rowY(i);
        const at = 8 + i * 18;
        const gB = interpolate(f, [at, at + 18], [0, 1], CLAMP);
        const gA = interpolate(f, [at + 10, at + 28], [0, 1], CLAMP);
        const wA = full * (r.after / r.before);
        return (
          <React.Fragment key={r.key}>
            {i > 0 && r.group !== rows[i - 1].group ? <div style={{position: 'absolute', left: 48, right: 48, top: y - 8 - gap / 2, height: 2, background: LINE, opacity: appear(f, at)}} /> : null}
            <Text x={48} y={y + 10} size={30} weight={700} o={appear(f, at)}>{t.labels[r.key]}</Text>
            <div style={{position: 'absolute', left: x0, top: y + 4, height: 26, borderRadius: 5, background: BEFORE, width: full * gB}} />
            <Text x={x0 + full * gB + 12} y={y} size={26} color={SUB} o={appear(f, at + 12)}>{fmt(r, r.before)}</Text>
            <div style={{position: 'absolute', left: x0, top: y + 36, height: 26, borderRadius: 5, background: AFTER, width: wA * gA}} />
            <Text x={x0 + wA * gA + 12} y={y + 32} size={26} weight={700} color={AFTER} o={appear(f, at + 22)}>{fmt(r, r.after)}</Text>
          </React.Fragment>
        );
      })}
      <Text x={48} y={last + 22} w={1104} wrap size={24} color={SUB}>{t.scale}</Text>
      <Text x={48} y={last + 56} w={1104} wrap size={22} color={SUB}>{t.foot}</Text>
    </Frame>
  );
};

/* (다) 멈춤 판정 ------------------------------------------------------------------ */

export const Settle = ({lang}) => {
  const {f, opacity} = useClock();
  const t = strings[lang].settle;
  const d = data.settle;
  const ax0 = 300;
  const ax1 = 1120;
  const px = (s) => ax0 + ((ax1 - ax0) * s) / d.timeout_s;
  // The playhead runs over the time axis in 4 s of animation (to scale: 1 axis second = 2 animation seconds).
  const now = interpolate(f, [10, 10 + 4 * FPS], [0, d.timeout_s], CLAMP);
  const last = d.example_frames_s[d.example_frames_s.length - 1];
  const lanes = [
    {key: 'mac', label: t.mac, y: 190, quiet: d.quiet_s, lag: 0},
    // Android: frames that arrive within android_extra_s of the tap may show the screen before it, so they do not count
    // as the result (drawn hollow). The quiet window itself is android_quiet_s.
    {key: 'android', label: t.android, y: 350, quiet: d.android_quiet_s, lag: d.android_extra_s},
  ];
  return (
    <Frame lang={lang} title={t.title} opacity={opacity}>
      {lanes.map((l) => {
        const stopAt = last + l.quiet;
        const quietShown = interpolate(now, [last, stopAt], [0, 1], CLAMP);
        const stopped = now >= stopAt;
        return (
          <React.Fragment key={l.key}>
            <Text x={48} y={l.y + 22} size={30} weight={700} w={240} wrap>{l.label}</Text>
            <div style={{position: 'absolute', left: ax0, top: l.y + 40, width: ax1 - ax0, height: 3, background: LINE}} />
            {/* tap */}
            <div style={{position: 'absolute', left: px(0) - 2, top: l.y + 14, width: 4, height: 56, background: INK}} />
            {l.lag > 0 && (
              <>
                <div style={{position: 'absolute', left: px(0), top: l.y + 24, width: px(l.lag) - px(0), height: 34, background: '#eef1f4', borderRadius: 4, opacity: now > 0 ? 1 : 0}} />
                <Text x={48} y={l.y + 62} size={21} color={SUB} w={230} wrap o={now > 0 ? 1 : 0}>○ {fill(t.lag, num(l.lag))}</Text>
              </>
            )}
            {d.example_frames_s.map((s) => {
              const counted = s >= l.lag;
              return (
                <div key={s} style={{position: 'absolute', left: px(s) - 9, top: l.y + 32, width: 18, height: 18, borderRadius: 9, boxSizing: 'border-box', background: counted ? AFTER : '#ffffff', border: `3px solid ${AFTER}`, opacity: now >= s ? 1 : 0}} />
              );
            })}
            {/* quiet window */}
            <div style={{position: 'absolute', left: px(last), top: l.y + 60, height: 14, width: (px(stopAt) - px(last)) * quietShown, background: '#ddf4ff', border: quietShown > 0 ? `2px solid ${AFTER}` : 'none', boxSizing: 'border-box', borderRadius: 4}} />
            <Text x={px(last)} y={l.y + 80} size={24} color={SUB} o={quietShown >= 1 ? 1 : 0}>{fill(t.quiet, num(l.quiet))}</Text>
            <div style={{position: 'absolute', left: px(stopAt) - 3, top: l.y + 4, width: 6, height: 76, background: '#1a7f37', opacity: stopped ? 1 : 0, borderRadius: 3}} />
            <Text x={px(stopAt) + 14} y={l.y} size={26} weight={700} color="#1a7f37" o={stopped ? 1 : 0}>{t.stop}</Text>
          </React.Fragment>
        );
      })}
      <Text x={px(0) - 40} y={150} size={24} color={INK} weight={700}>{t.tap}</Text>
      <Text x={px(d.example_frames_s[0]) + 40} y={150} size={24} color={AFTER} weight={700}>● {t.frame}</Text>
      {/* axis */}
      <div style={{position: 'absolute', left: ax0, top: 486, width: ax1 - ax0, height: 3, background: INK}} />
      {[0, 0.5, 1, 1.5, 2].map((s) => (
        <React.Fragment key={s}>
          <div style={{position: 'absolute', left: px(s) - 1, top: 480, width: 3, height: 16, background: INK}} />
          <Text x={px(s) - 40} y={500} w={80} align="center" size={24} color={SUB}>{s.toFixed(1)}{t.unit === 's' ? ' s' : t.unit}</Text>
        </React.Fragment>
      ))}
      <div style={{position: 'absolute', left: px(now) - 1, top: 150, width: 3, height: 336, background: INK, opacity: f >= DONE || now >= d.timeout_s ? 0 : 0.35}} />
      <Text x={px(d.timeout_s) - 160} y={440} w={160} align="right" size={24} color={SUB}>{fill(t.limit, num(d.timeout_s))}</Text>
      <Text x={48} y={572} w={1104} wrap size={24} color={SUB}>{t.note}</Text>
    </Frame>
  );
};
