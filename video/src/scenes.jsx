// All content here is synthetic. No screen captures.
import React from 'react';
import {AbsoluteFill, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import data from './data.json';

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

const Scene = ({title, sub, children}) => (
  <AbsoluteFill style={{background: '#f5f7fc', fontFamily: '-apple-system, "Apple SD Gothic Neo", sans-serif', color: INK}}>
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

export const Architecture = () => (
  <Scene title="tapfar 구조" sub="앱·브라우저·AI 에이전트가 같은 엔진을 씁니다">
    <Wire from={[300, 220]} to={[500, 340]} at={30} />
    <Wire from={[300, 370]} to={[500, 370]} at={30} />
    <Wire from={[300, 520]} to={[500, 400]} at={30} />
    <Wire from={[780, 340]} to={[980, 220]} at={60} />
    <Wire from={[780, 370]} to={[980, 370]} at={60} />
    <Wire from={[780, 400]} to={[980, 520]} at={60} />
    <Box x={60} y={170} at={0} label="Tauri 데스크톱 앱" note="엔진을 띄워 화면을 연다" />
    <Box x={60} y={320} at={6} label="브라우저" note="로컬 HTTP + 토큰" />
    <Box x={60} y={470} at={12} label="AI 에이전트" note="MCP" />
    <Box x={500} y={250} w={280} h={240} at={20} hot label="tapfar 엔진" note="화면 수신 · 변화 감지 · 조작" />
    <Box x={980} y={170} at={45} label="Mac 창" note="실기 확인" />
    <Box x={980} y={320} at={51} label="Android (adb)" note="실기 미확인" />
    <Box x={980} y={470} at={57} label="iPhone 미러링" note="실기 미확인" />
    <Text x={420} y={620} at={90}>앱과 브라우저는 엔진이 주는 같은 화면을 씁니다</Text>
  </Scene>
);

const Screen = ({x, label, changedAt, sent, judgedAt}) => {
  const frame = useCurrentFrame();
  const changed = frame >= changedAt;
  return (
    <>
      <div style={{position: 'absolute', left: x, top: 190, width: 250, height: 170, borderRadius: 14, background: '#fff', border: `2px solid ${LINE}`}}>
        <div style={{position: 'absolute', left: 16, top: 18, width: 180, height: 14, background: LINE}} />
        <div style={{position: 'absolute', left: 16, top: 46, width: 130, height: 14, background: LINE}} />
        {changed ? <div style={{position: 'absolute', left: 60, top: 100, width: 170, height: 44, borderRadius: 10, background: BLUE, color: '#fff', fontSize: 18, textAlign: 'center', lineHeight: '44px'}}>알림이 떴습니다</div> : null}
      </div>
      <Text x={x} y={372}>{label}</Text>
      <Text x={x} y={404} at={judgedAt} color={sent ? BLUE : GRAY}>{sent ? '달라짐 → 보냄' : '같음 → 버림'}</Text>
    </>
  );
};

export const ChangeDetection = () => (
  <Scene title="바뀐 화면만 보냅니다" sub="4픽셀 간격 화소를 직전에 보낸 프레임과 비교, 0.1% 이상 다를 때만 전송">
    <Screen x={80} label="프레임 1 (첫 화면)" changedAt={999} judgedAt={10} sent />
    <Screen x={370} label="프레임 2" changedAt={999} judgedAt={25} />
    <Screen x={660} label="프레임 3" changedAt={999} judgedAt={40} />
    <Screen x={950} label="프레임 4" changedAt={60} judgedAt={65} sent />
    <Box x={140} y={490} w={460} h={140} at={90} label={`스크린샷 반복  ${data.stream.poll_ms} ms`} note={`CPU ${data.stream.poll_cpu}초`} />
    <Box x={680} y={490} w={460} h={140} at={105} hot label={`변화 스트림  ${data.stream.stream_ms} ms`} note={`CPU ${data.stream.stream_cpu}초 · 변화 20번 감지 중앙값`} />
  </Scene>
);

export const ModelCalls = () => {
  const frame = useCurrentFrame();
  const row = (y, n, at, hot) =>
    Array.from({length: n}, (_, i) => (
      <Box key={`${y}-${i}`} x={250 + i * 190} y={y} w={170} h={90} at={at + i * 12} hot={hot} label={`호출 ${i + 1}`} />
    ));
  return (
    <Scene title="모델을 덜 부릅니다" sub="아는 동작은 한 번에 넘기고, 화면은 바뀐 곳만 돌려받습니다">
      <Text x={60} y={222} size={28} color={INK}>하나씩</Text>
      {row(195, data.calls.before, 10, false)}
      <Text x={60} y={392} size={28} color={INK}>tapfar</Text>
      {row(365, data.calls.after, 80, true)}
      <Text x={250} y={500} at={120} size={30} color={INK}>
        이미지 토큰 {data.calls.tokens_before.toLocaleString()} → {data.calls.tokens_after.toLocaleString()} (추정)
      </Text>
      <Text x={250} y={550} at={135}>둘째 줄의 호출 1은 "클릭·입력·Enter·확인"을 한꺼번에 실행합니다</Text>
      <div style={{position: 'absolute', left: 250, top: 620, height: 8, borderRadius: 4, background: BLUE, width: interpolate(frame, [0, 170], [0, 780], CLAMP)}} />
    </Scene>
  );
};

export const Relay = () => (
  <Scene title="화면은 받고, 조작은 보냅니다" sub="127.0.0.1 · 실행마다 새 토큰 · 바뀐 JPEG만">
    <Wire from={[340, 270]} to={[500, 270]} at={20} />
    <Wire from={[780, 270]} to={[940, 270]} at={30} />
    <Wire from={[940, 490]} to={[780, 490]} at={60} color={INK} />
    <Wire from={[500, 490]} to={[340, 490]} at={70} color={INK} />
    <Box x={60} y={200} w={280} h={140} at={0} label="기기 화면" note="SCStream / adb screencap" />
    <Box x={500} y={200} w={280} h={140} at={10} hot label="엔진" note="바뀐 프레임만 통과" />
    <Box x={940} y={200} w={280} h={140} at={20} label="보는 화면" note="MJPEG" />
    <Box x={940} y={420} w={280} h={140} at={40} label="누르기·입력" note="POST /api/input" />
    <Box x={500} y={420} w={280} h={140} at={50} hot label="엔진" note="가려진 창이면 거부" />
    <Box x={60} y={420} w={280} h={140} at={60} label="기기" note="CGEvent / adb input" />
  </Scene>
);

const Bars = ({y, label, before, after, unit, at}) => {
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
      {bar(0, before, GRAY, '이전')}
      {bar(32, after, BLUE, '이후')}
    </>
  );
};

export const BeforeAfter = () => (
  <Scene title="이전과 이후" sub={data.note}>
    {data.bars.map((b, i) => (
      <Bars key={b.label} y={150 + i * 110} at={i * 25} {...b} />
    ))}
  </Scene>
);
