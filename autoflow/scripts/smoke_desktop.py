#!/usr/bin/env python3
"""Verifica o binário Tauri em uma sessão WebKitWebDriver com dados descartáveis."""

import argparse
import base64
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ELEMENT = "element-6066-11e4-a52e-4f735466cecf"


class Driver:
    def __init__(self, port):
        self.origin = f"http://127.0.0.1:{port}"
        self.session = ""

    def request(self, method, path, data=None, *, session=True, timeout=55):
        prefix = f"/session/{self.session}" if session else ""
        request = Request(self.origin + prefix + path, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
            request.data = json.dumps(data).encode()
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.load(response)["value"]
        except HTTPError as error:
            result = json.load(error)["value"]
            raise AssertionError(f"{path}: {result.get('message', result)}") from error

    def start(self, binary):
        result = wait_for(lambda: self.request("GET", "/status", session=False), "driver WebKit")
        assert result.get("ready")
        self.session = self.request("POST", "/session", {"capabilities": {"alwaysMatch": {
            "webkitgtk:browserOptions": {"binary": str(binary)},
        }}}, session=False)["sessionId"]
        self.request("POST", "/timeouts", {"implicit": 0, "script": 10000})

    def elements(self, selector, using="css selector"):
        return self.request("POST", "/elements", {"using": using, "value": selector})

    def click(self, text):
        return self.click_first(f"//button[normalize-space(.)={json.dumps(text, ensure_ascii=False)}]", "xpath")

    def click_first(self, selector, using="css selector"):
        items = wait_for(lambda: self.elements(selector, using), selector)
        self.request("POST", f"/element/{items[0][ELEMENT]}/click", {})

    def js(self, script, *args):
        return self.request("POST", "/execute/sync", {"script": script, "args": args})

    def invoke(self, command, params):
        value = self.request("POST", "/execute/async", {"script": """
            const [command, args, done] = arguments;
            window.__TAURI_INTERNALS__.invoke(command, args)
              .then(value => done({value}), error => done({error: String(error)}));
        """, "args": [command, params]})
        if "error" in value:
            raise AssertionError(f"{command}: {value['error']}")
        return value.get("value")

    def fill(self, selector, value):
        field = wait_for(lambda: self.elements(selector), selector)[0][ELEMENT]
        self.request("POST", f"/element/{field}/value", {"text": value})

    def connect(self):
        source = wait_for(lambda: self.elements(".react-flow__handle.source[data-handleid='next']"), "saída do gatilho")[0]
        target = self.elements(".react-flow__handle.target")[0]
        move = lambda element: {"type": "pointerMove", "duration": 250, "origin": element, "x": 0, "y": 0}
        self.request("POST", "/actions", {"actions": [{"type": "pointer", "id": "mouse", "parameters": {"pointerType": "mouse"}, "actions": [
            move(source), {"type": "pointerDown", "button": 0}, move(target), {"type": "pause", "duration": 200}, {"type": "pointerUp", "button": 0},
        ]}]})

    def screenshot(self, path):
        path.write_bytes(base64.b64decode(self.request("GET", "/screenshot")))


def wait_for(work, label, timeout=35):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if result := work():
                return result
        except URLError:
            pass
        time.sleep(0.15)
    raise AssertionError(f"Tempo esgotado esperando {label}")


def check(driver, workspace, screenshots, ollama_model):
    wait_for(lambda: driver.js("return document.querySelector('h1')?.textContent === 'Visão geral';"), "painel inicial")
    if screenshots:
        driver.screenshot(screenshots / "painel.png")
    settings = driver.invoke("read_settings", {})
    assert settings["roots"] == [], "Dados de teste devem ser isolados"
    settings.update(roots=[str(workspace)], notifications=False)
    driver.invoke("save_settings", {"settings": settings})
    autostart_file = workspace / "config/autostart/org.autoflow.desktop.desktop"
    driver.invoke("save_settings", {"settings": dict(settings, autostart=True)})
    assert "--background" in autostart_file.read_text()
    driver.invoke("save_settings", {"settings": settings})
    assert not autostart_file.exists()

    driver.click("Nova automação")
    wait_for(lambda: driver.elements(".canvas-node"), "gatilho inicial")
    visible_controls = "return document.querySelector('.react-flow__controls').getBoundingClientRect().bottom <= innerHeight;"
    wait_for(lambda: driver.js(visible_controls), "controles do editor dentro da janela")
    driver.click("Criar pasta")
    wait_for(lambda: len(driver.elements(".canvas-node")) == 2, "dois blocos")
    path = workspace / "criada-pelo-autoflow"
    driver.fill(".inspector input", str(path))
    driver.connect()
    wait_for(lambda: driver.elements(".react-flow__edge"), "conexão no editor")
    wait_for(lambda: driver.elements(".save-status.clean"), "salvamento automático")
    driver.js("""
        window.hiddenAutoFlowNodes = [];
        const observer = new MutationObserver(records => {
            for (const record of records) {
                if (record.oldValue?.includes('visibility: hidden') || record.target.style.visibility === 'hidden') {
                    window.hiddenAutoFlowNodes.push(record.target.dataset.id);
                }
            }
        });
        document.querySelectorAll('.react-flow__node-block').forEach(node => {
            observer.observe(node, {attributes: true, attributeFilter: ['style'], attributeOldValue: true});
        });
    """)
    for group, label in [("trigger", "Execução manual"), ("action", "Criar pasta"), ("trigger", "Execução manual")]:
        driver.click_first(f".canvas-node.{group} .node-top")
        wait_for(lambda: driver.js("return document.querySelector('.inspector-intro strong')?.textContent") == label, label)
        assert len(driver.elements(".canvas-node")) == 2
        assert driver.elements(".react-flow__edge")
    hidden = driver.js("return window.hiddenAutoFlowNodes;")
    assert not hidden, f"Blocos piscam ou somem ao selecionar: {hidden}"
    if screenshots:
        driver.screenshot(screenshots / "editor.png")

    driver.click("Simular")
    wait_for(lambda: driver.elements("dialog .badge.simulated"), "resultado da simulação")
    assert not path.exists(), "A simulação criou uma pasta"
    driver.click_first("dialog button[aria-label='Fechar']")
    driver.click("Executar")
    wait_for(lambda: driver.elements("dialog .badge.success"), "resultado da execução")
    assert path.is_dir(), "A execução não criou a pasta"
    assert "Criar pasta" in driver.js("return document.querySelector('dialog').innerText")
    driver.click_first("dialog button[aria-label='Fechar']")

    flow = driver.invoke("overview", {})["flows"][0]
    exported = workspace / "automacao.json"
    driver.invoke("export_flow", {"id": flow["id"], "path": str(exported)})
    assert json.loads(exported.read_text())["format"] == "autoflow"
    imported = driver.invoke("import_flow", {"path": str(exported)})
    assert imported["id"] != flow["id"] and not imported["enabled"]
    driver.click("Histórico")
    wait_for(lambda: len(driver.elements("tbody tr")) == 2, "execução e simulação no histórico")
    print("Desktop OK: autostart, editor, conexão, salvamento, simulação, execução, histórico e transferência JSON.", flush=True)
    if ollama_model:
        check_ollama(driver, settings, ollama_model)


def check_ollama(driver, settings, model):
    models = driver.invoke("ollama_models", {"settings": settings})
    assert model in models, f"Modelo local indisponível: {model}"
    driver.invoke("save_settings", {"settings": dict(settings, ollamaModel=model)})
    existing = {flow["id"] for flow in driver.invoke("overview", {})["flows"]}
    driver.request("POST", "/refresh", {})
    driver.click("Assistente de IA")
    instruction = "Ao executar manualmente, exiba uma notificação com a mensagem Olá AutoFlow."
    driver.fill(".assistant-panel textarea", instruction)
    assert driver.js("return document.querySelector('.assistant-panel textarea').value") == instruction
    driver.click("Gerar proposta")
    status = wait_for(lambda: driver.js("""
        return document.querySelector('.proposal-banner') ? 'review'
            : document.querySelector('.toast.error')?.innerText;
    """), "revisão da proposta do Ollama", timeout=145)
    assert status == "review", status
    wait_for(lambda: len(driver.elements(".canvas-node")) >= 2 and driver.elements(".react-flow__edge"), "blocos da proposta")
    assert "Exibir notificação" in driver.js("return document.querySelector('.canvas').innerText")
    assert not driver.elements(".editor-actions")
    assert {flow["id"] for flow in driver.invoke("overview", {})["flows"]} == existing
    driver.click("Aprovar e salvar")
    saved = wait_for(lambda: [flow for flow in driver.invoke("overview", {})["flows"] if flow["id"] not in existing], "proposta aprovada no SQLite")
    assert len(saved) == 1 and not saved[0]["enabled"]
    print("Ollama OK: revisão visual obrigatória e proposta salva desativada após aprovação.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--driver", default="WebKitWebDriver")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--ollama-model", help="verifica a API com um modelo local já instalado")
    args = parser.parse_args()
    binary = args.binary.resolve(strict=True)
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="autoflow-desktop-") as working, socket.socket() as listener:
        work = Path(working)
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        listener.close()
        display = os.environ.get("DISPLAY")
        env = dict(os.environ, TAURI_WEBVIEW_AUTOMATION="true", XDG_CONFIG_HOME=str(work / "config"),
                   XDG_DATA_HOME=str(work / "data"), XDG_CACHE_HOME=str(work / "cache"))
        if not display:
            raise SystemExit("Execute dentro de uma sessão gráfica ou com xvfb-run.")
        driver = Driver(port)
        process = subprocess.Popen([args.driver, f"--port={port}", "--host=127.0.0.1"], env=env, start_new_session=True)
        try:
            driver.start(binary)
            check(driver, work, args.screenshots, args.ollama_model)
        finally:
            try:
                if driver.session:
                    try:
                        settings = driver.invoke("read_settings", {})
                        driver.invoke("save_settings", {"settings": dict(settings, autostart=False, background=False)})
                        driver.request("DELETE", "", timeout=15)
                    except (AssertionError, URLError, TimeoutError):
                        pass
            finally:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                process.wait(timeout=5)


if __name__ == "__main__":
    main()
