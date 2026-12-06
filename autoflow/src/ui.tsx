import { useEffect, useRef, type ReactNode } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Clock3,
  FlaskConical,
  Inbox,
  LoaderCircle,
  X,
} from "lucide-react";
import { localDate, runTime, statusLabel, type Run } from "./model";

export function Modal({
  title,
  children,
  onClose,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="dialog"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      aria-label={title}
    >
      <div className="dialog-inner">
        <div className="dialog-head">
          <h2>{title}</h2>
          <button
            className="icon-button"
            onClick={onClose}
            title="Fechar"
            aria-label="Fechar"
          >
            <X size={20} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
export function Empty({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty">
      <div className="empty-icon">
        <Inbox size={22} />
      </div>
      <strong>{title}</strong>
      <span>{description}</span>
      {children}
    </div>
  );
}
export function RunBadge({ run }: { run: Run }) {
  const Icon =
    run.status === "running"
      ? LoaderCircle
      : run.status === "success"
        ? CheckCircle2
        : AlertCircle;
  const status =
    run.simulation && run.status === "success" ? "simulated" : run.status;
  return (
    <span className={`badge ${status}`}>
      {status === "simulated" ? (
        <FlaskConical size={13} />
      ) : (
        <Icon
          size={13}
          className={run.status === "running" ? "spin" : undefined}
        />
      )}
      {status === "simulated" ? "Simulada" : statusLabel[run.status]}
    </span>
  );
}
export function RunTable({
  runs,
  onRun,
  compact = false,
}: {
  runs: Run[];
  onRun: (run: Run) => void;
  compact?: boolean;
}) {
  if (!runs.length)
    return (
      <Empty
        title="Nenhuma execução registrada"
        description="As execuções e simulações aparecerão aqui."
      />
    );
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Automação</th>
            <th>Status</th>
            {!compact && <th>Gatilho</th>}
            <th>Início</th>
            {!compact && <th>Duração</th>}
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <tr key={run.id}>
              <td>
                <button
                  className="text-button table-link"
                  onClick={() => onRun(run)}
                >
                  {run.flowName}
                </button>
              </td>
              <td>
                <RunBadge run={run} />
              </td>
              {!compact && (
                <td>
                  {run.trigger}
                  {run.simulation && " · Simulação"}
                </td>
              )}
              <td className="timestamp">{localDate(run.startedAt)}</td>
              {!compact && (
                <td>
                  <span className="inline">
                    <Clock3 size={13} />
                    {runTime(run)}
                  </span>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function Loading({ label }: { label: string }) {
  return (
    <div className="loading">
      <LoaderCircle size={20} className="spin" />
      {label}
    </div>
  );
}
