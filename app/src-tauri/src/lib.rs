mod engine;

use engine::{Engine, EngineStatus};
use tauri::{Manager, RunEvent, State};

/// The webview calls this once its listeners are in place. Output buffered until now is delivered.
#[tauri::command]
fn engine_ready(engine: State<'_, Engine>) -> EngineStatus {
    engine.ready()
}

/// Write one JSON line to the engine's stdin.
#[tauri::command]
fn engine_send(engine: State<'_, Engine>, line: String) -> Result<(), String> {
    engine.send_line(&line)
}

/// Stop the engine (if still running) and start a fresh one.
#[tauri::command]
async fn engine_restart(engine: State<'_, Engine>) -> Result<(), String> {
    let engine = engine.inner().clone();
    tauri::async_runtime::spawn_blocking(move || engine.restart())
        .await
        .map_err(|e| e.to_string())
}

/// Show the light or the dark icon for the window, to match the app's theme.
#[tauri::command]
fn set_window_icon(window: tauri::WebviewWindow, dark: bool) -> Result<(), String> {
    let icon = if dark {
        tauri::include_image!("icons/window-dark.png")
    } else {
        tauri::include_image!("icons/window-light.png")
    };
    window.set_icon(icon).map_err(|e| e.to_string())?;

    // Tauri sets only the small icon. The taskbar and Alt+Tab use the big one, so share the same handle.
    #[cfg(windows)]
    {
        use windows_sys::Win32::UI::WindowsAndMessaging::{
            SendMessageW, ICON_BIG, ICON_SMALL, WM_GETICON, WM_SETICON,
        };
        let hwnd = window.hwnd().map_err(|e| e.to_string())?.0 as _;
        // SAFETY: hwnd is this app's live window, and Tauri keeps the icon handle alive while it is set.
        unsafe {
            let icon = SendMessageW(hwnd, WM_GETICON, ICON_SMALL as usize, 0);
            if icon != 0 {
                SendMessageW(hwnd, WM_SETICON, ICON_BIG as usize, icon);
            }
        }
    }
    Ok(())
}

pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.show();
                let _ = w.set_focus();
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .setup(|app| {
            let engine = Engine::new(app.handle().clone());
            engine.start();
            app.manage(engine);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![engine_ready, engine_send, engine_restart, set_window_icon])
        .build(tauri::generate_context!())
        .expect("error while building the application");

    app.run(|handle, event| {
        if let RunEvent::ExitRequested { .. } | RunEvent::Exit = event {
            if let Some(w) = handle.get_webview_window("main") {
                let _ = w.hide();
            }
            if let Some(engine) = handle.try_state::<Engine>() {
                engine.stop();
            }
        }
    });
}
