//! fast-computer-use 데스크톱 앱: 엔진(`fast-computer-use serve`)을 자식 프로세스로 띄우고, 엔진이 알려 준 로컬 주소를 창에 연다.
//! 엔진 경로는 FAST_COMPUTER_USE_BIN 환경 변수, 없으면 빌드한 저장소의 .venv, 그것도 없으면 PATH 의 fast-computer-use 다.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{BufRead, BufReader};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

struct Engine(Mutex<Child>);

fn engine_bin() -> String {
    if let Ok(bin) = std::env::var("FAST_COMPUTER_USE_BIN") {
        return bin;
    }
    let venv = if cfg!(windows) { ".venv/Scripts/fast-computer-use.exe" } else { ".venv/bin/fast-computer-use" };
    let repo = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..").join(venv);
    if repo.exists() {
        repo.to_string_lossy().into_owned()
    } else {
        "fast-computer-use".into()
    }
}

fn start_engine() -> Result<(Child, String), Box<dyn std::error::Error>> {
    let bin = engine_bin();
    let mut command = Command::new(&bin);
    command.arg("serve").stdout(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000); // CREATE_NO_WINDOW: 콘솔 창을 띄우지 않는다
    }
    let mut child = command
        .spawn()
        .map_err(|e| format!("엔진을 실행하지 못했습니다({bin}): {e}"))?;
    let mut url = String::new();
    BufReader::new(child.stdout.take().ok_or("엔진 출력 없음")?).read_line(&mut url)?;
    Ok((child, url.trim().to_string()))
}

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            let (child, url) = start_engine()?;
            app.manage(Engine(Mutex::new(child)));
            WebviewWindowBuilder::new(app, "main", WebviewUrl::External(url.parse()?))
                .title("Fast Computer Use")
                .inner_size(1180.0, 760.0)
                .min_inner_size(820.0, 560.0)
                .build()?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("fast-computer-use 앱을 시작하지 못했습니다")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                if let Some(engine) = app.try_state::<Engine>() {
                    if let Ok(mut child) = engine.0.lock() {
                        let _ = child.kill();
                        let _ = child.wait();
                    }
                }
            }
        });
}
