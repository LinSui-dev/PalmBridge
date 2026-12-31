#![windows_subsystem = "windows"]

use serde_json::{json, Value};
use std::{
    io::{BufRead, BufReader, Write},
    os::windows::process::CommandExt,
    process::{Child, ChildStdin, ChildStdout, Command, Stdio},
    sync::{Arc, Mutex},
};
use tauri::{
    menu::MenuBuilder,
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    Manager,
};

struct Core {
    child: Child,
    reader: BufReader<ChildStdout>,
    writer: Option<ChildStdin>,
}
type Backend = Arc<Mutex<Core>>;

impl Core {
    fn start() -> std::io::Result<Self> {
        let exe = std::env::current_exe()?;
        let dir = exe.parent().unwrap();
        let mut cmd = Command::new(dir.join("core").join("PalmBridgeCore.exe"));
        if std::env::args().any(|arg| arg == "--demo") {
            cmd.arg("--demo");
        }
        let mut child = cmd
            .creation_flags(0x08000000)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()?;
        Ok(Self {
            reader: BufReader::new(child.stdout.take().unwrap()),
            writer: child.stdin.take(),
            child,
        })
    }
    fn call(&mut self, op: String, data: Value) -> Result<Value, String> {
        let lost = "远控服务已停止，请退出后重启";
        let input = self.writer.as_mut().ok_or(lost)?;
        writeln!(input, "{}", json!({"op":op,"data":data})).map_err(|_| lost)?;
        let mut line = String::new();
        self.reader.read_line(&mut line).map_err(|_| lost)?;
        let mut reply: Value = serde_json::from_str(&line).map_err(|_| lost)?;
        if let Some(err) = reply["error"].as_str() {
            return Err(err.to_string());
        }
        Ok(reply["result"].take())
    }
}

#[tauri::command]
async fn request(
    window: tauri::Window,
    state: tauri::State<'_, Backend>,
    op: String,
    data: Value,
) -> Result<Value, String> {
    if window.label() != "main" {
        return Err("无效窗口".into());
    }
    let core = state.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        let mut engine = core.lock().map_err(|_| "服务异常")?;
        if op == "quit" {
            engine.writer.take();
            for _ in 0..40 {
                if matches!(engine.child.try_wait(), Ok(Some(_))) {
                    break;
                }
                std::thread::sleep(std::time::Duration::from_millis(50));
            }
            window.app_handle().exit(0);
            return Ok(Value::Null);
        }
        engine.call(op, data)
    })
    .await
    .map_err(|_| "服务异常".to_string())?
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![request])
        .setup(|app| {
            app.manage(Arc::new(Mutex::new(Core::start()?)));
            let menu = MenuBuilder::new(app)
                .text("open", "打开 PalmBridge")
                .text("disconnect", "断开当前连接")
                .text("sleep", "切换防休眠")
                .separator()
                .text("quit", "退出程序")
                .build()?;
            TrayIconBuilder::new()
                .icon(app.default_window_icon().unwrap().clone())
                .tooltip("PalmBridge")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|handle, event| {
                    if let Some(w) = handle.get_webview_window("main") {
                        let _ = w.show();
                        let _ = w.unminimize();
                        let _ = w.set_focus();
                        let script = match event.id().as_ref() {
                            "disconnect" => "window.trayAction?.('disconnect')",
                            "sleep" => "window.trayAction?.('sleep')",
                            "quit" => "window.trayAction?.('quit')",
                            _ => return,
                        };
                        let _ = w.eval(script);
                    }
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        if let Some(w) = tray.app_handle().get_webview_window("main") {
                            let _ = w.show();
                            let _ = w.unminimize();
                            let _ = w.set_focus();
                        }
                    }
                })
                .build(app)?;
            Ok(())
        })
        .on_window_event(|w, e| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = e {
                api.prevent_close();
                let _ = w.hide();
            }
        })
        .run(tauri::generate_context!())
        .expect("PalmBridge");
}
