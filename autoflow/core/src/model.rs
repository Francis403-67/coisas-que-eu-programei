use crate::Result;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashMap, HashSet};

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Kind {
    Manual,
    Schedule,
    Interval,
    Startup,
    FileWatch,
    Copy,
    Move,
    Rename,
    Mkdir,
    Organize,
    Backup,
    OpenApp,
    Notify,
    Http,
    Wait,
    Ollama,
    Condition,
    Variable,
    FormatText,
    Calculate,
    DateTime,
    JsonField,
    Log,
    Compare,
    Repeat,
    Error,
}

impl Kind {
    pub fn trigger(self) -> bool {
        matches!(
            self,
            Self::Manual | Self::Schedule | Self::Interval | Self::Startup | Self::FileWatch
        )
    }

    pub fn destructive(self) -> bool {
        matches!(self, Self::Move | Self::Rename | Self::Organize)
    }

    pub fn ports(self) -> &'static [&'static str] {
        match self {
            Self::Condition => &["yes", "no", "error"],
            Self::Repeat => &["body", "next", "error"],
            kind if kind.trigger() => &["next"],
            _ => &["next", "error"],
        }
    }

    pub fn fields(self) -> &'static [&'static str] {
        match self {
            Self::Manual | Self::Startup => &[],
            Self::Schedule => &["time"],
            Self::Interval | Self::Wait => &["seconds"],
            Self::FileWatch => &["path", "event"],
            Self::Copy | Self::Move | Self::Rename | Self::Backup => &["source", "target"],
            Self::Mkdir | Self::Organize => &["path"],
            Self::OpenApp => &["app"],
            Self::Notify => &["title", "message"],
            Self::Http => &["url", "method", "body", "name"],
            Self::Ollama => &["prompt", "name"],
            Self::Condition => &["left", "operator", "right"],
            Self::Compare => &["left", "operator", "right", "name"],
            Self::FormatText => &["name", "value", "mode"],
            Self::Calculate => &["name", "left", "right", "operator"],
            Self::DateTime => &["name", "mode"],
            Self::JsonField => &["name", "value", "pointer"],
            Self::Log => &["message"],
            Self::Variable => &["name", "value"],
            Self::Repeat => &["count"],
            Self::Error => &["message"],
        }
    }
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Point {
    pub x: f64,
    pub y: f64,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Node {
    pub id: String,
    pub kind: Kind,
    pub position: Point,
    #[serde(default)]
    pub config: BTreeMap<String, String>,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Edge {
    pub id: String,
    pub source: String,
    pub target: String,
    pub port: String,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Flow {
    pub id: String,
    pub name: String,
    pub description: String,
    pub nodes: Vec<Node>,
    pub edges: Vec<Edge>,
    pub enabled: bool,
    pub revision: u64,
    pub updated_at: String,
    #[serde(default)]
    pub approved_revision: Option<u64>,
}

impl Flow {
    pub fn destructive(&self) -> bool {
        self.nodes.iter().any(Node::destructive)
    }

    pub fn validate(&self, runnable: bool) -> Result<()> {
        if !id_valid(&self.id)
            || self.name.trim().is_empty()
            || self.name.chars().count() > 120
            || self.description.chars().count() > 1000
        {
            return Err("Nome, descrição ou identificador da automação inválido.".into());
        }
        if self.nodes.len() > 128 || self.edges.len() > 384 {
            return Err("O fluxo excede 128 blocos ou 384 conexões.".into());
        }
        let by_id: HashMap<_, _> = self
            .nodes
            .iter()
            .map(|node| (node.id.as_str(), node))
            .collect();
        if by_id.len() != self.nodes.len() {
            return Err("Há blocos com identificadores duplicados.".into());
        }
        for node in &self.nodes {
            if !id_valid(&node.id)
                || !node.position.x.is_finite()
                || !node.position.y.is_finite()
                || node.position.x.abs() > 1_000_000.0
                || node.position.y.abs() > 1_000_000.0
                || node.config.iter().any(|(key, value)| {
                    !node.kind.fields().contains(&key.as_str()) || value.len() > 8192
                })
            {
                return Err("Um bloco contém posição, campos ou identificador inválidos.".into());
            }
        }
        let mut ids = HashSet::new();
        let mut outputs = HashSet::new();
        let mut next: HashMap<&str, Vec<&str>> = HashMap::new();
        for edge in &self.edges {
            let source = by_id
                .get(edge.source.as_str())
                .ok_or("Conexão sem bloco de origem.")?;
            let target = by_id
                .get(edge.target.as_str())
                .ok_or("Conexão sem bloco de destino.")?;
            if !id_valid(&edge.id)
                || !ids.insert(&edge.id)
                || target.kind.trigger()
                || !source.kind.ports().contains(&edge.port.as_str())
                || !outputs.insert((edge.source.as_str(), edge.port.as_str()))
            {
                return Err("Conexão inválida. Use uma conexão por saída e inicie o caminho com um gatilho.".into());
            }
            next.entry(&edge.source).or_default().push(&edge.target);
        }
        fn visit<'a>(
            id: &'a str,
            next: &HashMap<&str, Vec<&'a str>>,
            stack: &mut HashSet<&'a str>,
            done: &mut HashSet<&'a str>,
        ) -> Result<()> {
            if done.contains(id) {
                return Ok(());
            }
            if !stack.insert(id) {
                return Err("Conexões circulares são proibidas. Use o bloco Repetir.".into());
            }
            for &target in next.get(id).into_iter().flatten() {
                visit(target, next, stack, done)?;
            }
            stack.remove(id);
            done.insert(id);
            Ok(())
        }
        let mut visited = HashSet::new();
        for node in &self.nodes {
            visit(&node.id, &next, &mut HashSet::new(), &mut visited)?;
        }
        if !runnable {
            return Ok(());
        }
        let mut reachable = HashSet::new();
        for trigger in self.nodes.iter().filter(|node| node.kind.trigger()) {
            visit(&trigger.id, &next, &mut HashSet::new(), &mut reachable)?;
            if !next.contains_key(trigger.id.as_str()) {
                return Err("Conecte cada gatilho a um bloco.".into());
            }
        }
        if reachable.len() != self.nodes.len() || self.edges.is_empty() {
            return Err("Adicione um gatilho e conecte todos os blocos antes de executar.".into());
        }
        for node in &self.nodes {
            node.validate_config()?;
            if node.kind == Kind::Repeat && !outputs.contains(&(node.id.as_str(), "body")) {
                return Err("Conecte a saída Corpo do bloco Repetir.".into());
            }
        }
        Ok(())
    }
}

impl Node {
    pub fn destructive(&self) -> bool {
        self.kind.destructive()
            || (self.kind == Kind::Http && matches!(self.get("method"), "POST" | "PUT" | "PATCH"))
    }

    pub fn get(&self, key: &str) -> &str {
        self.config.get(key).map_or("", String::as_str)
    }
    fn validate_config(&self) -> Result<()> {
        let required: &[&str] = match self.kind {
            Kind::Schedule => &["time"],
            Kind::Interval | Kind::Wait => &["seconds"],
            Kind::FileWatch | Kind::Mkdir | Kind::Organize => &["path"],
            Kind::Copy | Kind::Move | Kind::Rename | Kind::Backup => &["source", "target"],
            Kind::OpenApp => &["app"],
            Kind::Notify => &["message"],
            Kind::Http => &["url"],
            Kind::Ollama => &["prompt", "name"],
            Kind::Compare => &["operator", "name"],
            Kind::Condition => &["operator"],
            Kind::Variable | Kind::DateTime => &["name"],
            Kind::FormatText => &["name", "mode"],
            Kind::Calculate => &["name", "left", "right", "operator"],
            Kind::JsonField => &["name", "value"],
            Kind::Log => &["message"],
            Kind::Repeat => &["count"],
            _ => &[],
        };
        if required.iter().any(|key| self.get(key).trim().is_empty()) {
            return Err(format!(
                "Preencha os campos obrigatórios do bloco {}.",
                self.id
            ));
        }
        match self.kind {
            Kind::Schedule => {
                parse_time(self.get("time"))?;
            }
            Kind::Interval => {
                bounded(self.get("seconds"), 1, 86_400, "Intervalo em segundos")?;
            }
            Kind::FileWatch
                if !matches!(self.get("event"), "" | "any" | "created" | "modified") =>
            {
                return Err("Evento de arquivo inválido.".into())
            }
            Kind::Wait | Kind::Repeat => {
                let (limit, label, field) = if self.kind == Kind::Wait {
                    (3600, "Espera em segundos", "seconds")
                } else {
                    (100, "Repetições", "count")
                };
                if !self.get(field).contains("{{") {
                    bounded(self.get(field), 1, limit, label)?;
                }
            }
            Kind::Condition | Kind::Compare
                if !matches!(
                    self.get("operator"),
                    "eq" | "ne" | "gt" | "gte" | "lt" | "lte" | "contains"
                ) =>
            {
                return Err("Operador de comparação inválido.".into())
            }
            _ => {}
        }
        if !self.get("name").is_empty() && !variable_valid(self.get("name")) {
            return Err(
                "Use letras ASCII, números e _ no nome da variável, começando por uma letra."
                    .into(),
            );
        }
        Ok(())
    }
}

pub fn id_valid(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 80
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_'))
}

pub fn variable_valid(value: &str) -> bool {
    value
        .as_bytes()
        .first()
        .is_some_and(u8::is_ascii_alphabetic)
        && value.len() <= 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || byte == b'_')
        && !matches!(value, "erro" | "iteracao" | "arquivo" | "evento")
}

pub fn parse_time(value: &str) -> Result<chrono::NaiveTime> {
    chrono::NaiveTime::parse_from_str(value, "%H:%M")
        .map_err(|_| "Informe o horário no formato HH:MM.".into())
}

pub fn bounded(value: &str, min: u64, max: u64, label: &str) -> Result<u64> {
    value
        .parse::<u64>()
        .ok()
        .filter(|n| (min..=max).contains(n))
        .ok_or_else(|| format!("{label}: use um número de {min} a {max}."))
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Settings {
    pub roots: Vec<String>,
    pub background: bool,
    pub autostart: bool,
    pub notifications: bool,
    pub ollama_url: String,
    pub ollama_model: String,
}
impl Default for Settings {
    fn default() -> Self {
        Self {
            roots: vec![],
            background: true,
            autostart: false,
            notifications: true,
            ollama_url: "http://127.0.0.1:11434".into(),
            ollama_model: String::new(),
        }
    }
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Run {
    pub id: String,
    pub flow_id: String,
    pub flow_name: String,
    pub simulation: bool,
    pub trigger: String,
    pub status: String,
    pub started_at: String,
    pub finished_at: Option<String>,
    pub detail: String,
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Step {
    pub at: String,
    pub node_id: String,
    pub kind: Kind,
    pub status: String,
    pub message: String,
}

pub fn now() -> String {
    chrono::Utc::now().to_rfc3339()
}
