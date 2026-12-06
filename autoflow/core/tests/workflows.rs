use autoflow_core::{
    model::{Edge, Flow, Kind, Node, Point, Run, Settings},
    scheduler::Runtime,
};
use std::{
    fs,
    sync::Arc,
    thread,
    time::{Duration, Instant},
};

fn flow(
    trigger: Kind,
    trigger_config: &[(&str, &str)],
    action: Kind,
    action_config: &[(&str, &str)],
) -> Flow {
    let node = |id: &str, kind, config: &[(&str, &str)]| Node {
        id: id.into(),
        kind,
        position: Point { x: 0., y: 0. },
        config: config
            .iter()
            .map(|(key, value)| (key.to_string(), value.to_string()))
            .collect(),
    };
    Flow {
        id: uuid::Uuid::new_v4().to_string(),
        name: "Teste de fluxo".into(),
        description: String::new(),
        nodes: vec![
            node("gatilho", trigger, trigger_config),
            node("acao", action, action_config),
        ],
        edges: vec![Edge {
            id: "conexao".into(),
            source: "gatilho".into(),
            target: "acao".into(),
            port: "next".into(),
        }],
        enabled: true,
        approved_revision: Some(0),
        revision: 0,
        updated_at: String::new(),
    }
}

fn runtime() -> (tempfile::TempDir, Arc<Runtime>) {
    let dir = tempfile::tempdir().unwrap();
    let core = Runtime::open(&dir.path().join("hist.db")).unwrap();
    core.settings(Settings {
        roots: vec![dir.path().display().to_string()],
        notifications: false,
        ..Settings::default()
    })
    .unwrap();
    (dir, core)
}

fn await_run(core: &Runtime, select: impl Fn(&Run) -> bool) -> Run {
    let deadline = Instant::now() + Duration::from_secs(10);
    loop {
        if let Some(run) = core
            .store
            .runs(30, None)
            .unwrap()
            .into_iter()
            .find(|run| run.status != "running" && select(run))
        {
            return run;
        }
        assert!(
            Instant::now() < deadline,
            "A execução não terminou dentro de 10 segundos"
        );
        thread::sleep(Duration::from_millis(25));
    }
}

#[test]
fn destructive_approval_is_explicit_and_revoked_on_edit() {
    let (dir, core) = runtime();
    let source = dir.path().join("origem.txt");
    let target = dir.path().join("destino.txt");
    fs::write(&source, "conteúdo").unwrap();
    let draft = flow(
        Kind::Manual,
        &[],
        Kind::Rename,
        &[
            ("source", source.to_str().unwrap()),
            ("target", target.to_str().unwrap()),
        ],
    );
    let mut saved = core.save(draft).unwrap();
    assert!(!saved.enabled && saved.approved_revision.is_none());
    assert!(core.manual(&saved.id, None, false, false).is_err());
    assert!(core.enable(&saved.id, true, false).is_err());
    let preview = core.manual(&saved.id, None, true, false).unwrap();
    assert_eq!(await_run(&core, |run| run.id == preview).status, "success");
    assert!(source.exists() && !target.exists());
    assert_eq!(
        core.enable(&saved.id, true, true)
            .unwrap()
            .approved_revision,
        Some(saved.revision)
    );
    saved.name = "Fluxo editado".into();
    let saved = core.save(saved).unwrap();
    assert!(!saved.enabled && saved.approved_revision.is_none());
    let run_id = core.manual(&saved.id, None, false, true).unwrap();
    assert_eq!(await_run(&core, |run| run.id == run_id).status, "success");
    assert!(!source.exists());
    assert_eq!(fs::read_to_string(target).unwrap(), "conteúdo");
    core.delete(&saved.id).unwrap();
    assert_eq!(core.store.steps(&run_id).unwrap().len(), 2);
}

#[test]
fn startup_executes_and_persistently_logs_file_creation() {
    let (dir, core) = runtime();
    let destination = dir.path().join("inicializacao");
    let draft = flow(
        Kind::Startup,
        &[],
        Kind::Mkdir,
        &[("path", destination.to_str().unwrap())],
    );
    let saved = core.save(draft).unwrap();
    core.enable(&saved.id, true, false).unwrap();
    core.launch_scheduler().unwrap();
    let run = await_run(&core, |run| run.flow_id == saved.id);
    assert_eq!(run.trigger, "Inicialização");
    assert_eq!(run.status, "success");
    assert!(destination.is_dir());
}

#[test]
fn watching_a_file_propagates_the_path_into_an_action() {
    let (dir, core) = runtime();
    let source = dir.path().join("observada.txt");
    let destination = dir.path().join("copia.txt");
    let draft = flow(
        Kind::FileWatch,
        &[("path", source.to_str().unwrap()), ("event", "modified")],
        Kind::Copy,
        &[
            ("source", "{{arquivo}}"),
            ("target", destination.to_str().unwrap()),
        ],
    );
    fs::write(&source, "original").unwrap();
    let saved = core.save(draft).unwrap();
    core.enable(&saved.id, true, false).unwrap();
    core.launch_scheduler().unwrap();
    // Retry across scheduler ticks so the test does not depend on thread start timing.
    let deadline = Instant::now() + Duration::from_secs(10);
    while !destination.is_file() {
        assert!(
            Instant::now() < deadline,
            "Gatilho de arquivo não executado"
        );
        thread::sleep(Duration::from_millis(350));
        let staging = dir.path().join("atualizacao");
        fs::write(&staging, "mudou").unwrap();
        fs::rename(&staging, &source).unwrap();
    }
    let run = await_run(&core, |run| run.flow_id == saved.id);
    assert_eq!(run.trigger, "Arquivo");
    assert_eq!(run.status, "success");
    assert_eq!(fs::read_to_string(destination).unwrap(), "mudou");
    core.enable(&saved.id, false, false).unwrap();
}
