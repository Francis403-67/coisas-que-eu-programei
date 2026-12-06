import {
  Activity,
  ArrowRight,
  Bell,
  CalendarClock,
  CheckCircle2,
  ChevronRight,
  Clock3,
  FolderTree,
  Layers3,
  Plus,
  Workflow,
  Zap,
} from "lucide-react";
import { templates, type Overview, type Run } from "./model";
import { RunTable } from "./ui";

type Props = {
  data: Overview;
  create: () => void;
  showTemplates: () => void;
  showHistory: () => void;
  useTemplate: (index: number) => void;
  onRun: (run: Run) => void;
};
export function Dashboard({
  data,
  create,
  showTemplates,
  showHistory,
  useTemplate,
  onRun,
}: Props) {
  const active = data.flows.filter((flow) => flow.enabled).length;
  const total = data.flows.length;
  const percent = data.completedToday
    ? `${Math.round((data.succeededToday / data.completedToday) * 100)}%`
    : "—";
  const stats = [
    {
      label: "Total de automações",
      value: total,
      caption: `${total - active} desativada(s)`,
      icon: Workflow,
      color: "purple",
    },
    {
      label: "Automações ativas",
      value: active,
      caption: "Disponíveis para disparo",
      icon: Zap,
      color: "green",
    },
    {
      label: "Execuções hoje",
      value: data.completedToday,
      caption: "Desde a meia-noite",
      icon: Activity,
      color: "blue",
    },
    {
      label: "Taxa de sucesso",
      value: percent,
      caption: data.completedToday
        ? "Execuções concluídas hoje"
        : "Aguardando execuções",
      icon: CheckCircle2,
      color: "amber",
    },
  ];
  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Visão geral</h1>
          <p>Acompanhe suas automações e o que está acontecendo no AutoFlow.</p>
        </div>
        <button className="button primary" onClick={create}>
          <Plus size={17} /> Nova automação
        </button>
      </section>
      <section className="hero">
        <div className="hero-copy">
          <h2>
            Automatize sua rotina.
            <br />
            <em>Ganhe tempo no dia a dia.</em>
          </h2>
          <p>
            Conecte blocos visuais para organizar arquivos, criar lembretes e
            executar tarefas no seu computador.
          </p>
          <button className="button hero-button" onClick={showTemplates}>
            <Layers3 size={16} /> Explorar modelos <ArrowRight size={15} />
          </button>
        </div>
        <div className="hero-art" aria-hidden="true">
          <div className="art-dots" />
          <div className="art-glow" />
          <div className="wire wire-one" />
          <div className="wire wire-two" />
          <div className="wire-point" />
          <div className="art-node art-trigger">
            <span className="icon-tile purple">
              <CalendarClock size={19} />
            </span>
            <div>
              <small>GATILHO</small>
              <strong>Todos os dias</strong>
            </div>
            <i />
          </div>
          <div className="art-node art-action">
            <span className="icon-tile blue">
              <FolderTree size={19} />
            </span>
            <div>
              <small>AÇÃO</small>
              <strong>Organizar arquivos</strong>
            </div>
            <i />
          </div>
          <div className="art-node art-result">
            <span className="icon-tile green">
              <Bell size={18} />
            </span>
            <div>
              <small>AÇÃO</small>
              <strong>Notificar</strong>
            </div>
            <i />
          </div>
          <span className="art-spark one">✦</span>
          <span className="art-spark two">✧</span>
          <span className="art-spark three">✦</span>
        </div>
      </section>
      <section className="stats" aria-label="Estatísticas">
        {stats.map(({ label, value, caption, icon: Icon, color }) => (
          <article key={label} className="stat-card">
            <div className="stat-top">
              <span className={`icon-tile ${color}`}>
                <Icon size={18} />
              </span>
              <span>{label}</span>
            </div>
            <div className="stat-value">{value}</div>
            <p>{caption}</p>
          </article>
        ))}
      </section>
      <div className="dashboard-grid">
        <section className="panel">
          <div className="panel-head">
            <div className="panel-title">
              <Clock3 size={19} />
              <h2>Execuções recentes</h2>
            </div>
            <button className="text-button purple-text" onClick={showHistory}>
              Ver histórico <ChevronRight size={15} />
            </button>
          </div>
          <RunTable runs={data.runs.slice(0, 5)} onRun={onRun} compact />
        </section>
        <section className="panel">
          <div className="panel-head">
            <div className="panel-title">
              <Layers3 size={19} />
              <h2>Modelos prontos</h2>
            </div>
            <button className="text-button purple-text" onClick={showTemplates}>
              Ver todos <ChevronRight size={15} />
            </button>
          </div>
          <div className="quick-templates">
            {templates.map(({ name, description, icon: Icon, tone }, index) => (
              <button
                className="quick-template"
                key={name}
                onClick={() => useTemplate(index)}
              >
                <span className={`icon-tile ${tone}`}>
                  <Icon size={18} />
                </span>
                <span>
                  <strong>{name}</strong>
                  <small>{description}</small>
                </span>
                <ChevronRight size={16} className="chevron" />
              </button>
            ))}
          </div>
        </section>
      </div>
    </>
  );
}
