use crate::{
    engine,
    files::{authorize, Files, Snapshot},
    model::{bounded, now, parse_time, Flow, Kind, Node, Run, Settings},
    network,
    store::Store,
    Result,
};
use chrono::{Local, Timelike, Utc};
use serde::Serialize;
use std::{
    collections::{HashMap, HashSet, VecDeque},
    path::Path,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex, MutexGuard,
    },
    thread,
    time::{Duration, Instant},
};
use uuid::Uuid;

const MAX_CONCURRENT: usize = 4;

pub struct Runtime {
    pub store: Store,
    jobs: Mutex<HashMap<String, Arc<AtomicBool>>>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Overview {
    flows: Vec<Flow>,
    runs: Vec<Run>,
    completed_today: i64,
    succeeded_today: i64,
}

struct Start<'a> {
    trigger: &'a str,
    label: &'a str,
    simulation: bool,
    approve: bool,
    schedule: Option<(&'a str, &'a str)>,
    variables: HashMap<String, String>,
}

impl Runtime {
    pub fn open(path: &Path) -> Result<Arc<Self>> {
        Ok(Arc::new(Self {
            store: Store::open(path)?,
            jobs: Mutex::new(HashMap::new()),
        }))
    }
    fn locked(&self) -> Result<MutexGuard<'_, HashMap<String, Arc<AtomicBool>>>> {
        self.jobs
            .lock()
            .map_err(|_| "Motor de automações indisponível.".into())
    }
    fn lookup(&self, id: &str) -> Result<Flow> {
        self.store
            .flow(id)?
            .ok_or_else(|| "Automação não encontrada.".into())
    }
    pub fn overview(&self) -> Result<Overview> {
        let midnight = Local::now()
            .date_naive()
            .and_hms_opt(0, 0, 0)
            .and_then(|d| d.and_local_timezone(Local).earliest())
            .map(|d| d.with_timezone(&Utc).to_rfc3339())
            .unwrap_or_else(|| Utc::now().format("%Y-%m-%d").to_string());
        let (completed_today, succeeded_today) = self.store.counts(&midnight)?;
        Ok(Overview {
            flows: self.store.flows()?,
            runs: self.store.runs(12, None)?,
            completed_today,
            succeeded_today,
        })
    }
    pub fn save(&self, mut draft: Flow) -> Result<Flow> {
        let jobs = self.locked()?;
        draft.validate(false)?;
        let previous = self.store.flow(&draft.id)?;
        match previous {
            Some(saved) if saved.revision != draft.revision => {
                return Err(
                    "A automação foi alterada. Reabra o editor para atualizar a versão.".into(),
                )
            }
            None if draft.revision != 0 => return Err("A automação foi excluída.".into()),
            _ => {}
        }
        draft.revision += 1;
        draft.enabled = false;
        draft.approved_revision = None;
        draft.updated_at = now();
        self.store.save_flow(&draft)?;
        if let Some(stop) = jobs.get(&draft.id) {
            stop.store(true, Ordering::Relaxed);
        }
        Ok(draft)
    }
    pub fn enable(&self, id: &str, enabled: bool, approve: bool) -> Result<Flow> {
        let jobs = self.locked()?;
        let mut flow = self.lookup(id)?;
        if enabled {
            flow.validate(true)?;
            if flow.destructive() && !approve {
                return Err(
                    "Confirme as operações de alteração antes de ativar a automação.".into(),
                );
            }
            let settings = self.store.settings()?;
            let cancelled = AtomicBool::new(false);
            for node in flow
                .nodes
                .iter()
                .filter(|node| node.kind == Kind::FileWatch)
            {
                Files::new(&settings.roots, &cancelled).snapshot(node.get("path"))?;
            }
        }
        flow.enabled = enabled;
        flow.approved_revision = (enabled && approve).then_some(flow.revision);
        flow.updated_at = now();
        self.store.save_flow(&flow)?;
        if !enabled {
            if let Some(stop) = jobs.get(id) {
                stop.store(true, Ordering::Relaxed);
            }
        }
        Ok(flow)
    }
    pub fn cancel(&self, id: &str) -> Result<()> {
        if let Some(stop) = self.locked()?.get(id) {
            stop.store(true, Ordering::Relaxed);
        }
        Ok(())
    }
    pub fn delete(&self, id: &str) -> Result<()> {
        let jobs = self.locked()?;
        self.store.delete_flow(id)?;
        if let Some(stop) = jobs.get(id) {
            stop.store(true, Ordering::Relaxed);
        }
        Ok(())
    }
    pub fn settings(&self, mut new: Settings) -> Result<Settings> {
        let jobs = self.locked()?;
        new.roots = authorize(&new.roots)?;
        network::local_url(&new.ollama_url, true)?;
        new.ollama_model = new.ollama_model.trim().to_string();
        if !new.ollama_model.is_empty() && !network::local_model(&new.ollama_model) {
            return Err("Informe o nome de um modelo local do Ollama.".into());
        }
        let invalidate = self.store.settings()?.roots != new.roots;
        self.store.save_settings(&new, invalidate)?;
        if invalidate {
            for stop in jobs.values() {
                stop.store(true, Ordering::Relaxed);
            }
        }
        Ok(new)
    }
    pub fn manual(
        self: &Arc<Self>,
        id: &str,
        trigger: Option<&str>,
        simulation: bool,
        approve: bool,
    ) -> Result<String> {
        let flow = self.lookup(id)?;
        let selected = if let Some(id) = trigger {
            flow.nodes.iter().find(|n| n.id == id && n.kind.trigger())
        } else {
            flow.nodes
                .iter()
                .find(|n| n.kind == Kind::Manual)
                .or_else(|| flow.nodes.iter().find(|n| n.kind.trigger()))
        }
        .ok_or("Adicione um gatilho antes de executar.")?;
        let settings = self.store.settings()?;
        let mut variables = HashMap::new();
        if selected.kind == Kind::FileWatch {
            let empty = AtomicBool::new(false);
            let sample = Files::new(&settings.roots, &empty).snapshot(selected.get("path"))?;
            if let Some((first, _)) = sample.first_key_value() {
                variables.insert("arquivo".into(), first.clone());
            }
            variables.insert("evento".into(), "manual".into());
        }
        self.start(
            &flow,
            Start {
                trigger: &selected.id,
                label: "Manual",
                simulation,
                approve,
                schedule: None,
                variables,
            },
        )?
        .ok_or_else(|| {
            "Já existe uma execução deste fluxo ou o limite de quatro execuções foi atingido."
                .into()
        })
    }
    fn start(self: &Arc<Self>, flow: &Flow, request: Start<'_>) -> Result<Option<String>> {
        let mut jobs = self.locked()?;
        if jobs.contains_key(&flow.id) || jobs.len() >= MAX_CONCURRENT {
            return Ok(None);
        }
        let current = self.lookup(&flow.id)?;
        if flow.revision != current.revision || flow.updated_at != current.updated_at {
            return Ok(None);
        }
        let scheduled = request.label != "Manual";
        if scheduled && !current.enabled {
            return Ok(None);
        }
        current.validate(true)?;
        if !request.simulation
            && current.destructive()
            && !(request.approve
                || (scheduled && current.approved_revision == Some(current.revision)))
        {
            return Err("Confirme as operações de alteração antes de executar.".into());
        }
        let settings = self.store.settings()?;
        let id = Uuid::new_v4().to_string();
        let run = Run {
            id: id.clone(),
            flow_id: current.id.clone(),
            flow_name: current.name.clone(),
            simulation: request.simulation,
            trigger: request.label.into(),
            status: "running".into(),
            started_at: now(),
            finished_at: None,
            detail: String::new(),
        };
        if !self.store.create_run(&run, request.schedule)? {
            return Ok(None);
        }
        let cancel = Arc::new(AtomicBool::new(false));
        jobs.insert(current.id.clone(), cancel.clone());
        let runtime = self.clone();
        let trigger = request.trigger.to_string();
        let simulation = request.simulation;
        let variables = request.variables;
        let worker_id = id.clone();
        let flow_id = current.id.clone();
        let spawn = thread::Builder::new()
            .name("autoflow-execution".into())
            .spawn(move || {
                let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                    engine::execute(
                        &current,
                        &trigger,
                        &settings,
                        simulation,
                        variables,
                        &cancel,
                        |step| runtime.store.log(&worker_id, step),
                    )
                }))
                .unwrap_or_else(|_| Err("O motor sofreu uma falha interna.".into()));
                let (status, detail) = match outcome {
                    Ok(()) if simulation => (
                        "success",
                        "Simulação concluída. Consulte os passos para ver o caminho percorrido."
                            .into(),
                    ),
                    Ok(()) => ("success", "Automação concluída.".into()),
                    Err(error) if cancel.load(Ordering::Relaxed) => ("cancelled", error),
                    Err(error) => ("error", error),
                };
                if let Ok(mut jobs) = runtime.locked() {
                    if let Err(error) = runtime.store.finish(&worker_id, status, &detail) {
                        eprintln!("{error}");
                    }
                    jobs.remove(&current.id);
                }
                if settings.notifications && !simulation && status == "error" {
                    let _ = engine::notify(
                        "Falha na automação",
                        &format!("{}: {detail}", current.name),
                    );
                }
            });
        if let Err(error) = spawn {
            jobs.remove(&flow_id);
            self.store
                .finish(&id, "error", "Não foi possível iniciar o motor.")?;
            return Err(format!("Falha ao iniciar execução: {error}"));
        }
        Ok(Some(id))
    }
    fn trigger_error(&self, flow: &Flow, label: &str, detail: &str) -> Result<()> {
        let at = now();
        self.store.create_run(
            &Run {
                id: Uuid::new_v4().to_string(),
                flow_id: flow.id.clone(),
                flow_name: flow.name.clone(),
                simulation: false,
                trigger: label.into(),
                status: "error".into(),
                started_at: at.clone(),
                finished_at: Some(at),
                detail: detail.into(),
            },
            None,
        )?;
        Ok(())
    }
    pub fn launch_scheduler(self: &Arc<Self>) -> Result<()> {
        let runtime = Arc::downgrade(self);
        let startup = self
            .store
            .flows()?
            .into_iter()
            .filter(|f| f.enabled)
            .flat_map(|f| {
                let id = f.id;
                f.nodes
                    .into_iter()
                    .filter(|n| n.kind == Kind::Startup)
                    .map(move |n| (id.clone(), n.id, f.updated_at.clone()))
            })
            .collect();
        thread::Builder::new()
            .name("autoflow-scheduler".into())
            .spawn(move || {
                let mut scheduler = Scheduler {
                    startup,
                    timers: HashMap::new(),
                    errors: HashMap::new(),
                };
                while let Some(active) = runtime.upgrade() {
                    if let Err(error) = scheduler.tick(&active) {
                        eprintln!("AutoFlow: {error}");
                    }
                    drop(active);
                    thread::sleep(Duration::from_secs(1));
                }
            })
            .map_err(|e| format!("Não foi possível iniciar os gatilhos: {e}"))?;
        Ok(())
    }
}

type Key = (String, String, String);
struct Scheduler {
    startup: HashSet<Key>,
    timers: HashMap<Key, Timer>,
    errors: HashMap<Key, String>,
}
#[derive(Default)]
struct Timer {
    last: Option<Instant>,
    snapshot: Option<Snapshot>,
    pending: VecDeque<(String, String)>,
    day: Option<String>,
}
impl Scheduler {
    fn tick(&mut self, runtime: &Arc<Runtime>) -> Result<()> {
        let settings = runtime.store.settings()?;
        let local = Local::now();
        let mut seen = HashSet::new();
        for flow in runtime
            .store
            .flows()?
            .into_iter()
            .filter(|flow| flow.enabled)
        {
            for node in flow
                .nodes
                .iter()
                .filter(|n| n.kind.trigger() && n.kind != Kind::Manual)
            {
                let key = (flow.id.clone(), node.id.clone(), flow.updated_at.clone());
                seen.insert(key.clone());
                let timer = self.timers.entry(key.clone()).or_default();
                let day = local.date_naive().to_string();
                let mut request = Start {
                    trigger: &node.id,
                    label: "",
                    simulation: false,
                    approve: false,
                    schedule: None,
                    variables: HashMap::new(),
                };
                let mut monitored = false;
                let decision = match node.kind {
                    Kind::Startup if self.startup.contains(&key) => {
                        request.label = "Inicialização";
                        Ok(true)
                    }
                    Kind::Schedule => {
                        request.label = "Horário";
                        request.schedule = Some((&node.id, &day));
                        parse_time(node.get("time")).map(|time| {
                            time.hour() == local.hour()
                                && time.minute() == local.minute()
                                && timer.day.as_deref() != Some(&day)
                        })
                    }
                    Kind::Interval => {
                        request.label = "Intervalo";
                        let last = timer.last.get_or_insert_with(Instant::now);
                        bounded(node.get("seconds"), 1, 86400, "Intervalo")
                            .map(|seconds| last.elapsed() >= Duration::from_secs(seconds))
                    }
                    Kind::FileWatch => {
                        request.label = "Arquivo";
                        monitored = true;
                        watch(timer, node, &settings).map(|()| {
                            if let Some((path, event)) = timer.pending.front() {
                                request.variables.insert("arquivo".into(), path.clone());
                                request.variables.insert("evento".into(), event.clone());
                                true
                            } else {
                                false
                            }
                        })
                    }
                    _ => Ok(false),
                };
                let label = request.label;
                let outcome = decision.and_then(|due| {
                    if due {
                        runtime.start(&flow, request)
                    } else {
                        Ok(None)
                    }
                });
                match outcome {
                    Ok(Some(_)) => {
                        if monitored {
                            timer.pending.pop_front();
                        }
                        if node.kind == Kind::Schedule {
                            timer.day = Some(day);
                        }
                        if node.kind == Kind::Interval {
                            timer.last = Some(Instant::now());
                        }
                        self.startup.remove(&key);
                        self.errors.remove(&key);
                    }
                    Ok(None) if monitored && timer.pending.is_empty() => {
                        self.errors.remove(&key);
                    }
                    Ok(None) => {}
                    Err(error) => {
                        if self.errors.get(&key) != Some(&error) {
                            runtime.trigger_error(&flow, label, &error)?;
                            self.errors.insert(key, error);
                        }
                    }
                }
            }
        }
        self.timers.retain(|key, _| seen.contains(key));
        self.errors.retain(|key, _| seen.contains(key));
        self.startup.retain(|key| seen.contains(key));
        Ok(())
    }
}
fn watch(timer: &mut Timer, node: &Node, settings: &Settings) -> Result<()> {
    let cancel = AtomicBool::new(false);
    let next = Files::new(&settings.roots, &cancel).snapshot(node.get("path"))?;
    if let Some(old) = &timer.snapshot {
        for (path, stamp) in &next {
            let event = match old.get(path) {
                None => "created",
                Some(previous) if stamp != previous => "modified",
                _ => continue,
            };
            if !matches!(node.get("event"), "" | "any") && node.get("event") != event {
                continue;
            }
            let item = (path.clone(), event.to_string());
            if !timer.pending.contains(&item) {
                timer.pending.push_back(item);
            }
            if timer.pending.len() > 256 {
                timer.pending.truncate(256);
                timer.snapshot = Some(next);
                return Err(
                    "Fila de monitoramento cheia; eventos adicionais foram descartados.".into(),
                );
            }
        }
    }
    timer.snapshot = Some(next);
    Ok(())
}
