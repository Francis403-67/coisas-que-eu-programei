use crate::model::{now, Edge, Flow, Kind, Node, Point, Settings};
use crate::Result;
use reqwest::{blocking::Client, Method, Url};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    collections::BTreeMap,
    io::Read,
    net::{IpAddr, Ipv4Addr, SocketAddr},
    time::Duration,
};
use uuid::Uuid;

const RESPONSE_LIMIT: u64 = 128 * 1024;

pub fn local_url(value: &str, origin_only: bool) -> Result<Url> {
    let url = Url::parse(value).map_err(|_| "Informe um endereço HTTP local válido.")?;
    let is_local = match url.host() {
        Some(url::Host::Domain(host)) => host == "localhost",
        Some(url::Host::Ipv4(ip)) => ip.is_loopback(),
        Some(url::Host::Ipv6(ip)) => ip.is_loopback(),
        None => false,
    };
    if !is_local
        || !matches!(url.scheme(), "http" | "https")
        || !url.username().is_empty()
        || url.password().is_some()
        || url.fragment().is_some()
    {
        return Err(
            "Use HTTP(S) em localhost, 127.0.0.1 ou [::1], sem credenciais no endereço.".into(),
        );
    }
    if origin_only && (url.path() != "/" || url.query().is_some()) {
        return Err("Informe apenas o endereço e a porta do Ollama.".into());
    }
    Ok(url)
}

fn client(seconds: u64) -> Result<Client> {
    Client::builder()
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .resolve(
            "localhost",
            SocketAddr::new(IpAddr::V4(Ipv4Addr::LOCALHOST), 0),
        )
        .connect_timeout(Duration::from_secs(4))
        .timeout(Duration::from_secs(seconds))
        .build()
        .map_err(network_error)
}
fn network_error(error: reqwest::Error) -> String {
    format!("Falha na conexão local: {}", error.without_url())
}
fn read(response: reqwest::blocking::Response) -> Result<String> {
    if !response.status().is_success() {
        return Err(format!(
            "O serviço local respondeu HTTP {}.",
            response.status()
        ));
    }
    let mut data = Vec::new();
    response
        .take(RESPONSE_LIMIT + 1)
        .read_to_end(&mut data)
        .map_err(|e| format!("Falha ao ler resposta: {e}"))?;
    if data.len() as u64 > RESPONSE_LIMIT {
        return Err("A resposta ultrapassou 128 KiB.".into());
    }
    String::from_utf8(data).map_err(|_| "O serviço retornou dados que não estão em UTF-8.".into())
}
pub fn method(value: &str) -> Result<Method> {
    match value {
        "" | "GET" => Ok(Method::GET),
        "HEAD" => Ok(Method::HEAD),
        "POST" => Ok(Method::POST),
        "PUT" => Ok(Method::PUT),
        "PATCH" => Ok(Method::PATCH),
        _ => Err("Use o método GET, HEAD, POST, PUT ou PATCH.".into()),
    }
}
pub fn http(url: Url, method: Method, body: String) -> Result<String> {
    let mut request = client(20)?.request(method.clone(), url);
    if matches!(method, Method::POST | Method::PUT | Method::PATCH) {
        let parsed: Value =
            serde_json::from_str(&body).map_err(|_| "Informe um corpo JSON válido.")?;
        request = request.json(&parsed);
    }
    read(request.send().map_err(network_error)?)
}
#[derive(Deserialize)]
struct Tag {
    name: String,
    size: u64,
    #[serde(default)]
    remote_model: String,
    #[serde(default)]
    remote_host: String,
    #[serde(default)]
    capabilities: Vec<String>,
}
fn local_tags(url: &Url) -> Result<Vec<Tag>> {
    #[derive(Deserialize)]
    struct Tags {
        models: Vec<Tag>,
    }
    let url = url.join("api/tags").map_err(|e| e.to_string())?;
    let raw = read(client(8)?.get(url).send().map_err(network_error)?)?;
    let tags: Tags = serde_json::from_str(&raw).map_err(|_| "Resposta do Ollama inválida.")?;
    Ok(tags
        .models
        .into_iter()
        .filter(|tag| {
            tag.size > 0
                && tag.remote_model.is_empty()
                && tag.remote_host.is_empty()
                && local_model(&tag.name)
        })
        .collect())
}
pub fn ollama_test(settings: &Settings) -> Result<Vec<String>> {
    let url = local_url(&settings.ollama_url, true)?;
    Ok(local_tags(&url)?.into_iter().map(|tag| tag.name).collect())
}
pub fn local_model(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 128
        && !value.to_lowercase().contains("cloud")
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_' | b'.' | b':'))
}
pub fn generate(settings: &Settings, prompt: &str, json_mode: bool) -> Result<String> {
    let origin = local_url(&settings.ollama_url, true)?;
    let url = origin.join("api/generate").map_err(|e| e.to_string())?;
    if !local_model(&settings.ollama_model) {
        return Err("Selecione um modelo local do Ollama nas configurações.".into());
    }
    let tag = local_tags(&origin)?
        .into_iter()
        .find(|tag| {
            tag.name == settings.ollama_model
                || tag.name.strip_suffix(":latest") == Some(settings.ollama_model.as_str())
        })
        .ok_or("O modelo local não aparece na lista do Ollama.")?;
    let mut payload = json!({"model": tag.name, "prompt": prompt, "stream": false, "options":{"num_predict":4096,"temperature":0.0}});
    if tag
        .capabilities
        .iter()
        .any(|capability| capability == "thinking")
    {
        payload["think"] = json!(false);
    }
    if json_mode {
        payload["format"] = json!({
            "type":"object", "required":["name","description","blocks"],
            "properties": {
                "name":{"type":"string"}, "description":{"type":"string"},
                "blocks":{"type":"array","minItems":2,"maxItems":128,"items":{
                    "type":"object","required":["kind","config"],"properties":{
                        "kind":{"type":"string","enum":["manual","startup","schedule","interval","file_watch","copy","move","rename","backup","mkdir","organize","notify","wait","condition","variable","compare","repeat","error","format_text","calculate","date_time","json_field","log"]},
                        "config":{"type":"object","additionalProperties":false,"properties":{
                            "time":{"type":"string"},"seconds":{"type":"string"},"path":{"type":"string"},
                            "event":{"type":"string"},"source":{"type":"string"},"target":{"type":"string"},
                            "title":{"type":"string"},"message":{"type":"string"},"left":{"type":"string"},
                            "operator":{"type":"string"},"right":{"type":"string"},"name":{"type":"string"},
                            "value":{"type":"string"},"count":{"type":"string"},"mode":{"type":"string"},"pointer":{"type":"string"}
                        }},
                        "routes":{"type":"object","properties":{
                            "next":{"type":"integer","minimum":1},"yes":{"type":"integer","minimum":1},
                            "no":{"type":"integer","minimum":1},"body":{"type":"integer","minimum":1},
                            "error":{"type":"integer","minimum":1}
                        }}
                    }
                }}
            }
        });
    }
    let raw = read(
        client(120)?
            .post(url)
            .json(&payload)
            .send()
            .map_err(network_error)?,
    )?;
    #[derive(Deserialize)]
    struct Generation {
        response: String,
        done: bool,
    }
    let output: Generation =
        serde_json::from_str(&raw).map_err(|_| "Resposta do Ollama inválida.")?;
    if !output.done || output.response.trim().is_empty() {
        return Err("O Ollama não concluiu a geração.".into());
    }
    Ok(output.response)
}
pub fn proposal(settings: &Settings, instruction: &str) -> Result<Flow> {
    if instruction.trim().is_empty() || instruction.len() > 4000 {
        return Err("Descreva a automação em até 4.000 caracteres.".into());
    }
    let prompt = format!(
        r#"Gere uma automação do AutoFlow em JSON. Nome e descrição em português. Exemplo:
{{"name":"Organizar Downloads","description":"Todos os dias às 18h","blocks":[{{"kind":"schedule","config":{{"time":"18:00"}}}},{{"kind":"organize","config":{{"path":"/caminho/Downloads"}}}}]}}
Exemplo de notificação manual:
{{"name":"Lembrete manual","description":"Exibe um aviso ao clicar em Executar","blocks":[{{"kind":"manual","config":{{}}}},{{"kind":"notify","config":{{"title":"Lembrete","message":"Revisar tarefas"}}}}]}}
Liste o gatilho primeiro e os demais blocos na ordem de execução. Para fluxos sequenciais, omita routes: cada bloco é ligado automaticamente ao seguinte. Para ramificações, use routes com o índice do destino na lista, começando por 1. Exemplo: no segundo bloco, uma condição com {{"yes":3,"no":4}}. Uma saída pode apontar apenas para um bloco posterior. As saídas são next, yes, no, body e error. Use apenas os campos indicados. Os valores de config são strings:
manual(),startup(),schedule(time HH:MM),interval(seconds),file_watch(path,event any/created/modified),copy/move/rename/backup(source,target),mkdir/organize(path),notify(title,message),wait(seconds),condition(left,operator,right),variable(name,value),compare(left,operator,right,name),repeat(count),error(message),format_text(value,mode trim/upper/lower,name),calculate(left,right,operator add/subtract/multiply/divide,name),date_time(mode iso/date/time/stamp,name),json_field(value,pointer,name),log(message). Use caminhos absolutos quando houver uma pasta pertinente ou deixe o campo vazio para revisão. Pastas autorizadas: {}.
Descrição do usuário: {}"#,
        serde_json::to_string(&settings.roots).map_err(|e| e.to_string())?,
        serde_json::to_string(instruction).map_err(|e| e.to_string())?
    );
    let raw = generate(settings, &prompt, true)?;
    match parse_proposal(&raw) {
        Ok(flow) => Ok(flow),
        Err(_) => {
            let retry = format!("Comece pelo gatilho e inclua pelo menos uma ação. Revise o JSON antes de entregá-lo.\n{prompt}");
            parse_proposal(&generate(settings, &retry, true)?)
        }
    }
}

fn parse_proposal(raw: &str) -> Result<Flow> {
    #[derive(Deserialize)]
    struct DraftBlock {
        kind: Kind,
        #[serde(default)]
        config: BTreeMap<String, String>,
        #[serde(default)]
        routes: Option<BTreeMap<String, usize>>,
    }
    #[derive(Deserialize)]
    struct Draft {
        name: String,
        description: String,
        blocks: Vec<DraftBlock>,
    }
    let mut draft: Draft = serde_json::from_str(raw).map_err(|_| {
        "O modelo retornou um fluxo JSON inválido. Tente uma descrição mais simples."
    })?;
    if draft.blocks.is_empty()
        || draft.blocks.len() > 128
        || !draft.blocks.iter().any(|block| !block.kind.trigger())
    {
        return Err("A proposta precisa conter pelo menos uma ação ou bloco de lógica.".into());
    }
    if !draft.blocks[0].kind.trigger() {
        let explicit_routes = draft.blocks.iter().any(|block| {
            block
                .routes
                .as_ref()
                .is_some_and(|routes| routes.keys().any(|port| port != "next"))
        });
        if explicit_routes {
            return Err("A proposta com ramificações precisa começar com um gatilho.".into());
        }
        if let Some(index) = draft.blocks.iter().position(|block| block.kind.trigger()) {
            let trigger = draft.blocks.remove(index);
            draft.blocks.insert(0, trigger);
        } else if draft.blocks.len() < 128 {
            draft.blocks.insert(
                0,
                DraftBlock {
                    kind: Kind::Manual,
                    config: BTreeMap::new(),
                    routes: None,
                },
            );
        } else {
            return Err(
                "A proposta excede o limite de blocos quando é adicionado o gatilho.".into(),
            );
        }
    }
    let nodes: Vec<Node> = draft
        .blocks
        .iter()
        .enumerate()
        .map(|(index, block)| Node {
            id: format!("bloco-{}", index + 1),
            kind: block.kind,
            position: Point {
                x: (index % 5) as f64 * 280.0,
                y: (index / 5) as f64 * 160.0,
            },
            config: block
                .config
                .iter()
                .filter(|(key, _)| block.kind.fields().contains(&key.as_str()))
                .map(|(key, value)| (key.clone(), value.clone()))
                .collect(),
        })
        .collect();
    if nodes
        .iter()
        .any(|node| matches!(node.kind, Kind::OpenApp | Kind::Http | Kind::Ollama))
    {
        return Err("A proposta contém ações que só podem ser adicionadas manualmente.".into());
    }
    let has_branches = nodes.iter().filter(|node| node.kind.trigger()).count() > 1
        || draft.blocks.iter().any(|block| {
            matches!(block.kind, Kind::Condition | Kind::Repeat | Kind::Error)
                || block
                    .routes
                    .as_ref()
                    .is_some_and(|routes| routes.keys().any(|port| port != "next"))
        });
    let mut edges = Vec::new();
    for (index, block) in draft.blocks.into_iter().enumerate() {
        let routes = block.routes.filter(|_| has_branches).unwrap_or_else(|| {
            if nodes
                .get(index + 1)
                .is_some_and(|node| !node.kind.trigger())
            {
                let port = match block.kind {
                    Kind::Condition => "yes",
                    Kind::Repeat => "body",
                    _ => "next",
                };
                BTreeMap::from([(port.into(), index + 2)])
            } else {
                BTreeMap::new()
            }
        });
        for (port, destination) in routes {
            if destination <= index + 1 || destination > nodes.len() {
                return Err("O Ollama sugeriu uma saída com destino inválido. Tente novamente com uma descrição mais simples.".into());
            }
            edges.push(Edge {
                id: format!("conexao-{}", edges.len() + 1),
                source: nodes[index].id.clone(),
                target: nodes[destination - 1].id.clone(),
                port,
            });
        }
    }
    let flow = Flow {
        id: Uuid::new_v4().to_string(),
        name: draft.name,
        description: draft.description,
        nodes,
        edges,
        enabled: false,
        revision: 0,
        updated_at: now(),
        approved_revision: None,
    };
    flow.validate(false)?;
    if flow.edges.is_empty() {
        return Err("O Ollama sugeriu blocos sem conexões válidas.".into());
    }
    Ok(flow)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn proposal_assigns_links_and_requires_review() {
        let json = r#"{"name":"Lembrete","description":"Somente manual","blocks":[{"kind":"manual","config":{"title":"Ignorar"}},{"kind":"notify","config":{"message":"Olá"}}]}"#;
        let flow = parse_proposal(json).unwrap();
        flow.validate(true).unwrap();
        assert_eq!(flow.edges.len(), 1);
        assert!(flow.nodes[0].config.is_empty());
        assert_eq!(flow.edges[0].source, flow.nodes[0].id);
        assert_eq!(flow.edges[0].target, flow.nodes[1].id);
        assert!(!flow.enabled && flow.revision == 0 && flow.approved_revision.is_none());
        assert!(parse_proposal(&json.replace("notify", "open_app")).is_err());
        let action_only = r#"{"name":"Lembrete","description":"Somente manual","blocks":[{"kind":"notify","config":{"message":"Olá"}}]}"#;
        let repaired = parse_proposal(action_only).unwrap();
        repaired.validate(true).unwrap();
        assert_eq!(repaired.nodes[0].kind, Kind::Manual);
    }

    #[test]
    fn local_http_returns_payload_and_refuses_redirects() {
        use std::{
            io::{Read, Write},
            net::TcpListener,
            thread,
        };
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
        let address = listener.local_addr().unwrap();
        let server = thread::spawn(move || {
            for reply in [
                "HTTP/1.1 200 OK\r\nContent-Length: 5\r\nConnection: close\r\n\r\nlocal",
                "HTTP/1.1 302 Found\r\nLocation: https://example.invalid/\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
            ] {
                let (mut stream, _) = listener.accept().unwrap();
                let mut request = [0; 1024];
                let count = stream.read(&mut request).unwrap();
                assert!(request[..count].starts_with(b"GET /teste HTTP/1.1"));
                stream.write_all(reply.as_bytes()).unwrap();
            }
        });
        let url = local_url(&format!("http://{address}/teste"), false).unwrap();
        assert_eq!(
            http(url.clone(), Method::GET, String::new()).unwrap(),
            "local"
        );
        assert!(http(url, Method::GET, String::new())
            .unwrap_err()
            .contains("302"));
        server.join().unwrap();
    }

    #[test]
    fn network_boundary_rejects_external_and_ambiguous_urls() {
        for url in [
            "https://example.com/",
            "http://localhost.evil.test",
            "http://localhost@evil.test",
            "file:///etc/passwd",
            "http://user@127.0.0.1",
            "http://192.168.0.12",
        ] {
            assert!(local_url(url, false).is_err(), "{url}");
        }
        assert!(local_url("http://localhost:11434", true).is_ok());
        assert!(local_url("http://[::1]:8000/rota", false).is_ok());
        assert!(local_url("http://127.0.0.1:11434/api/generate", true).is_err());
    }
}
