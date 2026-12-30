#[cfg(any(windows, test))]
mod carry_over;
mod engine;
mod update;

use engine::{Engine, EngineStatus};
use tauri::{AppHandle, Emitter, Manager, RunEvent, State};
use update::Updater;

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

#[tauri::command]
fn update_status(updater: State<'_, Updater>) -> update::Status {
    updater.status()
}

/// Each of these also tells the webview about every change with the event `update-status`.
async fn in_background(updater: State<'_, Updater>, work: fn(&Updater)) -> Result<update::Status, String> {
    let updater = updater.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        work(&updater);
        updater.status()
    })
    .await
    .map_err(|e| e.to_string())
}

#[tauri::command]
async fn update_check(updater: State<'_, Updater>) -> Result<update::Status, String> {
    in_background(updater, Updater::check).await
}

#[tauri::command]
async fn update_prepare(updater: State<'_, Updater>) -> Result<update::Status, String> {
    in_background(updater, Updater::prepare).await
}

#[tauri::command]
fn update_cancel(updater: State<'_, Updater>) {
    updater.cancel();
}

/// Install the version that is ready and restart. If that fails, the old version goes on.
#[tauri::command]
async fn update_install(app: AppHandle, updater: State<'_, Updater>, engine: State<'_, Engine>) -> Result<(), String> {
    let (updater, engine) = (updater.inner().clone(), engine.inner().clone());
    tauri::async_runtime::spawn_blocking(move || {
        engine.stop(); // it uses the files that are replaced
        match updater.install() {
            Ok(true) => app.request_restart(),
            other => {
                engine.start();
                return other.map(|_| ());
            }
        }
        Ok(())
    })
    .await
    .map_err(|e| e.to_string())?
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

/// Runs before the window and its web view exist, and only in the first instance of the app.
#[cfg(windows)]
fn carry_over_preferences() -> tauri::plugin::TauriPlugin<tauri::Wry> {
    tauri::plugin::Builder::new("carry-over")
        .setup(|app, _| {
            // Without them the window starts with its defaults, so an error must not stop the app.
            let copied = app.path().app_local_data_dir().map_err(|e| e.to_string());
            if let Err(e) = copied.and_then(|dir| carry_over::carry_over(&dir).map_err(|e| e.to_string())) {
                eprintln!("the old window preferences were not copied: {e}");
            }
            Ok(())
        })
        .build()
}

pub fn run() {
    if let Ok(exe) = std::env::current_exe() {
        update::recover(&exe);
    }
    let builder = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.show();
                let _ = w.set_focus();
            }
        }));
    #[cfg(windows)]
    let builder = builder.plugin(carry_over_preferences());
    let app = builder
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .setup(|app| {
            let engine = Engine::new(app.handle().clone());
            engine.start();
            app.manage(engine);

            let handle = app.handle().clone();
            let exe = std::env::current_exe().unwrap_or_default();
            let version = app.package_info().version.to_string();
            let updater = Updater::new(engine::find_root(), &exe, version, move |status| {
                let _ = handle.emit("update-status", status);
            });
            app.manage(updater.clone());
            std::thread::spawn(move || updater.clean_up());
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![engine_ready, engine_send, engine_restart, set_window_icon,
            update_status, update_check, update_prepare, update_cancel, update_install])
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
            if let Some(updater) = handle.try_state::<Updater>() {
                updater.cancel();
                let _ = updater.install(); // a version that is ready. If it fails, it is offered again at the next start
            }
        }
    });
}
