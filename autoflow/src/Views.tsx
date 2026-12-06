import { useEffect, useState } from "react";
import {
  ArrowDownToLine,
  ArrowRight,
  ArrowUpRight,
  Bell,
  Bot,
  CheckCircle2,
  CircleAlert,
  CircleStop,
  Clock3,
  Copy,
  Download,
  FlaskConical,
  Folder,
  FolderPlus,
  HardDrive,
  Layers3,
  LoaderCircle,
  Monitor,
  Pause,
  Pencil,
  Play,
  Plus,
  Search,
  Settings2,
  ShieldCheck,
  Sparkles,
  Trash2,
  Workflow,
  Zap,
} from "lucide-react";
import { api, errorText } from "./api";
import {
  catalog,
  localDate,
  runTime,
  statusLabel,
  templates,
  type Flow,
  type Run,
  type Settings,
  type Status,
  type Step,
} from "./model";
import { Empty, Loading, Modal, RunBadge, RunTable } from "./ui";

type Inform = (message: string, error?: boolean) => void;
export function Automations({
  flows,
  running,
  create,
  importFile,
  edit,
  run,
  toggle,
  remove,
  duplicate,
  cancel,
  exportFile,
}: {
  flows: Flow[];
  running: Set<string>;
  create: () => void;
  importFile: () => void;
  edit: (flow: Flow) => void;
  run: (flow: Flow, simulation: boolean) => void;
  toggle: (flow: Flow) => void;
  remove: (flow: Flow) => void;
  duplicate: (flow: Flow) => void;
  cancel: (flow: Flow) => void;
  exportFile: (flow: Flow) => void;
}) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const shown = flows.filter(
    (flow) =>
      [flow.name, flow.description]
        .join(" ")
        .toLocaleLowerCase("pt-BR")
        .includes(search.toLocaleLowerCase("pt-BR")) &&
      (filter === "all" || (filter === "active") === flow.enabled),
  );
  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Automações</h1>
          <p>Crie, execute e gerencie seus fluxos de trabalho.</p>
        </div>
        <div className="toolbar">
          <button className="button secondary" onClick={importFile}>
            <Download size={17} /> Importar JSON
          </button>
          <button className="button primary" onClick={create}>
            <Plus size={17} /> Nova automação
          </button>
        </div>
      </section>
      <section className="panel">
        <div className="panel-head filters">
          <label className="search">
            <Search size={17} />
            <input
              aria-label="Buscar automação"
              placeholder="Buscar automação…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <select
            aria-label="Filtrar automações"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
          >
            <option value="all">Todos os status</option>
            <option value="active">Ativas</option>
            <option value="paused">Desativadas</option>
          </select>
        </div>
        {!shown.length ? (
          <Empty
            title={
              flows.length
                ? "Nenhuma automação encontrada"
                : "Nenhuma automação criada"
            }
            description={
              flows.length
                ? "Tente outro termo de busca ou filtro."
                : "Crie um fluxo visual ou importe um arquivo JSON."
            }
          >
            {!flows.length && (
              <button className="button primary" onClick={create}>
                <Plus size={17} /> Criar automação
              </button>
            )}
          </Empty>
        ) : (
          <div className="automation-list">
            {shown.map((flow) => {
              const isRunning = running.has(flow.id);
              return (
                <article className="automation-row" key={flow.id}>
                  <span className="icon-tile purple">
                    <Workflow size={20} />
                  </span>
                  <div className="automation-title">
                    <button className="text-button" onClick={() => edit(flow)}>
                      {flow.name}
                    </button>
                    <p>
                      {flow.description ||
                        `${flow.nodes.length} bloco(s) · Atualizada em ${localDate(flow.updatedAt)}`}
                    </p>
                  </div>
                  <span
                    className={`badge ${isRunning ? "running" : flow.enabled ? "success" : "muted"}`}
                  >
                    <span className="status-dot" />
                    {isRunning
                      ? "Em execução"
                      : flow.enabled
                        ? "Ativa"
                        : "Desativada"}
                  </span>
                  <div className="row-actions">
                    {isRunning ? (
                      <Action
                        label="Interromper execução"
                        Icon={CircleStop}
                        onClick={() => cancel(flow)}
                      />
                    ) : (
                      <Action
                        label="Executar automação"
                        Icon={Play}
                        onClick={() => run(flow, false)}
                      />
                    )}
                    <Action
                      label="Simular automação"
                      Icon={FlaskConical}
                      disabled={isRunning}
                      onClick={() => run(flow, true)}
                    />
                    <Action
                      label={
                        flow.enabled ? "Pausar automação" : "Ativar automação"
                      }
                      Icon={flow.enabled ? Pause : Zap}
                      onClick={() => toggle(flow)}
                    />
                    <Action
                      label="Editar automação"
                      Icon={Pencil}
                      onClick={() => edit(flow)}
                    />
                    <Action
                      label="Duplicar automação"
                      Icon={Copy}
                      onClick={() => duplicate(flow)}
                    />
                    <Action
                      label="Exportar JSON"
                      Icon={ArrowDownToLine}
                      onClick={() => exportFile(flow)}
                    />
                    <Action
                      label="Excluir automação"
                      Icon={Trash2}
                      onClick={() => remove(flow)}
                    />
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </>
  );
}
function Action({
  label,
  Icon,
  onClick,
  disabled,
}: {
  label: string;
  Icon: typeof Play;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      className="icon-button"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
    >
      <Icon size={17} />
    </button>
  );
}
export function TemplateGallery({
  useTemplate,
}: {
  useTemplate: (index: number) => void;
}) {
  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Modelos</h1>
          <p>Comece com um fluxo pronto e ajuste os blocos para sua rotina.</p>
        </div>
      </section>
      <section className="template-grid">
        {templates.map(
          ({ name, description, kinds, tone, icon: Icon }, index) => (
            <article className="panel template-card" key={name}>
              <span className={`icon-tile large ${tone}`}>
                <Icon size={25} />
              </span>
              <h2>{name}</h2>
              <p>{description}</p>
              <div className="template-chain">
                {kinds.map((kind, i) => {
                  const Icon = catalog[kind].icon;
                  return (
                    <span key={kind}>
                      {i > 0 && <ArrowRight size={14} />}
                      <span className="chain-block">
                        <Icon size={15} />
                        {catalog[kind].label}
                      </span>
                    </span>
                  );
                })}
              </div>
              <button
                className="button secondary"
                onClick={() => useTemplate(index)}
              >
                Usar modelo <ArrowUpRight size={16} />
              </button>
            </article>
          ),
        )}
      </section>
    </>
  );
}
export function History({
  latest,
  onRun,
  inform,
}: {
  latest: Run[];
  onRun: (run: Run) => void;
  inform: Inform;
}) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [ready, setReady] = useState(false);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState<Status | "all" | "simulation">("all");
  useEffect(() => {
    let cancelled = false;
    void api
      .runs()
      .then((rows) => {
        if (!cancelled) {
          setRuns(rows);
          setMore(rows.length === 50);
        }
      })
      .catch((error) => inform(errorText(error), true))
      .finally(() => {
        if (!cancelled) setReady(true);
      });
    return () => {
      cancelled = true;
    };
  }, [inform]);
  async function loadMore() {
    setBusy(true);
    try {
      const rows = await api.runs(runs.at(-1)?.startedAt);
      setRuns((value) => [...value, ...rows]);
      setMore(rows.length === 50);
    } catch (error) {
      inform(errorText(error), true);
    } finally {
      setBusy(false);
    }
  }
  const merged = new Map([...runs, ...latest].map((run) => [run.id, run]));
  const shown = [...merged.values()]
    .sort((a, b) => b.startedAt.localeCompare(a.startedAt))
    .filter(
      (run) =>
        filter === "all" ||
        (filter === "simulation" ? run.simulation : run.status === filter),
    );
  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Histórico</h1>
          <p>Consulte os resultados e os passos de cada execução.</p>
        </div>
      </section>
      <section className="panel">
        <div className="panel-head">
          <div className="panel-title">
            <Clock3 size={19} />
            <h2>Execuções</h2>
          </div>
          <select
            aria-label="Filtrar histórico"
            value={filter}
            onChange={(event) => setFilter(event.target.value as typeof filter)}
          >
            <option value="all">Todos os resultados</option>
            <option value="simulation">Simulações</option>
            {Object.entries(statusLabel).map(([key, label]) => (
              <option value={key} key={key}>
                {label}
              </option>
            ))}
          </select>
        </div>
        {ready || latest.length ? (
          <RunTable runs={shown} onRun={onRun} />
        ) : (
          <Loading label="Carregando o histórico…" />
        )}
        {more && (
          <div className="panel-footer">
            <button
              className="button secondary"
              disabled={busy}
              onClick={() => void loadMore()}
            >
              {busy ? "Carregando…" : "Carregar execuções anteriores"}
            </button>
          </div>
        )}
      </section>
    </>
  );
}
export function RunDetail({
  initial,
  latest,
  close,
  inform,
}: {
  initial: Run;
  latest: Run[];
  close: () => void;
  inform: Inform;
}) {
  const run = latest.find((run) => run.id === initial.id) || initial;
  const [steps, setSteps] = useState<Step[]>([]);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let disposed = false;
    async function poll() {
      try {
        const steps = await api.steps(run.id);
        if (!disposed) setSteps(steps);
      } catch (error) {
        if (!disposed) inform(errorText(error), true);
      } finally {
        if (!disposed) setReady(true);
      }
    }
    void poll();
    const timer =
      run.status === "running"
        ? setInterval(() => void poll(), 1200)
        : undefined;
    return () => {
      disposed = true;
      clearInterval(timer);
    };
  }, [run.id, run.status, inform]);
  return (
    <Modal title={run.flowName} onClose={close}>
      <div className="run-summary">
        <RunBadge run={run} />
        <span>{localDate(run.startedAt)}</span>
        <span>{runTime(run)}</span>
        {run.simulation && <span>Modo de simulação</span>}
      </div>
      {run.detail && <p className="detail-message">{run.detail}</p>}
      <h3>Passos da execução</h3>
      {!ready ? (
        <Loading label="Carregando os passos…" />
      ) : !steps.length ? (
        <Empty
          title="Nenhum passo registrado"
          description="Os passos serão exibidos conforme o motor avançar."
        />
      ) : (
        <ol className="step-list">
          {steps.map((step, i) => {
            const Icon =
              step.status === "error"
                ? CircleAlert
                : step.status === "simulated"
                  ? FlaskConical
                  : CheckCircle2;
            return (
              <li key={i}>
                <Icon size={16} className={step.status} />
                <div>
                  <strong>{catalog[step.kind].label}</strong>
                  <p>{step.message}</p>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </Modal>
  );
}
export function Preferences({
  initial,
  save,
  inform,
}: {
  initial: Settings;
  save: (value: Settings) => Promise<Settings>;
  inform: Inform;
}) {
  const [settings, set] = useState(initial);
  const [models, setModels] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const update = <K extends keyof Settings>(key: K, value: Settings[K]) =>
    set((previous) => ({ ...previous, [key]: value }));
  const chooseRoot = async () => {
    try {
      const path = await api.pick(true);
      if (typeof path === "string")
        set((value) => ({
          ...value,
          roots: [...new Set([...value.roots, path])],
        }));
    } catch (error) {
      inform(errorText(error), true);
    }
  };
  const test = async () => {
    setTesting(true);
    try {
      const models = await api.models(settings);
      setModels(models);
      inform(
        models.length
          ? `${models.length} modelo(s) local(is) encontrado(s).`
          : "O Ollama respondeu. Nenhum modelo local está instalado.",
      );
    } catch (error) {
      setModels([]);
      inform(errorText(error), true);
    } finally {
      setTesting(false);
    }
  };
  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Configurações</h1>
          <p>
            Gerencie as pastas, as notificações e a integração com o Ollama.
          </p>
        </div>
        <button
          className="button primary"
          disabled={
            busy || JSON.stringify(settings) === JSON.stringify(initial)
          }
          onClick={async () => {
            setBusy(true);
            try {
              set(await save(settings));
            } catch (error) {
              inform(errorText(error), true);
            } finally {
              setBusy(false);
            }
          }}
        >
          {busy ? (
            <LoaderCircle size={17} className="spin" />
          ) : (
            <CheckCircle2 size={17} />
          )}{" "}
          Salvar configurações
        </button>
      </section>
      <div className="settings-stack">
        <section className="panel settings-panel">
          <div className="panel-head">
            <div className="panel-title">
              <ShieldCheck size={20} />
              <h2>Pastas autorizadas</h2>
            </div>
            <button
              className="button secondary"
              onClick={() => void chooseRoot()}
            >
              <FolderPlus size={17} /> Adicionar pasta
            </button>
          </div>
          <p>
            As operações de arquivo ficam restritas às pastas listadas. Alterar
            a lista revoga a aprovação de fluxos que podem mover arquivos.
          </p>
          {settings.roots.length === 0 ? (
            <div className="settings-empty">
              <Folder size={18} /> Nenhuma pasta autorizada.
            </div>
          ) : (
            <ul className="root-list">
              {settings.roots.map((root) => (
                <li key={root}>
                  <Folder size={17} />
                  <code>{root}</code>
                  <Action
                    label={`Remover autorização para ${root}`}
                    Icon={Trash2}
                    onClick={() =>
                      set((value) => ({
                        ...value,
                        roots: value.roots.filter((path) => path !== root),
                      }))
                    }
                  />
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="panel settings-panel">
          <div className="panel-head">
            <div className="panel-title">
              <Monitor size={20} />
              <h2>Sistema</h2>
            </div>
          </div>
          <Switch
            icon={HardDrive}
            title="Executar em segundo plano"
            description="Ao fechar a janela, mantenha o AutoFlow na bandeja do sistema."
            checked={settings.background}
            onChange={(checked) =>
              set((value) => ({
                ...value,
                background: checked,
                autostart: checked && value.autostart,
              }))
            }
          />
          <Switch
            icon={Zap}
            title="Iniciar com o Linux"
            description="Abra o AutoFlow em segundo plano ao entrar na sessão."
            checked={settings.autostart}
            onChange={(checked) =>
              set((value) => ({
                ...value,
                autostart: checked,
                background: checked || value.background,
              }))
            }
          />
          <Switch
            icon={Bell}
            title="Notificações do sistema"
            description="Permita avisos de falha e mensagens dos blocos de notificação."
            checked={settings.notifications}
            onChange={(checked) => update("notifications", checked)}
          />
        </section>
        <section className="panel settings-panel">
          <div className="panel-head">
            <div className="panel-title">
              <Bot size={20} />
              <h2>Ollama</h2>
            </div>
            <span className="badge muted">Opcional</span>
          </div>
          <p>
            Use um modelo instalado nesta máquina para propor fluxos e consultar
            a IA.
          </p>
          <div className="setting-fields">
            <label className="field">
              Endereço do servidor
              <input
                value={settings.ollamaUrl}
                onChange={(event) => update("ollamaUrl", event.target.value)}
                placeholder="http://127.0.0.1:11434"
              />
            </label>
            <label className="field">
              Modelo local
              <input
                list="local-models"
                value={settings.ollamaModel}
                onChange={(event) => update("ollamaModel", event.target.value)}
                placeholder="Nome do modelo instalado"
              />
              <datalist id="local-models">
                {models.map((model) => (
                  <option value={model} key={model} />
                ))}
              </datalist>
            </label>
          </div>
          <button
            className="button secondary"
            disabled={testing}
            onClick={() => void test()}
          >
            {testing ? (
              <LoaderCircle size={16} className="spin" />
            ) : (
              <Settings2 size={16} />
            )}{" "}
            Testar conexão
          </button>
        </section>
      </div>
    </>
  );
}
function Switch({
  icon: Icon,
  title,
  description,
  checked,
  onChange,
}: {
  icon: typeof Play;
  title: string;
  description: string;
  checked: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <label className="switch-row">
      <span className="icon-tile purple">
        <Icon size={17} />
      </span>
      <span>
        <strong>{title}</strong>
        <small>{description}</small>
      </span>
      <input
        className="switch"
        type="checkbox"
        role="switch"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
      />
    </label>
  );
}
export function AssistantPage({
  settings,
  configure,
  propose,
  inform,
}: {
  settings: Settings;
  configure: () => void;
  propose: (flow: Flow) => void;
  inform: Inform;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Assistente de IA</h1>
          <p>
            Descreva a sua rotina e transforme a proposta em um fluxo visual.
          </p>
        </div>
      </section>
      <section className="panel assistant-panel">
        <span className="icon-tile large purple">
          <Sparkles size={25} />
        </span>
        <h2>O que você quer automatizar?</h2>
        <p>
          O Ollama gera uma proposta no seu computador. Você revisa e aprova o
          fluxo no editor.
        </p>
        {!settings.ollamaModel && (
          <div className="assistant-note">
            <Bot size={19} />
            <span>Configure um modelo local para gerar propostas.</span>
            <button className="text-button purple-text" onClick={configure}>
              Abrir configurações <ArrowRight size={15} />
            </button>
          </div>
        )}
        <label className="field">
          Descrição da automação
          <textarea
            value={text}
            maxLength={2000}
            rows={7}
            onChange={(event) => setText(event.target.value)}
            placeholder="Organize minha pasta Downloads todos os dias às 18 horas."
          />
        </label>
        <button
          className="button primary"
          disabled={busy || !settings.ollamaModel || !text.trim()}
          onClick={async () => {
            setBusy(true);
            try {
              propose(await api.proposal(text.trim()));
            } catch (error) {
              inform(errorText(error), true);
            } finally {
              setBusy(false);
            }
          }}
        >
          {busy ? (
            <LoaderCircle size={17} className="spin" />
          ) : (
            <Sparkles size={17} />
          )}
          {busy ? "Gerando proposta…" : "Gerar proposta"}
        </button>
        <div className="assistant-examples">
          <Layers3 size={16} />
          <button
            className="text-button"
            onClick={() =>
              setText(
                "Organize minha pasta Downloads todos os dias às 18 horas.",
              )
            }
          >
            Usar exemplo de organização
          </button>
          <button
            className="text-button"
            onClick={() =>
              setText(
                "Exiba um lembrete para revisar minhas tarefas todos os dias às 9h.",
              )
            }
          >
            Usar exemplo de lembrete
          </button>
        </div>
      </section>
    </>
  );
}
