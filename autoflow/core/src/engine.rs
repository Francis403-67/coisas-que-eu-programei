use crate::{
    files::Files,
    model::{bounded, now, variable_valid, Flow, Kind, Node, Settings, Step},
    network, Result,
};
use std::{
    collections::HashMap,
    path::Path,
    process::{Command, Stdio},
    sync::atomic::AtomicBool,
    thread,
    time::{Duration, Instant},
};

const MAX_STEPS: usize = 2000;
const LIMIT: Duration = Duration::from_secs(3600);

pub fn execute(
    flow: &Flow,
    trigger: &str,
    settings: &Settings,
    simulation: bool,
    vars: HashMap<String, String>,
    cancel: &AtomicBool,
    log: impl FnMut(&Step) -> Result<()>,
) -> Result<()> {
    let deadline = Instant::now() + LIMIT;
    let mut context = Context {
        flow,
        settings,
        simulation,
        vars,
        files: Files::new(&settings.roots, cancel).with_deadline(deadline),
        log,
        remaining: MAX_STEPS,
    };
    context.walk(Some(trigger))
}

struct Context<'a, F> {
    flow: &'a Flow,
    settings: &'a Settings,
    simulation: bool,
    vars: HashMap<String, String>,
    files: Files<'a>,
    log: F,
    remaining: usize,
}
impl<F: FnMut(&Step) -> Result<()>> Context<'_, F> {
    fn next(&self, node: &Node, port: &str) -> Option<&str> {
        self.flow
            .edges
            .iter()
            .find(|edge| edge.source == node.id && edge.port == port)
            .map(|edge| edge.target.as_str())
    }
    fn walk(&mut self, first: Option<&str>) -> Result<()> {
        let mut current = first.map(str::to_string);
        while let Some(id) = current {
            self.check()?;
            self.remaining = self
                .remaining
                .checked_sub(1)
                .ok_or("A execução atingiu o limite de 2.000 passos.")?;
            let node = self
                .flow
                .nodes
                .iter()
                .find(|node| node.id == id)
                .ok_or("Bloco ausente.")?;
            let result = if node.kind == Kind::Repeat {
                self.repeat(node)
            } else {
                self.action(node)
            };
            self.check()?;
            current = match result {
                Ok((port, message)) => {
                    self.step(
                        node,
                        if self.simulation {
                            "simulated"
                        } else {
                            "success"
                        },
                        message,
                    )?;
                    self.next(node, port).map(str::to_string)
                }
                Err(error) => {
                    self.step(node, "error", error.clone())?;
                    let next = self
                        .next(node, "error")
                        .ok_or_else(|| error.clone())?
                        .to_string();
                    self.vars.insert("erro".into(), error);
                    Some(next)
                }
            };
        }
        Ok(())
    }
    fn step(&mut self, node: &Node, status: &str, message: String) -> Result<()> {
        (self.log)(&Step {
            at: now(),
            node_id: node.id.clone(),
            kind: node.kind,
            status: status.into(),
            message,
        })
    }
    fn check(&self) -> Result<()> {
        self.files.check()
    }
    fn repeat(&mut self, node: &Node) -> Result<(&'static str, String)> {
        let count = bounded(&self.value(node, "count")?, 1, 100, "Repetições")?;
        let body = self
            .next(node, "body")
            .ok_or("Conecte a saída Corpo do bloco Repetir.")?
            .to_string();
        let previous = self.vars.remove("iteracao");
        let result = (1..=count).try_for_each(|i| {
            self.vars.insert("iteracao".into(), i.to_string());
            self.walk(Some(&body))
        });
        if let Some(value) = previous {
            self.vars.insert("iteracao".into(), value);
        } else {
            self.vars.remove("iteracao");
        }
        result?;
        Ok(("next", format!("Executar {count} iteração(ões)")))
    }
    fn value(&self, node: &Node, field: &str) -> Result<String> {
        render(node.get(field), &self.vars)
    }
    fn save_var(&mut self, name: &str, value: String) -> Result<()> {
        if !variable_valid(name) {
            return Err("Nome de variável inválido ou reservado.".into());
        }
        self.vars.insert(name.to_string(), value);
        Ok(())
    }
    fn action(&mut self, node: &Node) -> Result<(&'static str, String)> {
        let sim = self.simulation;
        let message = match node.kind {
            kind if kind.trigger() => format!(
                "Gatilho iniciado{}",
                self.vars
                    .get("arquivo")
                    .map_or_else(String::new, |path| format!(": {path}"))
            ),
            Kind::Mkdir => self.files.mkdir(&self.value(node, "path")?, sim)?,
            Kind::Copy | Kind::Move | Kind::Rename => self.files.transfer(
                &self.value(node, "source")?,
                &self.value(node, "target")?,
                node.kind != Kind::Copy,
                node.kind == Kind::Rename,
                sim,
            )?,
            Kind::Organize => self.files.organize(&self.value(node, "path")?, sim)?,
            Kind::Backup => self.files.backup(
                &self.value(node, "source")?,
                &self.value(node, "target")?,
                sim,
            )?,
            Kind::OpenApp => open_app(node.get("app"), sim)?,
            Kind::Notify => {
                let title = self.value(node, "title")?;
                let body = self.value(node, "message")?;
                if !sim && self.settings.notifications {
                    notify(if title.is_empty() { "AutoFlow" } else { &title }, &body)?;
                }
                if self.settings.notifications {
                    format!("Notificação: {body}")
                } else {
                    "As notificações do sistema estão desativadas nas configurações.".into()
                }
            }
            Kind::Http => {
                let url = network::local_url(&self.value(node, "url")?, false)?;
                let method = network::method(node.get("method"))?;
                let body = self.value(node, "body")?;
                if matches!(method.as_str(), "POST" | "PUT" | "PATCH") {
                    serde_json::from_str::<serde_json::Value>(&body)
                        .map_err(|_| "Informe um corpo JSON válido.")?;
                }
                let summary = format!(
                    "Requisição local {method} {}",
                    url.origin().ascii_serialization()
                );
                let value = if sim {
                    "[resposta HTTP simulada]".into()
                } else {
                    network::http(url, method, body)?
                };
                if !node.get("name").is_empty() {
                    self.save_var(node.get("name"), value)?;
                }
                summary
            }
            Kind::Ollama => {
                let prompt = self.value(node, "prompt")?;
                if !network::local_model(&self.settings.ollama_model) {
                    return Err("Selecione um modelo local do Ollama nas configurações.".into());
                }
                let value = if sim {
                    "[resposta do Ollama simulada]".into()
                } else {
                    network::generate(self.settings, &prompt, false)?
                };
                self.save_var(node.get("name"), value)?;
                "Consultar o Ollama local".into()
            }
            Kind::Wait => {
                let seconds =
                    bounded(&self.value(node, "seconds")?, 1, 3600, "Espera em segundos")?;
                if !sim {
                    let until = Instant::now() + Duration::from_secs(seconds);
                    while Instant::now() < until {
                        self.check()?;
                        thread::sleep(
                            until
                                .saturating_duration_since(Instant::now())
                                .min(Duration::from_millis(150)),
                        );
                    }
                }
                format!("Aguardar {seconds} s")
            }
            Kind::Condition | Kind::Compare => {
                let result = compare(
                    &self.value(node, "left")?,
                    &self.value(node, "right")?,
                    node.get("operator"),
                )?;
                let label = if result { "verdadeiro" } else { "falso" };
                if node.kind == Kind::Condition {
                    return Ok((
                        if result { "yes" } else { "no" },
                        format!("Condição: {label}"),
                    ));
                }
                self.save_var(node.get("name"), result.to_string())?;
                format!("Comparação: {label}")
            }
            Kind::FormatText => {
                let input = self.value(node, "value")?;
                let output = match node.get("mode") {
                    "trim" => input.trim().to_owned(),
                    "upper" => input.to_uppercase(),
                    "lower" => input.to_lowercase(),
                    _ => return Err("Escolha um formato de texto.".into()),
                };
                self.save_var(node.get("name"), output)?;
                "Formatar texto".into()
            }
            Kind::Calculate => {
                let left = finite_number(&self.value(node, "left")?)?;
                let right = finite_number(&self.value(node, "right")?)?;
                let output = match node.get("operator") {
                    "add" => left + right,
                    "subtract" => left - right,
                    "multiply" => left * right,
                    "divide" if right != 0.0 => left / right,
                    "divide" => return Err("Divisão por zero.".into()),
                    _ => return Err("Escolha uma operação aritmética.".into()),
                };
                if !output.is_finite() {
                    return Err("O resultado excede o limite numérico.".into());
                }
                self.save_var(node.get("name"), output.to_string())?;
                "Calcular resultado".into()
            }
            Kind::DateTime => {
                let time = chrono::Local::now();
                let value = match node.get("mode") {
                    "" | "iso" => time.to_rfc3339(),
                    "date" => time.format("%Y-%m-%d").to_string(),
                    "time" => time.format("%H:%M:%S").to_string(),
                    "stamp" => time.format("%Y-%m-%d_%H-%M-%S").to_string(),
                    _ => return Err("Escolha um formato de data ou de hora.".into()),
                };
                self.save_var(node.get("name"), value)?;
                "Guardar data e hora locais".into()
            }
            Kind::JsonField => {
                let data: serde_json::Value = serde_json::from_str(&self.value(node, "value")?)
                    .map_err(|_| "Informe um JSON válido.")?;
                let pointer = self.value(node, "pointer")?;
                let value = data
                    .pointer(&pointer)
                    .ok_or("O caminho informado não existe no JSON.")?;
                self.save_var(
                    node.get("name"),
                    value
                        .as_str()
                        .map(str::to_owned)
                        .unwrap_or_else(|| value.to_string()),
                )?;
                "Extrair valor do JSON".into()
            }
            Kind::Log => self.value(node, "message")?,
            Kind::Variable => {
                let name = node.get("name");
                self.save_var(name, self.value(node, "value")?)?;
                format!("Definir variável {name}")
            }
            Kind::Error => {
                let message = self.value(node, "message")?;
                format!(
                    "Tratar erro: {}",
                    if message.is_empty() {
                        self.vars
                            .get("erro")
                            .map_or("Nenhum erro no contexto.", String::as_str)
                    } else {
                        &message
                    }
                )
            }
            _ => return Err("Tipo de bloco inválido.".into()),
        };
        Ok(("next", message))
    }
}

fn render(input: &str, vars: &HashMap<String, String>) -> Result<String> {
    let mut rest = input;
    let mut output = String::new();
    while let Some((head, next)) = rest.split_once("{{") {
        let (name, tail) = next
            .split_once("}}")
            .ok_or("Referência de variável sem fechamento '}}'.")?;
        let name = name.trim();
        let value = vars
            .get(name)
            .ok_or_else(|| format!("Variável indefinida: {name}"))?;
        if output.len() + head.len() + value.len() > 128 * 1024 {
            return Err("O valor interpolado excede 128 KiB.".into());
        }
        output.push_str(head);
        output.push_str(value);
        rest = tail;
    }
    if output.len() + rest.len() > 128 * 1024 {
        return Err("O valor interpolado excede 128 KiB.".into());
    }
    output.push_str(rest);
    Ok(output)
}
fn finite_number(value: &str) -> Result<f64> {
    value
        .trim()
        .replace(',', ".")
        .parse::<f64>()
        .ok()
        .filter(|number| number.is_finite())
        .ok_or_else(|| "Informe um número finito.".into())
}

fn compare(left: &str, right: &str, op: &str) -> Result<bool> {
    match op {
        "eq" => Ok(left == right),
        "ne" => Ok(left != right),
        "contains" => Ok(left.contains(right)),
        "gt" | "gte" | "lt" | "lte" => {
            let number = |s: &str| {
                s.trim()
                    .parse::<f64>()
                    .ok()
                    .filter(|n| n.is_finite())
                    .ok_or("Informe dois números finitos para comparar.")
            };
            let (left, right) = (number(left)?, number(right)?);
            Ok(match op {
                "gt" => left > right,
                "gte" => left >= right,
                "lt" => left < right,
                _ => left <= right,
            })
        }
        _ => Err("Operador desconhecido.".into()),
    }
}
fn open_app(app: &str, simulate: bool) -> Result<String> {
    let (name, options): (&str, &[&str]) = match app {
        "files" => (
            "Arquivos",
            &[
                "/usr/bin/nautilus",
                "/usr/bin/nemo",
                "/usr/bin/thunar",
                "/usr/bin/pcmanfm",
                "/usr/bin/dolphin",
            ],
        ),
        "editor" => (
            "Editor de texto",
            &[
                "/usr/bin/gnome-text-editor",
                "/usr/bin/gedit",
                "/usr/bin/xed",
                "/usr/bin/mousepad",
                "/usr/bin/kate",
            ],
        ),
        "calculator" => (
            "Calculadora",
            &[
                "/usr/bin/gnome-calculator",
                "/usr/bin/mate-calc",
                "/usr/bin/kcalc",
                "/usr/bin/galculator",
                "/usr/bin/xcalc",
            ],
        ),
        _ => return Err("Escolha um aplicativo da lista aprovada.".into()),
    };
    let path = options
        .iter()
        .find(|path| Path::new(path).is_file())
        .ok_or_else(|| format!("{name} não está instalado."))?;
    if !simulate {
        let mut child = Command::new(path)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|e| format!("Não foi possível abrir {name}: {e}"))?;
        thread::spawn(move || {
            let _ = child.wait();
        });
    }
    Ok(format!("Abrir {name}"))
}
pub fn notify(title: &str, body: &str) -> Result<()> {
    // Escape freedesktop notification markup in user-authored content.
    let body = body
        .chars()
        .take(1500)
        .collect::<String>()
        .replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;");
    let title: String = title.chars().take(120).collect();
    notify_rust::Notification::new()
        .appname("AutoFlow")
        .summary(&title)
        .body(&body)
        .show()
        .map(|_| ())
        .map_err(|e| format!("Notificação indisponível: {e}"))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn local_blocks_chain_data_and_log_in_simulation() {
        let blocks = [
            ("manual", serde_json::json!({})),
            (
                "json_field",
                serde_json::json!({"value":"{\"valor\":\"  olá  \"}", "pointer":"/valor", "name":"campo"}),
            ),
            (
                "format_text",
                serde_json::json!({"value":"{{campo}}", "mode":"trim", "name":"texto"}),
            ),
            (
                "calculate",
                serde_json::json!({"left":"2,5","right":"2","operator":"multiply","name":"total"}),
            ),
            (
                "date_time",
                serde_json::json!({"mode":"stamp","name":"data"}),
            ),
            (
                "log",
                serde_json::json!({"message":"{{texto}}: {{total}} em {{data}}"}),
            ),
        ];
        let nodes: Vec<_> = blocks
            .iter()
            .enumerate()
            .map(|(id, (kind, config))| {
                serde_json::json!({
                    "id":id.to_string(),"kind":kind,"position":{"x":0,"y":0},"config":config
                })
            })
            .collect();
        let edges: Vec<_> = (1..nodes.len()).map(|id| serde_json::json!({
            "id":id.to_string(),"source":(id-1).to_string(),"target":id.to_string(),"port":"next"
        })).collect();
        let flow: Flow = serde_json::from_value(serde_json::json!({
            "id":"teste","name":"Blocos locais","description":"","nodes":nodes,"edges":edges,
            "enabled":false,"revision":0,"updatedAt":""
        }))
        .unwrap();
        flow.validate(true).unwrap();
        let mut steps = Vec::new();
        execute(
            &flow,
            "0",
            &Settings::default(),
            true,
            HashMap::new(),
            &AtomicBool::new(false),
            |step| {
                steps.push(step.clone());
                Ok(())
            },
        )
        .unwrap();
        let message = &steps.last().unwrap().message;
        assert!(message.starts_with("olá: 5 em "));
        let stamp = message.strip_prefix("olá: 5 em ").unwrap();
        assert!(chrono::NaiveDateTime::parse_from_str(stamp, "%Y-%m-%d_%H-%M-%S").is_ok());
    }

    #[test]
    fn branch_repeat_and_error_route_in_simulation() {
        let flow: Flow = serde_json::from_value(serde_json::json!({
            "id":"test","name":"Teste","description":"","enabled":false,"revision":0,"updatedAt":"",
            "nodes":[
                {"id":"a","kind":"manual","position":{"x":0,"y":0}},
                {"id":"b","kind":"repeat","position":{"x":0,"y":0},"config":{"count":"3"}},
                {"id":"c","kind":"condition","position":{"x":0,"y":0},"config":{"left":"{{iteracao}}","operator":"eq","right":"2"}},
                {"id":"d","kind":"mkdir","position":{"x":0,"y":0},"config":{"path":"/unauthorized"}},
                {"id":"e","kind":"error","position":{"x":0,"y":0},"config":{"message":"Tratado"}},
                {"id":"f","kind":"notify","position":{"x":0,"y":0},"config":{"message":"Encerrado"}}],
            "edges":[{"id":"1","source":"a","target":"b","port":"next"},{"id":"2","source":"b","target":"c","port":"body"},
                {"id":"3","source":"c","target":"d","port":"yes"},{"id":"4","source":"d","target":"e","port":"error"},
                {"id":"5","source":"b","target":"f","port":"next"}]
        })).unwrap();
        flow.validate(true).unwrap();
        let mut events = Vec::new();
        execute(
            &flow,
            "a",
            &Settings::default(),
            true,
            HashMap::new(),
            &AtomicBool::new(false),
            |step| {
                events.push((step.node_id.clone(), step.status.clone()));
                Ok(())
            },
        )
        .unwrap();
        assert_eq!(events.iter().filter(|(id, _)| id == "c").count(), 3);
        assert!(events.contains(&("d".into(), "error".into())));
        assert_eq!(events.last().unwrap(), &("f".into(), "simulated".into()));
        let mut cycle = flow;
        cycle.edges.push(crate::model::Edge {
            id: "6".into(),
            source: "e".into(),
            target: "b".into(),
            port: "next".into(),
        });
        assert!(cycle.validate(false).is_err());
    }
}
