package fdu;

import android.app.UiAutomation;
import android.graphics.Rect;
import android.net.LocalServerSocket;
import android.net.LocalSocket;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;

/**
 * 기기 안에 상주하는 조작 에이전트(fast-device-use Android 경로).
 *
 * adb shell CLASSPATH=/data/local/tmp/fdu-agent.dex:/system/framework/uiautomator.jar app_process / fdu.Agent
 *
 * UiAutomation 연결을 한 번만 맺어 두고, 로컬 소켓(localabstract:fdu-agent)으로 한 줄짜리 JSON 명령을 받는다.
 * `uiautomator dump` 가 매번 하는 일(새 프로세스, 접근성 연결, waitForIdle(1000ms), XML 직렬화)을 건너뛴다.
 *
 * 수명: 한 번 연결을 받은 뒤 마지막 연결이 끊기고 2초 동안 새 연결이 없거나, 명령 없이 idle ms(두 번째 인자, 기본 120000)가 지나면
 * 스스로 끝나고 /data/local/tmp 의 dex·로그를 지운다. 호스트가 죽거나 USB 가 빠져도 UiAutomation 연결이 남지 않는다.
 */
public final class Agent {
    static UiAutomation ua;
    static final Object EVT = new Object();
    static volatile long lastEvent = SystemClock.uptimeMillis();
    static volatile long eventSeq = 0;
    static volatile long lastAction = 0;  // 마지막 입력 시각. 조용함은 입력 뒤부터 센다
    static volatile int running = 0;  // 처리 중인 명령 수(긴 find·click 도중에 감시 스레드가 끝내지 않도록)
    static volatile long actionStart = 0; // 마지막 입력을 넣기 시작한 시각(events 의 기준)
    static volatile long lastCmd = SystemClock.uptimeMillis();
    static int active = 0;                // 열린 연결 수(EVT 로 잠근다)
    static boolean served = false;        // 한 번이라도 연결을 받았는가(띄운 직후 호스트가 붙기 전에 끝나지 않도록)
    static final int RING = 64;
    static final long[] EV_AT = new long[RING];
    static final int[] EV_TYPE = new int[RING];
    static int evN = 0;
    static final String DEX = "/data/local/tmp/fdu-agent.dex", LOG = "/data/local/tmp/fdu-agent.log";

    public static void main(String[] args) throws Exception {
        Class<?> c = Class.forName("com.android.uiautomator.core.UiAutomationShellWrapper");
        Object w = c.getDeclaredConstructor().newInstance();
        c.getMethod("connect").invoke(w);
        try {  // 화면에 그려진 모든 뷰를 보게 한다(uiautomator dump 와 같은 설정)
            c.getMethod("setCompressedLayoutHierarchy", boolean.class).invoke(w, false);
        } catch (Throwable ignored) {
        }
        ua = (UiAutomation) c.getMethod("getUiAutomation").invoke(w);
        try {  // 웹 화면(Chrome 등)도 트리를 내놓게 한다
            android.accessibilityservice.AccessibilityServiceInfo info = ua.getServiceInfo();
            info.flags |= android.accessibilityservice.AccessibilityServiceInfo.FLAG_INCLUDE_NOT_IMPORTANT_VIEWS
                    | android.accessibilityservice.AccessibilityServiceInfo.FLAG_REPORT_VIEW_IDS
                    | android.accessibilityservice.AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS
                    | 0x8 /* FLAG_REQUEST_ENHANCED_WEB_ACCESSIBILITY */;
            ua.setServiceInfo(info);
        } catch (Throwable ignored) {
        }
        ua.setOnAccessibilityEventListener(new UiAutomation.OnAccessibilityEventListener() {
            public void onAccessibilityEvent(AccessibilityEvent e) {
                synchronized (EVT) {
                    lastEvent = SystemClock.uptimeMillis();
                    eventSeq++;
                    EV_AT[evN % RING] = lastEvent;
                    EV_TYPE[evN % RING] = e.getEventType();
                    evN++;
                    EVT.notifyAll();
                }
            }
        });
        String name = args.length > 0 ? args[0] : "fdu-agent";
        final long idleMs = args.length > 1 ? Long.parseLong(args[1]) : 120000L;
        Thread dog = new Thread(new Runnable() {
            public void run() {
                while (true) {
                    SystemClock.sleep(1000);
                    long quiet = SystemClock.uptimeMillis() - lastCmd;
                    boolean gone;
                    synchronized (EVT) { gone = served && active == 0; }
                    if (running == 0 && (quiet > idleMs || (gone && quiet > 2000))) quit();
                }
            }
        });
        dog.setDaemon(true);
        dog.start();
        LocalServerSocket ss = new LocalServerSocket(name);
        System.out.println("fdu-agent ready " + name);
        System.out.flush();
        while (true) {
            final LocalSocket s = ss.accept();
            int uid;
            try { uid = s.getPeerCredentials().getUid(); } catch (Throwable e) { uid = -1; }
            if (uid != 0 && uid != 2000) {  // adbd(shell)·root 만 받는다. 기기의 다른 앱이 붙어 입력을 넣지 못하게 한다
                try { s.close(); } catch (Throwable ignored) { }
                continue;
            }
            Thread t = new Thread(new Runnable() {
                public void run() { serve(s); }
            });
            t.setDaemon(true);
            t.start();
        }
    }

    static void quit() {
        new File(DEX).delete();
        new File(LOG).delete();
        System.exit(0);
    }

    static void serve(LocalSocket s) {
        synchronized (EVT) { active++; served = true; }
        lastCmd = SystemClock.uptimeMillis();
        try {
            BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(), "UTF-8"));
            OutputStream out = s.getOutputStream();
            String line;
            while ((line = in.readLine()) != null) {
                lastCmd = SystemClock.uptimeMillis();
                JSONObject res;
                long t0 = SystemClock.uptimeMillis();
                synchronized (EVT) { running++; }
                try {
                    res = handle(new JSONObject(line));
                } catch (Throwable e) {
                    res = new JSONObject();
                    res.put("ok", false);
                    res.put("error", e.toString());
                } finally {
                    synchronized (EVT) { running--; }
                }
                res.put("agent_ms", SystemClock.uptimeMillis() - t0);
                out.write((res.toString() + "\n").getBytes("UTF-8"));
                out.flush();
                lastCmd = SystemClock.uptimeMillis();
            }
        } catch (Throwable ignored) {
        } finally {
            try { s.close(); } catch (Throwable ignored) { }
            synchronized (EVT) { active--; }
            lastCmd = SystemClock.uptimeMillis();
        }
    }

    static JSONObject handle(JSONObject q) throws Exception {
        String op = q.getString("op");
        JSONObject r = new JSONObject();
        r.put("ok", true);
        if (op.equals("ping")) {
            return r;
        } else if (op.equals("dump")) {
            r.put("nodes", dump());
        } else if (op.equals("tap")) {
            tap((float) q.getDouble("x"), (float) q.getDouble("y"));
        } else if (op.equals("swipe")) {
            swipe((float) q.getDouble("x0"), (float) q.getDouble("y0"), (float) q.getDouble("x1"),
                    (float) q.getDouble("y1"), q.optInt("ms", 200));
        } else if (op.equals("key")) {
            key(q.getInt("code"));
        } else if (op.equals("pkg")) {
            AccessibilityNodeInfo root = ua.getRootInActiveWindow();
            r.put("pkg", root == null || root.getPackageName() == null ? "" : root.getPackageName().toString());
        } else if (op.equals("find")) {  // 이름(글자·설명·resource-id)으로 찾되, 나타날 때까지 이벤트를 기다린다
            AccessibilityNodeInfo n = waitNode(q.getString("text"), q.optLong("timeout", 0), q.optBoolean("exact"), q.optString("pkg", ""));
            if (n == null) { notFound(r, q); return r; }
            r.put("node", nodeJson(n));
        } else if (op.equals("click")) {  // 찾기 + 누르기를 기기 안에서 한 번에
            AccessibilityNodeInfo n = waitNode(q.getString("text"), q.optLong("timeout", 0), q.optBoolean("exact"), q.optString("pkg", ""));
            if (n == null) { notFound(r, q); return r; }
            String pk = q.optString("pkg", "");  // 누르기 직전에 앞 화면 앱을 다시 확인한다
            if (pk.length() > 0 && !pk.equals(String.valueOf(n.getPackageName()))) { notFound(r, q); return r; }
            Rect b = new Rect();
            n.getBoundsInScreen(b);
            tap(b.exactCenterX(), b.exactCenterY());
            r.put("node", nodeJson(n));
        } else if (op.equals("set_text")) {  // 커서가 있는 입력란에 글자를 넣는다(한글 가능)
            AccessibilityNodeInfo n = null;
            long deadline = SystemClock.uptimeMillis() + q.optLong("timeout", 1000);
            while (true) {
                AccessibilityNodeInfo root = ua.getRootInActiveWindow();
                n = root == null ? null : root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
                if ((n != null && n.isEditable()) || SystemClock.uptimeMillis() > deadline) break;
                waitEvent(50);
            }
            if (n == null || !n.isEditable()) { r.put("ok", false); r.put("error", "no focused field"); return r; }
            actionStart = SystemClock.uptimeMillis();  // 앞 단계의 클릭 이벤트를 이번 입력의 것으로 보지 않도록
            Bundle a = new Bundle();
            a.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, q.getString("text"));
            r.put("ok", n.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, a));
            lastAction = SystemClock.uptimeMillis();
        } else if (op.equals("events")) {  // 마지막 입력 뒤에 온 접근성 이벤트(종류, 입력 시작 뒤 ms)
            JSONArray ev = new JSONArray();
            long base = actionStart;
            synchronized (EVT) {
                for (int i = Math.max(0, evN - RING); i < evN; i++) {
                    if (EV_AT[i % RING] >= base) ev.put(new JSONArray().put(EV_TYPE[i % RING]).put(EV_AT[i % RING] - base));
                }
            }
            r.put("events", ev);
            r.put("since_ms", SystemClock.uptimeMillis() - base);
        } else if (op.equals("idle")) {  // 접근성 이벤트가 quiet ms 동안 없을 때까지(상한 timeout)
            r.put("idle", waitQuiet(q.optLong("quiet", 150), q.optLong("timeout", 3000)));
        } else {
            r.put("ok", false);
            r.put("error", "unknown op " + op);
        }
        return r;
    }

    // ---- 화면 트리 ----------------------------------------------------------------

    static JSONArray dump() throws Exception {
        JSONArray out = new JSONArray();
        AccessibilityNodeInfo root = ua.getRootInActiveWindow();
        if (root != null) walk(root, out, 0);
        return out;
    }

    static void walk(AccessibilityNodeInfo n, JSONArray out, int depth) throws Exception {
        if (n == null || depth > 80) return;
        CharSequence t = n.getText(), d = n.getContentDescription();
        if ((t != null && t.length() > 0) || (d != null && d.length() > 0) || n.isClickable() || n.isEditable())
            out.put(nodeJson(n));
        for (int i = 0; i < n.getChildCount(); i++) walk(n.getChild(i), out, depth + 1);
    }

    static JSONObject nodeJson(AccessibilityNodeInfo n) throws Exception {
        Rect b = new Rect();
        n.getBoundsInScreen(b);
        JSONObject o = new JSONObject();
        CharSequence t = n.getText(), d = n.getContentDescription(), cls = n.getClassName();
        o.put("text", t == null ? "" : t.toString());
        o.put("desc", d == null ? "" : d.toString());
        o.put("id", n.getViewIdResourceName() == null ? "" : n.getViewIdResourceName());
        o.put("cls", cls == null ? "" : cls.toString());
        o.put("b", new JSONArray().put(b.left).put(b.top).put(b.right).put(b.bottom));
        if (n.isClickable()) o.put("click", true);
        if (n.isEditable()) o.put("edit", true);
        if (n.isFocused()) o.put("focus", true);
        return o;
    }

    static String norm(CharSequence s) {
        return s == null ? "" : s.toString().replace(" ", "").replace("\n", "").toLowerCase();
    }

    /** 이름이 들어 있는 노드 중 가장 짧은 이름(가장 딱 맞는 것). 화면 밖·크기 0 은 뺀다. */
    static void notFound(JSONObject r, JSONObject q) throws Exception {
        AccessibilityNodeInfo root = ua.getRootInActiveWindow();
        String cur = root == null || root.getPackageName() == null ? "" : root.getPackageName().toString();
        String pk = q.optString("pkg", "");
        r.put("ok", false);
        r.put("pkg", cur);
        r.put("error", pk.length() > 0 && !pk.equals(cur) ? "wrong_pkg" : "not found");
    }

    static AccessibilityNodeInfo findNode(String want, boolean exact, String pkg) {
        AccessibilityNodeInfo root = ua.getRootInActiveWindow();
        if (root == null) return null;
        if (pkg.length() > 0 && !pkg.equals(String.valueOf(root.getPackageName()))) return null;
        String w = norm(want);
        List<AccessibilityNodeInfo> stack = new ArrayList<AccessibilityNodeInfo>();
        stack.add(root);
        AccessibilityNodeInfo best = null;
        int bestLen = Integer.MAX_VALUE;
        Rect b = new Rect();
        while (!stack.isEmpty()) {
            AccessibilityNodeInfo n = stack.remove(stack.size() - 1);
            if (n == null) continue;
            for (CharSequence cs : new CharSequence[]{n.getText(), n.getContentDescription(), n.getViewIdResourceName()}) {
                String s = norm(cs);
                if (s.length() > 0 && (exact ? s.equals(w) : s.contains(w)) && s.length() < bestLen) {
                    n.getBoundsInScreen(b);
                    if (b.width() > 0 && b.height() > 0 && n.isVisibleToUser()) {
                        best = n;
                        bestLen = s.length();
                    }
                }
            }
            for (int i = n.getChildCount() - 1; i >= 0; i--) stack.add(n.getChild(i));
        }
        return best;
    }

    static AccessibilityNodeInfo waitNode(String want, long timeout, boolean exact, String pkg) {
        long deadline = SystemClock.uptimeMillis() + timeout;
        while (true) {
            long seq = eventSeq;
            AccessibilityNodeInfo n = findNode(want, exact, pkg);
            if (n != null) return n;
            long left = deadline - SystemClock.uptimeMillis();
            if (left <= 0) return null;
            synchronized (EVT) {  // 화면이 바뀌었다는 접근성 이벤트가 오면 바로 다시 본다(상한 250ms)
                if (eventSeq == seq) {
                    try { EVT.wait(Math.min(left, 250)); } catch (InterruptedException ignored) { }
                }
            }
        }
    }

    static void waitEvent(long ms) {
        synchronized (EVT) {
            try { EVT.wait(ms); } catch (InterruptedException ignored) { }
        }
    }

    static boolean waitQuiet(long quiet, long timeout) {
        long deadline = SystemClock.uptimeMillis() + timeout;
        while (true) {
            long now = SystemClock.uptimeMillis();
            long since = now - Math.max(lastEvent, lastAction);
            if (since >= quiet) return true;
            if (now >= deadline) return false;
            waitEvent(Math.min(quiet - since, deadline - now));
        }
    }

    // ---- 입력 ----------------------------------------------------------------------

    static void motion(long down, int action, float x, float y) {
        MotionEvent e = MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, x, y, 0);
        e.setSource(InputDevice.SOURCE_TOUCHSCREEN);
        ua.injectInputEvent(e, true);
        e.recycle();
        lastAction = SystemClock.uptimeMillis();
    }

    static void tap(float x, float y) {
        long down = SystemClock.uptimeMillis();
        actionStart = down;
        motion(down, MotionEvent.ACTION_DOWN, x, y);
        motion(down, MotionEvent.ACTION_UP, x, y);
    }

    static void swipe(float x0, float y0, float x1, float y1, int ms) {
        long down = SystemClock.uptimeMillis();
        actionStart = down;
        motion(down, MotionEvent.ACTION_DOWN, x0, y0);
        int steps = Math.max(2, ms / 16);
        for (int i = 1; i <= steps; i++) {
            float f = (float) i / steps;
            SystemClock.sleep(ms / steps);
            motion(down, MotionEvent.ACTION_MOVE, x0 + (x1 - x0) * f, y0 + (y1 - y0) * f);
        }
        motion(down, MotionEvent.ACTION_UP, x1, y1);
    }

    static void key(int code) {
        long t = SystemClock.uptimeMillis();
        actionStart = t;
        ua.injectInputEvent(new KeyEvent(t, t, KeyEvent.ACTION_DOWN, code, 0), true);
        ua.injectInputEvent(new KeyEvent(t, SystemClock.uptimeMillis(), KeyEvent.ACTION_UP, code, 0), true);
        lastAction = SystemClock.uptimeMillis();
    }
}
