import { createRoot } from "react-dom/client";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Bell,
  Cable,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Clock3,
  FlaskConical,
  GitFork,
  LayoutDashboard,
  Layers3,
  LoaderCircle,
  Menu,
  Settings2,
  ShieldCheck,
  Sparkles,
  Workflow,
  X,
} from "lucide-react";
import { api, errorText } from "./api";
import { Dashboard } from "./Dashboard";
import { Editor } from "./Editor";
import {
  AssistantPage,
  Automations,
  History,
  Preferences,
  RunDetail,
  TemplateGallery,
} from "./Views";
import { Empty, Loading, Modal } from "./ui";
import {
  destructive,
  draft,
  localDate,
  templates,
  type Flow,
  type Overview,
  type Run,
  type Settings,
} from "./model";
import "./styles.css";

type Page =
  | "dashboard"
  | "automations"
  | "history"
  | "templates"
  | "assistant"
  | "settings";
type Toast = { id: string; message: string; error: boolean };
type Confirmation = {
  title: string;
  detail: string;
  action: string;
  danger: boolean;
  answer: (confirmed: boolean) => void;
};
const pages = [
  ["dashboard", "Visão geral", LayoutDashboard],
  ["automations", "Automações", Workflow],
  ["history", "Histórico", Clock3],
  ["templates", "Modelos", Layers3],
  ["assistant", "Assistente de IA", Sparkles],
  ["settings", "Configurações", Settings2],
] as const;

function App() {
  const [page, setPage] = useState<Page>("dashboard");
  const [data, setData] = useState<Overview>();
  const [settings, setSettings] = useState<Settings>();
  const [fetchError, setFetchError] = useState("");
  const [editor, setEditor] = useState<{ flow: Flow; proposal: boolean }>();
  const [runDetail, setRunDetail] = useState<Run>();
  const [confirmation, setConfirmation] = useState<Confirmation>();
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [notices, setNotices] = useState<Toast[]>([]);
  const [noticeOpen, setNoticeOpen] = useState(false);
  const [unseen, setUnseen] = useState(0);
  const [menuOpen, setMenuOpen] = useState(false);
  const [starting, setStarting] = useState<Set<string>>(new Set());
  const knownRuns = useRef<Map<string, Run> | null>(null);
  const beforeLeave = useRef<(() => Promise<void>) | null>(null);
  const previous = useRef<HTMLDivElement>(null);

  const inform = useCallback((message: string, error = false) => {
    const id = crypto.randomUUID();
    const item = { id, message, error };
    setToasts((current) => [...current.slice(-3), item]);
    setNotices((current) => [item, ...current].slice(0, 30));
    setUnseen((n) => n + 1);
    window.setTimeout(
      () =>
        setToasts((current) => current.filter((message) => message.id !== id)),
      error ? 8500 : 4500,
    );
  }, []);
  const refresh = useCallback(async () => {
    const current = await api.overview();
    setData(current);
    setFetchError("");
    const previous = knownRuns.current;
    if (previous) {
      for (const run of current.runs) {
        if (
          previous.get(run.id)?.status === "running" &&
          run.status !== "running"
        ) {
          inform(`${run.flowName}: ${run.detail}`, run.status === "error");
        }
      }
    }
    knownRuns.current = new Map(current.runs.map((run) => [run.id, run]));
  }, [inform]);
  const load = useCallback(async () => {
    try {
      const [settings] = await Promise.all([api.settings(), refresh()]);
      setSettings(settings);
    } catch (error) {
      setFetchError(errorText(error));
    }
  }, [refresh]);
  useEffect(() => {
    void load();
  }, [load]);
  useEffect(() => {
    if (!settings) return;
    const timer = setInterval(() => {
      void refresh().catch((error) => setFetchError(errorText(error)));
    }, 1500);
    return () => clearInterval(timer);
  }, [refresh, settings]);
  useEffect(() => {
    previous.current?.scrollTo({ top: 0 });
  }, [page, editor?.flow.id]);

  async function navigate(next: Page) {
    if (beforeLeave.current) {
      try {
        await beforeLeave.current();
      } catch (error) {
        inform(errorText(error), true);
        return;
      }
    }
    setEditor(undefined);
    setPage(next);
    setMenuOpen(false);
  }
  function confirm(
    title: string,
    detail: string,
    action: string,
    danger = false,
  ) {
    return new Promise<boolean>((answer) =>
      setConfirmation({ title, detail, action, danger, answer }),
    );
  }
  function resolve(confirmed: boolean) {
    confirmation?.answer(confirmed);
    setConfirmation(undefined);
  }
  async function perform(work: () => Promise<void>) {
    try {
      await work();
    } catch (error) {
      inform(errorText(error), true);
    }
  }
  function edit(flow: Flow, proposal = false) {
    setEditor({ flow, proposal });
    setMenuOpen(false);
  }
  async function create(flow = draft()) {
    await perform(async () => {
      const saved = await api.save(flow);
      edit(saved);
      await refresh();
    });
  }
  function useTemplate(index: number) {
    void create(templates[index].build());
  }
  async function run(flow: Flow, simulation: boolean, trigger?: string) {
    const needsApproval = !simulation && flow.nodes.some(destructive);
    if (
      needsApproval &&
      !(await confirm(
        "Confirmar operações de alteração",
        `A execução de “${flow.name}” pode alterar arquivos nas pastas autorizadas ou enviar operações de escrita a um serviço HTTP local.`,
        "Autorizar e executar",
        true,
      ))
    )
      return;
    setStarting((value) => new Set(value).add(flow.id));
    try {
      const id = await api.run(flow.id, simulation, needsApproval, trigger);
      inform(simulation ? "Simulação iniciada." : "Execução iniciada.");
      await refresh();
      const created = (await api.runs()).find((item) => item.id === id);
      if (created) setRunDetail(created);
    } finally {
      setStarting(
        (value) => new Set([...value].filter((item) => item !== flow.id)),
      );
    }
  }
  async function toggle(flow: Flow) {
    const needsApproval = !flow.enabled && flow.nodes.some(destructive);
    if (
      needsApproval &&
      !(await confirm(
        "Autorizar alterações recorrentes",
        `Autorize “${flow.name}” a alterar arquivos nas pastas autorizadas ou enviar operações de escrita a um serviço HTTP local quando um gatilho disparar. Alterar o fluxo ou as pastas revoga a aprovação.`,
        "Ativar automação",
        true,
      ))
    )
      return;
    const next = await api.enable(flow.id, !flow.enabled, needsApproval);
    inform(next.enabled ? "Automação ativada." : "Automação pausada.");
    await refresh();
    return next;
  }
  const running = new Set([
    ...starting,
    ...(data?.runs
      .filter((run) => run.status === "running")
      .map((run) => run.flowId) ?? []),
  ]);
  const title = editor
    ? "Editor visual"
    : pages.find(([key]) => key === page)?.[1];
  const completed =
    data?.runs.filter((run) => run.status === "error").slice(0, 5) ?? [];
  return (
    <div className={`app-shell ${editor ? "editing" : ""}`}>
      <aside className={`sidebar ${menuOpen ? "open" : ""}`}>
        <button className="brand" onClick={() => void navigate("dashboard")}>
          <span className="brand-mark">
            <GitFork size={23} />
          </span>
          <span>
            <strong>
              Auto<span>Flow</span>
            </strong>
            <small>AUTOMAÇÃO VISUAL</small>
          </span>
        </button>
        <nav aria-label="Navegação principal">
          <div className="nav-label">ESPAÇO DE TRABALHO</div>
          {pages.slice(0, 5).map(([key, label, Icon]) => (
            <button
              key={key}
              className={`nav-button ${(editor ? key === "automations" : key === page) ? "current" : ""}`}
              aria-current={!editor && key === page ? "page" : undefined}
              onClick={() => void navigate(key)}
            >
              <Icon size={18} />
              <span>{label}</span>
            </button>
          ))}
          <div className="nav-label secondary-label">PREFERÊNCIAS</div>
          {pages.slice(5).map(([key, label, Icon]) => (
            <button
              key={key}
              className={`nav-button ${!editor && key === page ? "current" : ""}`}
              aria-current={!editor && key === page ? "page" : undefined}
              onClick={() => void navigate(key)}
            >
              <Icon size={18} />
              <span>{label}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="local-card">
            <span className="local-icon">
              <ShieldCheck size={19} />
            </span>
            <span>
              <strong>Ambiente local</strong>
              <small>Dados neste computador</small>
            </span>
            <i />
          </div>
          <span className="version">AutoFlow v0.1.0</span>
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumb">
            <button
              className="icon-button mobile-menu"
              onClick={() => setMenuOpen((value) => !value)}
              title="Menu"
              aria-label="Menu"
            >
              <Menu size={20} />
            </button>
            <span>Área de trabalho</span>
            <ChevronRight size={14} />
            <strong>{title}</strong>
          </div>
          <div className="header-actions">
            <span className={`connection ${fetchError ? "offline" : ""}`}>
              <i />
              {fetchError ? "Conexão indisponível" : "Modo local"}
            </span>
            <span className="header-divider" />
            <button
              className="icon-button bell-button"
              aria-label="Notificações"
              title="Notificações"
              onClick={() => {
                setNoticeOpen(true);
                setUnseen(0);
              }}
            >
              <Bell size={19} />
              {unseen > 0 && <i />}
            </button>
          </div>
        </header>
        <main
          ref={previous}
          className={editor ? "editor-main" : "main-content"}
        >
          {!settings || !data ? (
            fetchError ? (
              <section className="panel unavailable">
                <Empty
                  title="O AutoFlow precisa do aplicativo desktop"
                  description={fetchError}
                >
                  <button
                    className="button secondary"
                    onClick={() => void load()}
                  >
                    Tentar novamente
                  </button>
                </Empty>
              </section>
            ) : (
              <Loading label="Abrindo o AutoFlow…" />
            )
          ) : editor ? (
            <Editor
              key={editor.flow.id}
              initial={editor.flow}
              proposal={editor.proposal}
              saving={() => {
                void refresh().catch((error) => inform(errorText(error), true));
              }}
              back={() => {
                setEditor(undefined);
                setPage("automations");
              }}
              inform={inform}
              run={run}
              interrupt={async (id) => {
                await api.cancel(id);
                inform("Interrupção solicitada.");
              }}
              toggle={toggle}
              running={running.has(editor.flow.id)}
              registerLeave={(callback) => {
                beforeLeave.current = callback;
              }}
            />
          ) : (
            <>
              {page === "dashboard" && (
                <Dashboard
                  data={data}
                  create={() => void create()}
                  showHistory={() => void navigate("history")}
                  showTemplates={() => void navigate("templates")}
                  useTemplate={useTemplate}
                  onRun={setRunDetail}
                />
              )}
              {page === "automations" && (
                <Automations
                  flows={data.flows}
                  running={running}
                  create={() => void create()}
                  importFile={() =>
                    void perform(async () => {
                      const flow = await api.import();
                      if (flow) {
                        inform(
                          "Automação importada e desativada para revisão.",
                        );
                        edit(flow);
                        await refresh();
                      }
                    })
                  }
                  edit={edit}
                  run={(flow, sim) => void perform(() => run(flow, sim))}
                  toggle={(flow) =>
                    void perform(async () => {
                      await toggle(flow);
                    })
                  }
                  remove={(flow) =>
                    void perform(async () => {
                      if (
                        await confirm(
                          "Excluir automação",
                          `“${flow.name}” será removida. O histórico de execuções será preservado.`,
                          "Excluir automação",
                          true,
                        )
                      ) {
                        await api.remove(flow.id);
                        inform("Automação excluída.");
                        await refresh();
                      }
                    })
                  }
                  duplicate={(flow) =>
                    void perform(async () => {
                      const copy = await api.save({
                        ...flow,
                        id: crypto.randomUUID(),
                        name: `${flow.name.slice(0, 42)} (cópia)`,
                        revision: 0,
                      });
                      inform("Automação duplicada.");
                      edit(copy);
                      await refresh();
                    })
                  }
                  cancel={(flow) =>
                    void perform(async () => {
                      await api.cancel(flow.id);
                      inform("Interrupção solicitada.");
                    })
                  }
                  exportFile={(flow) =>
                    void perform(async () => {
                      if (await api.export(flow))
                        inform("Arquivo JSON exportado.");
                    })
                  }
                />
              )}
              {page === "history" && (
                <History
                  latest={data.runs}
                  onRun={setRunDetail}
                  inform={inform}
                />
              )}
              {page === "templates" && (
                <TemplateGallery useTemplate={useTemplate} />
              )}
              {page === "assistant" && (
                <AssistantPage
                  settings={settings}
                  configure={() => void navigate("settings")}
                  inform={inform}
                  propose={(flow) => edit(flow, true)}
                />
              )}
              {page === "settings" && (
                <Preferences
                  initial={settings}
                  inform={inform}
                  save={async (value) => {
                    const saved = await api.saveSettings(value);
                    setSettings(saved);
                    inform("Configurações salvas.");
                    await refresh();
                    return saved;
                  }}
                />
              )}
            </>
          )}
        </main>
      </div>
      {runDetail && (
        <RunDetail
          key={runDetail.id}
          initial={runDetail}
          latest={data?.runs ?? []}
          close={() => setRunDetail(undefined)}
          inform={inform}
        />
      )}
      {noticeOpen && (
        <Modal title="Notificações" onClose={() => setNoticeOpen(false)}>
          {notices.length || completed.length ? (
            <div className="notice-list">
              {notices.map((notice) => (
                <div key={notice.id}>
                  {notice.error ? (
                    <CircleAlert size={17} />
                  ) : (
                    <CheckCircle2 size={17} />
                  )}
                  <span>{notice.message}</span>
                </div>
              ))}
              {completed.map((run) => (
                <button
                  className="text-button"
                  key={run.id}
                  onClick={() => {
                    setNoticeOpen(false);
                    setRunDetail(run);
                  }}
                >
                  <CircleAlert size={17} />
                  <span>
                    {run.flowName} · {localDate(run.startedAt)}
                  </span>
                  <ChevronRight size={15} />
                </button>
              ))}
            </div>
          ) : (
            <Empty
              title="Tudo em dia"
              description="Os avisos do AutoFlow aparecerão aqui."
            />
          )}
        </Modal>
      )}
      {confirmation && (
        <Modal title={confirmation.title} onClose={() => resolve(false)}>
          <div className="confirm-body">
            <span
              className={`icon-tile large ${confirmation.danger ? "amber" : "purple"}`}
            >
              <CircleAlert size={24} />
            </span>
            <p>{confirmation.detail}</p>
          </div>
          <div className="toolbar dialog-actions">
            <button
              className="button secondary"
              autoFocus
              onClick={() => resolve(false)}
            >
              Cancelar
            </button>
            <button
              className={`button ${confirmation.danger ? "danger" : "primary"}`}
              onClick={() => resolve(true)}
            >
              {confirmation.action}
            </button>
          </div>
        </Modal>
      )}
      <div className="toasts" aria-live="polite">
        {toasts.map((toast) => (
          <div className={`toast ${toast.error ? "error" : ""}`} key={toast.id}>
            {toast.error ? (
              <CircleAlert size={18} />
            ) : (
              <CheckCircle2 size={18} />
            )}
            <span>{toast.message}</span>
            <button
              className="icon-button"
              title="Dispensar aviso"
              aria-label="Dispensar aviso"
              onClick={() =>
                setToasts((current) =>
                  current.filter((item) => item.id !== toast.id),
                )
              }
            >
              <X size={16} />
            </button>
          </div>
        ))}
      </div>
      {fetchError && settings && (
        <div className="connection-warning">
          <Cable size={16} />
          <span>{fetchError}</span>
          <button className="text-button" onClick={() => void load()}>
            <LoaderCircle size={15} /> Reconectar
          </button>
        </div>
      )}
      {editor &&
        data?.runs.some(
          (run) => run.flowId === editor.flow.id && run.status === "running",
        ) && (
          <button
            className="live-run button secondary"
            onClick={() => {
              const running = data.runs.find(
                (run) =>
                  run.flowId === editor.flow.id && run.status === "running",
              );
              if (running) setRunDetail(running);
            }}
          >
            <FlaskConical size={16} /> Ver execução
          </button>
        )}
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
