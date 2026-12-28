//! tapfar 데스크톱 앱: 엔진(`tapfar serve`)을 자식 프로세스로 띄우고, 엔진이 알려 준 로컬 주소를 창에 연다.
//! 엔진 경로는 TAPFAR_BIN 환경 변수, 없으면 빌드한 저장소의 .venv/bin/tapfar 이다.

use std::io::{BufRead, BufReader};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

struct Engine(Mutex<Child>);

fn start_engine() -> Result<(Child, String), Box<dyn std::error::Error>> {
    let bin = std::env::var("TAPFAR_BIN")
        .unwrap_or_else(|_| concat!(env!("CARGO_MANIFEST_DIR"), "/../../.venv/bin/tapfar").into());
    let mut child = Command::new(&bin)
        .arg("serve")
        .stdout(Stdio::piped())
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
                .title("tapfar")
                .inner_size(1180.0, 760.0)
                .build()?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("tapfar 앱을 시작하지 못했습니다")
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
