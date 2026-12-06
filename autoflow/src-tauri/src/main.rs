mod autostart;

use autoflow_core::{
    model::{Flow, Run, Settings, Step},
    network,
    scheduler::{Overview, Runtime},
    Result,
};
use serde::{Deserialize, Serialize};
use std::{
    fs,
    io::{Read, Write},
    os::unix::fs::{DirBuilderExt, PermissionsExt},
    path::Path,
    sync::Arc,
};
use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    AppHandle, Manager, State, WindowEvent,
};

type Engine<'a> = State<'a, Arc<Runtime>>;

#[tauri::command]
fn overview(engine: Engine<'_>) -> Result<Overview> {
    engine.overview()
}
#[tauri::command]
fn read_settings(engine: Engine<'_>) -> Result<Settings> {
    engine.store.settings()
}
#[tauri::command]
fn save_settings(engine: Engine<'_>, mut settings: Settings) -> Result<Settings> {
    let previous = engine.store.settings()?;
    let changed = settings.autostart != previous.autostart;
    if changed {
        autostart::set(settings.autostart)?;
    }
    if !settings.background && settings.autostart {
        settings.background = true;
    }
    match engine.settings(settings) {
        Ok(value) => Ok(value),
        Err(error) => {
            if changed {
                if let Err(rollback) = autostart::set(previous.autostart) {
                    eprintln!("AutoFlow: {rollback}");
                }
            }
            Err(error)
        }
    }
}
#[tauri::command]
fn save_flow(engine: Engine<'_>, flow: Flow) -> Result<Flow> {
    engine.save(flow)
}
#[tauri::command]
fn enable_flow(engine: Engine<'_>, id: &str, enabled: bool, approve: bool) -> Result<Flow> {
    engine.enable(id, enabled, approve)
}
#[tauri::command]
fn delete_flow(engine: Engine<'_>, id: &str) -> Result<()> {
    engine.delete(id)
}
#[tauri::command]
fn cancel_run(engine: Engine<'_>, id: &str) -> Result<()> {
    engine.cancel(id)
}
#[tauri::command]
fn run_flow(
    engine: Engine<'_>,
    id: &str,
    trigger: Option<&str>,
    simulation: bool,
    approve: bool,
) -> Result<String> {
    engine.inner().manual(id, trigger, simulation, approve)
}
#[tauri::command]
fn list_runs(engine: Engine<'_>, before: Option<&str>) -> Result<Vec<Run>> {
    engine.store.runs(50, before)
}
#[tauri::command]
fn list_steps(engine: Engine<'_>, id: &str) -> Result<Vec<Step>> {
    engine.store.steps(id)
}
#[tauri::command]
async fn ollama_models(settings: Settings) -> Result<Vec<String>> {
    tauri::async_runtime::spawn_blocking(move || network::ollama_test(&settings))
        .await
        .map_err(|e| e.to_string())?
}
#[tauri::command]
async fn propose_flow(engine: Engine<'_>, instruction: String) -> Result<Flow> {
    let settings = engine.store.settings()?;
    tauri::async_runtime::spawn_blocking(move || network::proposal(&settings, &instruction))
        .await
        .map_err(|e| e.to_string())?
}

#[derive(Serialize, Deserialize)]
struct Transfer {
    format: String,
    version: u32,
    flow: Flow,
}

#[tauri::command]
fn import_flow(engine: Engine<'_>, path: String) -> Result<Flow> {
    let file = fs::File::open(path).map_err(|e| format!("Não foi possível abrir o JSON: {e}"))?;
    if !file.metadata().map_err(|e| e.to_string())?.is_file() {
        return Err("Selecione um arquivo JSON comum.".into());
    }
    let mut bytes = Vec::new();
    file.take(2_000_001)
        .read_to_end(&mut bytes)
        .map_err(|e| e.to_string())?;
    if bytes.len() > 2_000_000 {
        return Err("O JSON excede 2 MB.".into());
    }
    let Transfer {
        format,
        version,
        mut flow,
    } = serde_json::from_slice(&bytes).map_err(|e| format!("JSON de automação inválido: {e}"))?;
    if format != "autoflow" || version != 1 {
        return Err("Formato de exportação não reconhecido.".into());
    }
    flow.id = uuid::Uuid::new_v4().to_string();
    flow.revision = 0;
    engine.save(flow)
}
#[tauri::command]
fn export_flow(engine: Engine<'_>, id: &str, path: String) -> Result<()> {
    let mut flow = engine.store.flow(id)?.ok_or("Automação não encontrada.")?;
    flow.enabled = false;
    flow.approved_revision = None;
    flow.revision = 0;
    let json = serde_json::to_vec_pretty(&Transfer {
        format: "autoflow".into(),
        version: 1,
        flow,
    })
    .map_err(|e| e.to_string())?;
    let path = Path::new(&path);
    let parent = path.parent().ok_or("Pasta de destino inválida.")?;
    let mut tmp = tempfile::NamedTempFile::new_in(parent).map_err(|e| e.to_string())?;
    tmp.write_all(&json)
        .and_then(|()| tmp.as_file().sync_all())
        .map_err(|e| e.to_string())?;
    tmp.persist_noclobber(path).map_err(|e| {
        format!(
            "Não foi possível exportar. Escolha um novo nome de arquivo: {}",
            e.error
        )
    })?;
    Ok(())
}
fn show(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}
fn build_tray(app: &tauri::App) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Abrir AutoFlow", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Sair do AutoFlow", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&open, &quit])?;
    let mut tray = TrayIconBuilder::with_id("autoflow")
        .menu(&menu)
        .tooltip("AutoFlow");
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.on_menu_event(|app, event| match event.id().as_ref() {
        "open" => show(app),
        "quit" => app.exit(0),
        _ => {}
    })
    .build(app)?;
    Ok(())
}
fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| show(app)))
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let data = app.path().app_data_dir()?;
            fs::DirBuilder::new()
                .recursive(true)
                .mode(0o700)
                .create(&data)?;
            fs::set_permissions(&data, fs::Permissions::from_mode(0o700))?;
            let engine = Runtime::open(&data.join("autoflow.sqlite3"))?;
            engine.launch_scheduler()?;
            app.manage(engine);
            if let Err(error) = build_tray(app) {
                eprintln!("Bandeja indisponível: {error}");
            }
            let background = std::env::args_os().any(|arg| arg == "--background");
            if !background || app.tray_by_id("autoflow").is_none() {
                show(app.handle());
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                let engine = window.state::<Arc<Runtime>>();
                if window.app_handle().tray_by_id("autoflow").is_some()
                    && engine
                        .store
                        .settings()
                        .is_ok_and(|settings| settings.background)
                {
                    api.prevent_close();
                    let _ = window.hide();
                } else {
                    window.app_handle().exit(0);
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            overview,
            read_settings,
            save_settings,
            save_flow,
            enable_flow,
            delete_flow,
            cancel_run,
            run_flow,
            list_runs,
            list_steps,
            ollama_models,
            propose_flow,
            import_flow,
            export_flow
        ])
        .run(tauri::generate_context!())
        .expect("Não foi possível iniciar o AutoFlow");
}
