// fast-device-use Android 글자 붙여넣기 도우미. MIT 라이선스(저장소 LICENSE).
//
// adb `input text` 는 ASCII 만 넣는다. 이 도우미는 `app_process` 로 셸 권한(uid 2000)에서 돌며
//   1) 지금 클립보드를 읽어 두고, 2) 넣을 글자를 클립보드에 넣고, 3) 붙여넣기 키(KEYCODE_PASTE)를 보내
//   앱이 처리를 마칠 때까지 기다린 뒤, 4) 원래 클립보드를 되돌린다(원래 비어 있었으면 비운다).
// 앱을 설치하지 않고 기본 키보드도 바꾸지 않는다. 셸 권한으로 시스템 서비스를 부르는 방식은 scrcpy
// (Genymobile/scrcpy, Apache-2.0)의 서버와 같은 발상이며, 코드는 가져오지 않고 새로 썼다.
//
// 사용: CLASSPATH=<dex> app_process / FduPaste <UTF-8 글자의 base64>
// 출력(한 줄). 글자 내용은 출력하지 않는다.
//   ok restored             원래 클립보드를 되돌렸다
//   ok cleared              원래 비어 있어 비웠다
//   ok cleared:unread <이유> 원래 내용을 읽지 못해(권한 등) 되돌리지 못하고 비웠다
//   ok kept:<이유>          되돌리기·비우기가 실패해 넣은 글자가 클립보드에 남았다
//   error:<이유>            붙여넣지 못했다
// 숨은 API 는 기기마다 인자가 달라 이름으로 찾고 인자 형식에 맞춰 채운다.

import android.content.ClipData;
import android.content.ClipDescription;
import android.os.IBinder;
import android.os.PersistableBundle;
import android.os.SystemClock;
import android.util.Base64;
import android.view.InputDevice;
import android.view.KeyCharacterMap;
import android.view.KeyEvent;

import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;

public final class FduPaste {
    private static final String PKG = "com.android.shell";
    private static final int WAIT_FOR_FINISH = 2; // InputManager.INJECT_INPUT_EVENT_MODE_WAIT_FOR_FINISH

    private static Object service(String name, String stub) throws Exception {
        IBinder b = (IBinder) Class.forName("android.os.ServiceManager").getMethod("getService", String.class).invoke(null, name);
        if (b == null) throw new IllegalStateException("no " + name + " service");
        return Class.forName(stub).getMethod("asInterface", IBinder.class).invoke(null, b);
    }

    private static int currentUser() {
        try {
            return (Integer) Class.forName("android.app.ActivityManager").getMethod("getCurrentUser").invoke(null);
        } catch (Throwable t) {
            return 0;
        }
    }

    // 이름이 같은 메서드를 인자 수가 많은 것부터 불러 본다. String 첫째는 패키지, 나머지는 null(attributionTag),
    // int 첫째는 사용자 번호, 나머지는 0(deviceId 기본값). ClipData 자리에는 clip 을 넣는다.
    private static Object call(Object target, String name, ClipData clip) throws Exception {
        Method[] ms = target.getClass().getMethods();
        java.util.Arrays.sort(ms, (a, b) -> b.getParameterTypes().length - a.getParameterTypes().length);
        Exception last = null;
        int user = currentUser();
        for (Method m : ms) {
            if (!m.getName().equals(name)) continue;
            Class<?>[] ps = m.getParameterTypes();
            Object[] args = new Object[ps.length];
            boolean str = false, num = false, ok = true;
            for (int i = 0; i < ps.length; i++) {
                if (ps[i] == ClipData.class) args[i] = clip;
                else if (ps[i] == String.class) { args[i] = str ? null : PKG; str = true; }
                else if (ps[i] == int.class) { args[i] = num ? 0 : user; num = true; }
                else if (ps[i] == boolean.class) args[i] = false;
                else ok = false;
            }
            if (!ok) continue;
            try {
                return m.invoke(target, args);
            } catch (InvocationTargetException e) {
                last = e.getCause() instanceof Exception ? (Exception) e.getCause() : e;
            } catch (IllegalArgumentException e) {
                last = e;
            }
        }
        throw last != null ? last : new NoSuchMethodException(name);
    }

    private static void key(Object input, int action, long down) throws Exception {
        KeyEvent e = new KeyEvent(down, SystemClock.uptimeMillis(), action, KeyEvent.KEYCODE_PASTE, 0, 0,
                KeyCharacterMap.VIRTUAL_KEYBOARD, 0, 0, InputDevice.SOURCE_KEYBOARD);
        Method m = input.getClass().getMethod("injectInputEvent", android.view.InputEvent.class, int.class);
        Object r = m.invoke(input, e, WAIT_FOR_FINISH);
        if (r instanceof Boolean && !(Boolean) r) throw new IllegalStateException("paste key rejected");
    }

    private static String reason(Throwable t) {
        return t.getClass().getSimpleName();
    }

    public static void main(String[] argv) {
        System.out.println(run(argv));
        System.out.flush();
        System.exit(0); // 바인더 스레드가 남아도 바로 끝낸다
    }

    private static String run(String[] argv) {
        if (argv.length != 1) return "error:usage";
        String text;
        try {
            text = new String(Base64.decode(argv[0], Base64.DEFAULT), StandardCharsets.UTF_8);
        } catch (IllegalArgumentException e) {
            return "error:base64";
        }
        Object clipboard, input;
        try {
            clipboard = service("clipboard", "android.content.IClipboard$Stub");
            input = service("input", "android.hardware.input.IInputManager$Stub");
        } catch (Throwable t) {
            return "error:service " + reason(t);
        }
        ClipData saved = null;
        String keep = null;
        try {
            saved = (ClipData) call(clipboard, "getPrimaryClip", null);
        } catch (Throwable t) {
            keep = reason(t); // 원래 내용을 못 읽었다. 되돌리지 못하므로 붙여넣은 글자를 지운다.
        }
        ClipData clip = ClipData.newPlainText("fast-device-use", text);
        if (android.os.Build.VERSION.SDK_INT >= 33) {
            // 시스템 미리보기에 글자를 보이지 않게 한다(ClipDescription.EXTRA_IS_SENSITIVE).
            PersistableBundle extras = new PersistableBundle();
            extras.putBoolean("android.content.extra.IS_SENSITIVE", true);
            clip.getDescription().setExtras(extras);
        }
        try {
            call(clipboard, "setPrimaryClip", clip);
        } catch (Throwable t) {
            return "error:set " + reason(t);
        }
        String err = null;
        try {
            long down = SystemClock.uptimeMillis();
            key(input, KeyEvent.ACTION_DOWN, down);
            key(input, KeyEvent.ACTION_UP, down);
            SystemClock.sleep(150); // 앱이 키 처리 뒤 따로 클립보드를 읽는 경우(Compose 등)를 위한 여유
        } catch (Throwable t) {
            err = "error:paste " + reason(t);
        }
        try {
            if (saved != null && keep == null) {
                call(clipboard, "setPrimaryClip", saved);
                return err != null ? err : "ok restored";
            }
            call(clipboard, "clearPrimaryClip", null);
            return err != null ? err : (keep == null ? "ok cleared" : "ok cleared:unread " + keep);
        } catch (Throwable t) {
            return err != null ? err : "ok kept:" + reason(t);
        }
    }
}
