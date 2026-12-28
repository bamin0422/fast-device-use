// 브라우저 기록(CDP) 감시자: reactive.html 의 DOM 변화를 바인딩으로 받아 한 줄 JSON 으로 stdout 에 낸다.
// 사용: node cdp_watch.mjs <user-data-dir> <url 일부>
// 새 패키지 없이 Node 내장 WebSocket·fetch 만 쓴다. 포트는 고정하지 않고 DevToolsActivePort 에서 읽는다.
import { readFileSync, existsSync } from "node:fs";

const [dir, urlPart] = process.argv.slice(2);
const out = (o) => process.stdout.write(JSON.stringify({ ...o, rt: Date.now() }) + "\n");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

let port;
for (let i = 0; i < 100 && !port; i++) {
  const f = `${dir}/DevToolsActivePort`;
  if (existsSync(f)) port = readFileSync(f, "utf8").split("\n")[0].trim();
  else await sleep(100);
}
if (!port) { out({ k: "error", msg: "DevToolsActivePort 없음" }); process.exit(1); }

let page;
for (let i = 0; i < 100 && !page; i++) {
  try {
    const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
    page = list.find((p) => p.type === "page" && p.url.includes(urlPart));
  } catch {}
  if (!page) await sleep(100);
}
if (!page) { out({ k: "error", msg: "대상 탭 없음" }); process.exit(1); }

const ws = new WebSocket(page.webSocketDebuggerUrl);
let id = 0;
const send = (method, params = {}) => ws.send(JSON.stringify({ id: ++id, method, params }));

// 페이지 안에서 도는 감시 코드: 변화가 생기면 바로 __scu(JSON) 를 부른다.
const PROBE = `(() => {
  if (window.__scuOn) return "already"; window.__scuOn = 1;
  const send = (o) => __scu(JSON.stringify({ ...o, t: Date.now() }));
  const c = (el) => { const r = el.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; };
  const $ = (id) => document.getElementById(id);
  let lt = null, lg = null, lp = null, ll = null;
  const check = () => {
    const toast = $("toast");
    if (toast && toast.style.display === "block") { if (toast.textContent !== lt) { lt = toast.textContent; send({ k: "toast", text: lt }); } } else lt = null;
    const go = $("go");
    if (go && go.style.display === "block") { if (go.dataset.trial !== lg) { lg = go.dataset.trial; send({ k: "go", trial: +lg, ...c(go) }); } } else lg = null;
    const p = $("prompt");
    if (p && p.textContent) { if (p.textContent !== lp) { lp = p.textContent; send({ k: "prompt", text: lp, q: c($("q")) }); } } else lp = null;
    const lis = [...document.querySelectorAll("#list li")];
    const key = lis.map((l) => l.textContent).join("|");
    if (lis.length && key !== ll) { ll = key; send({ k: "list", items: lis.map((l) => ({ text: l.textContent, ...c(l) })) }); }
    if (!lis.length) ll = null;
  };
  new MutationObserver(check).observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true });
  send({ k: "ready", start: c($("start")), dpr: devicePixelRatio });
  return "installed";
})()`;

ws.onopen = () => {
  send("Runtime.enable");
  send("Runtime.addBinding", { name: "__scu" });
  send("Runtime.evaluate", { expression: PROBE });
};
ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data);
  if (m.method === "Runtime.bindingCalled" && m.params.name === "__scu") out(JSON.parse(m.params.payload));
};
ws.onerror = () => out({ k: "error", msg: "websocket" });
ws.onclose = () => { out({ k: "closed" }); process.exit(0); };
