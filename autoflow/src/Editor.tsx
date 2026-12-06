import { useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Connection,
  type Edge,
  type Node,
  type NodeProps,
  type NodeChange,
  type NodePositionChange,
} from "@xyflow/react";
import {
  ArrowLeft,
  Check,
  ChevronDown,
  CircleAlert,
  CircleStop,
  FlaskConical,
  FolderOpen,
  GripVertical,
  LoaderCircle,
  Pause,
  Play,
  Plus,
  Search,
  Settings2,
  Sparkles,
  Trash2,
  Workflow,
  Zap,
} from "lucide-react";
import { api, errorText } from "./api";
import {
  block,
  catalog,
  destructive,
  groupLabel,
  groups,
  portLabel,
  ports,
  type Block,
  type Field,
  type Flow,
  type Kind,
  type Port,
} from "./model";
import "@xyflow/react/dist/style.css";

type Graphic = Node<{ block: Block }, "block">;
function CanvasNode({ data, selected }: NodeProps<Graphic>) {
  const node = data.block;
  const def = catalog[node.kind];
  const Icon = def.icon;
  const outputs = ports(node.kind);
  const summary = ["time", "path", "source", "message", "seconds", "name"]
    .map((key) => node.config[key])
    .find(Boolean);
  return (
    <div className={`canvas-node ${def.group} ${selected ? "selected" : ""}`}>
      {def.group !== "trigger" && (
        <Handle type="target" position={Position.Left} aria-label="Entrada" />
      )}
      <div className="node-top">
        <span className={`icon-tile ${def.group}`}>
          <Icon size={17} />
        </span>
        <div>
          <span>{groupLabel[def.group]}</span>
          <strong>{def.label}</strong>
        </div>
        <GripVertical size={14} className="node-grip" />
      </div>
      {summary && <p title={summary}>{summary}</p>}
      <div className="ports">
        {outputs.map((port) => (
          <div className={`port ${port}`} key={port}>
            <span>{portLabel[port]}</span>
            <Handle
              id={port}
              type="source"
              position={Position.Right}
              aria-label={portLabel[port]}
            />
          </div>
        ))}
      </div>
    </div>
  );
}
const nodeTypes = { block: CanvasNode };
const portColors: Record<Port, string> = {
  next: "#a480ff",
  yes: "#49d2a5",
  no: "#f6b866",
  body: "#68b4ff",
  error: "#ee8289",
};

type EditorProps = {
  initial: Flow;
  proposal: boolean;
  saving: (flow: Flow) => void;
  back: () => void;
  inform: (message: string, error?: boolean) => void;
  run: (flow: Flow, simulation: boolean, trigger?: string) => Promise<void>;
  toggle: (flow: Flow) => Promise<Flow | undefined>;
  running: boolean;
  interrupt: (id: string) => Promise<void>;
  registerLeave: (callback: (() => Promise<void>) | null) => void;
};
export function Editor(props: EditorProps) {
  return (
    <ReactFlowProvider>
      <FlowEditor {...props} />
    </ReactFlowProvider>
  );
}

function FlowEditor({
  initial,
  proposal,
  saving,
  back,
  inform,
  run,
  toggle,
  running,
  interrupt,
  registerLeave,
}: EditorProps) {
  const [flow, setFlow] = useState(initial);
  const [review, setReview] = useState(proposal);
  const [selected, setSelected] = useState<string>();
  const [measurements, setMeasurements] = useState<
    Map<string, NonNullable<Graphic["measured"]>>
  >(() => new Map());
  const [selectedEdges, setSelectedEdges] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const [trigger, setTrigger] = useState("");
  const [status, setStatus] = useState<
    "clean" | "pending" | "saving" | "error"
  >("clean");
  const [busy, setBusy] = useState(false);
  const pendingFit = useRef(false);
  const editor = useReactFlow<Graphic, Edge>();
  const current = useRef(initial);
  const dirty = useRef(false);
  const activeSave = useRef<Promise<Flow> | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const latest = useRef({ saving, inform });
  latest.current = { saving, inform };

  useEffect(() => () => window.clearTimeout(timer.current), []);

  function update(updateFlow: (value: Flow) => Flow, persist = true) {
    const next = updateFlow(current.current);
    current.current = next;
    setFlow(next);
    if (!persist) return;
    dirty.current = true;
    if (review) return;
    setStatus("pending");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      void flush().catch((error) =>
        latest.current.inform(errorText(error), true),
      );
    }, 650);
  }

  async function flush(): Promise<Flow> {
    window.clearTimeout(timer.current);
    if (activeSave.current) await activeSave.current;
    if (!dirty.current) return current.current;
    const snapshot = current.current;
    dirty.current = false;
    setStatus("saving");
    const request = api
      .save(snapshot)
      .then((saved) => {
        const edited = current.current !== snapshot;
        const next = edited
          ? {
              ...current.current,
              revision: saved.revision,
              enabled: saved.enabled,
              approvedRevision: saved.approvedRevision,
              updatedAt: saved.updatedAt,
            }
          : saved;
        current.current = next;
        setFlow(next);
        latest.current.saving(saved);
        setStatus(dirty.current ? "pending" : "clean");
        return next;
      })
      .catch((error) => {
        dirty.current = true;
        setStatus("error");
        throw error;
      })
      .finally(() => {
        activeSave.current = null;
      });
    activeSave.current = request;
    return request;
  }

  const leave = useRef<() => Promise<void>>(async () => {});
  leave.current = async () => {
    if (!review) await flush();
  };
  const register = useRef(registerLeave);
  useEffect(() => {
    register.current(() => leave.current());
    return () => register.current(null);
  }, []);

  async function perform(action: () => Promise<void>) {
    setBusy(true);
    try {
      await action();
    } catch (error) {
      inform(errorText(error), true);
    } finally {
      setBusy(false);
    }
  }

  const nodes = useMemo<Graphic[]>(
    () =>
      flow.nodes.map((node) => ({
        id: node.id,
        type: "block",
        data: { block: node },
        position: node.position,
        measured: measurements.get(node.id),
        selected: selected === node.id,
      })),
    [flow.nodes, measurements, selected],
  );
  const edges = useMemo<Edge[]>(
    () =>
      flow.edges.map((edge) => ({
        ...edge,
        sourceHandle: edge.port,
        type: "smoothstep",
        selected: selectedEdges.includes(edge.id),
        style: { stroke: portColors[edge.port], strokeWidth: 2 },
      })),
    [flow.edges, selectedEdges],
  );
  const node = flow.nodes.find((item) => item.id === selected);
  const triggers = flow.nodes.filter(
    (item) => catalog[item.kind].group === "trigger",
  );
  const chosenTrigger = triggers.some((item) => item.id === trigger)
    ? trigger
    : "";

  useEffect(() => {
    if (!pendingFit.current) return;
    pendingFit.current = false;
    void editor.fitView({ maxZoom: 1.1, padding: 0.2 });
  }, [editor, flow.nodes.length]);

  function append(kind: Kind, position?: { x: number; y: number }) {
    if (current.current.nodes.length >= 128) {
      inform("O fluxo atingiu o limite de 128 blocos.", true);
      return;
    }
    const previous = current.current.nodes.reduce<Block | undefined>(
      (rightmost, item) =>
        !rightmost || item.position.x > rightmost.position.x ? item : rightmost,
      undefined,
    );
    const node = block(
      kind,
      position ?? {
        x: previous ? previous.position.x + 265 : 20,
        y: previous?.position.y ?? 40,
      },
    );
    pendingFit.current = !position || !previous;
    update((value) => ({ ...value, nodes: [...value.nodes, node] }));
    setSelected(node.id);
  }
  function remove(ids: string[]) {
    update((value) => ({
      ...value,
      nodes: value.nodes.filter((node) => !ids.includes(node.id)),
      edges: value.edges.filter(
        (edge) => !ids.includes(edge.source) && !ids.includes(edge.target),
      ),
    }));
    setMeasurements((value) => {
      const next = new Map(value);
      for (const id of ids) next.delete(id);
      return next;
    });
    if (selected && ids.includes(selected)) setSelected(undefined);
  }
  function changeNodes(changes: NodeChange<Graphic>[]) {
    const removed = changes.flatMap((change) =>
      change.type === "remove" ? [change.id] : [],
    );
    if (removed.length) remove(removed);
    const dimensions = changes.filter((change) => change.type === "dimensions");
    if (dimensions.length) {
      // React Flow needs its measured dimensions when controlled nodes are replaced.
      setMeasurements((value) => {
        let next = value;
        for (const { id, dimensions: size } of dimensions) {
          if (!size || removed.includes(id)) continue;
          const previous = next.get(id);
          if (previous?.width === size.width && previous?.height === size.height)
            continue;
          if (next === value) next = new Map(value);
          next.set(id, size);
        }
        return next;
      });
    }
    const selection = changes.filter((change) => change.type === "select");
    if (selection.length)
      setSelected(
        (value) =>
          [...selection].reverse().find((change) => change.selected)?.id ??
          (selection.some((change) => change.id === value) ? undefined : value),
      );
    const positions = changes.filter(
      (change): change is NodePositionChange =>
        change.type === "position" && change.position !== undefined,
    );
    if (!positions.length) return;
    update(
      (value) => ({
        ...value,
        nodes: value.nodes.map((node) => {
          const position = positions.find(
            (change) => change.id === node.id,
          )?.position;
          return position ? { ...node, position } : node;
        }),
      }),
      positions.some((change) => change.dragging !== true),
    );
  }
  function connectable(connection: Connection | Edge) {
    const { source, target, sourceHandle } = connection;
    const value = current.current;
    const from = value.nodes.find((node) => node.id === source);
    const to = value.nodes.find((node) => node.id === target);
    if (
      !from ||
      !to ||
      catalog[to.kind].group === "trigger" ||
      !ports(from.kind).includes(sourceHandle as Port) ||
      value.edges.some(
        (edge) => edge.source === source && edge.port === sourceHandle,
      )
    )
      return false;
    const seen = new Set<string>();
    const cycle = (id: string): boolean => {
      if (id === source) return true;
      if (seen.has(id)) return false;
      seen.add(id);
      return value.edges.some(
        (edge) => edge.source === id && cycle(edge.target),
      );
    };
    return !cycle(target);
  }
  function place(event: DragEvent) {
    event.preventDefault();
    const kind = event.dataTransfer.getData("application/autoflow");
    if (Object.hasOwn(catalog, kind))
      append(
        kind as Kind,
        editor.screenToFlowPosition({ x: event.clientX, y: event.clientY }),
      );
  }
  const saveButton =
    status === "saving" ? (
      <LoaderCircle size={14} className="spin" />
    ) : status === "error" ? (
      <CircleAlert size={14} />
    ) : (
      <Check size={14} />
    );
  return (
    <div className="editor">
      <div className="editor-heading">
        <button
          className="icon-button back-button"
          title="Voltar"
          aria-label="Voltar"
          disabled={busy}
          onClick={() =>
            void perform(async () => {
              if (!review) await flush();
              back();
            })
          }
        >
          <ArrowLeft size={20} />
        </button>
        <div className="editor-name">
          <input
            aria-label="Nome da automação"
            value={flow.name}
            maxLength={55}
            onChange={(event) =>
              update((value) => ({ ...value, name: event.target.value }))
            }
          />
          {!review && (
            <button
              className={`save-status ${status}`}
              onClick={() =>
                void perform(async () => {
                  await flush();
                })
              }
              disabled={busy || status === "clean"}
            >
              {saveButton}
              {
                {
                  clean: "Salvo automaticamente",
                  pending: "Alterações pendentes",
                  saving: "Salvando…",
                  error: "Falha ao salvar · Tentar de novo",
                }[status]
              }
            </button>
          )}
        </div>
        {!review && (
          <div className="toolbar editor-actions">
            {triggers.length > 1 && (
              <select
                aria-label="Gatilho para execução manual"
                value={chosenTrigger}
                onChange={(event) => setTrigger(event.target.value)}
              >
                <option value="">Gatilho padrão</option>
                {triggers.map((node) => (
                  <option key={node.id} value={node.id}>
                    {catalog[node.kind].label} · {node.id.slice(0, 5)}
                  </option>
                ))}
              </select>
            )}
            <button
              className="button secondary"
              disabled={busy || running}
              onClick={() =>
                void perform(async () =>
                  run(await flush(), true, chosenTrigger || undefined),
                )
              }
            >
              <FlaskConical size={16} /> Simular
            </button>
            <button
              className="button secondary"
              disabled={busy}
              onClick={() =>
                void perform(async () => {
                  const saved = await toggle(await flush());
                  if (saved) {
                    current.current = saved;
                    setFlow(saved);
                  }
                })
              }
            >
              {flow.enabled ? <Pause size={16} /> : <Zap size={16} />}
              {flow.enabled ? "Pausar" : "Ativar"}
            </button>
            {running ? (
              <button
                className="button danger-subtle"
                disabled={busy}
                onClick={() => void perform(async () => interrupt(flow.id))}
              >
                <CircleStop size={16} /> Interromper
              </button>
            ) : (
              <button
                className="button primary"
                disabled={busy}
                onClick={() =>
                  void perform(async () =>
                    run(await flush(), false, chosenTrigger || undefined),
                  )
                }
              >
                <Play size={16} /> Executar
              </button>
            )}
          </div>
        )}
      </div>
      {review && (
        <div className="proposal-banner">
          <Sparkles size={21} />
          <div>
            <strong>Proposta do Ollama</strong>
            <span>
              Revise os blocos, as conexões e os caminhos antes de aprovar.
            </span>
          </div>
          <button
            className="button primary"
            disabled={busy}
            onClick={() =>
              void perform(async () => {
                dirty.current = true;
                await flush();
                setReview(false);
                inform("Proposta aprovada e salva como automação desativada.");
              })
            }
          >
            <Check size={16} /> Aprovar e salvar
          </button>
        </div>
      )}
      <div className="editor-body">
        <aside className="palette">
          <div className="aside-title">
            <Workflow size={17} />
            <h2>Blocos</h2>
          </div>
          <label className="search">
            <Search size={15} />
            <input
              placeholder="Buscar bloco…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              aria-label="Buscar bloco"
            />
          </label>
          <div className="palette-list">
            {groups.map(([group, title]) => {
              const items = (Object.keys(catalog) as Kind[]).filter(
                (kind) =>
                  catalog[kind].group === group &&
                  catalog[kind].label
                    .toLocaleLowerCase("pt-BR")
                    .includes(search.toLocaleLowerCase("pt-BR")),
              );
              return (
                items.length > 0 && (
                  <details key={group} open>
                    <summary>
                      {title}
                      <ChevronDown size={14} />
                    </summary>
                    {items.map((kind) => {
                      const def = catalog[kind];
                      const Icon = def.icon;
                      return (
                        <button
                          className="palette-item"
                          draggable
                          key={kind}
                          onDragStart={(event) => {
                            event.dataTransfer.setData(
                              "application/autoflow",
                              kind,
                            );
                            event.dataTransfer.effectAllowed = "copy";
                          }}
                          onClick={() => append(kind)}
                          title={def.description}
                        >
                          <span className={`icon-tile ${group}`}>
                            <Icon size={15} />
                          </span>
                          <span>{def.label}</span>
                          <Plus size={14} className="palette-plus" />
                        </button>
                      );
                    })}
                  </details>
                )
              );
            })}
          </div>
        </aside>
        <div
          className="canvas"
          onDragOver={(event) => {
            event.preventDefault();
            event.dataTransfer.dropEffect = "copy";
          }}
          onDrop={place}
        >
          <ReactFlow<Graphic, Edge>
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={changeNodes}
            onEdgesChange={(changes) => {
              const selected = changes.filter(
                (change) => change.type === "select",
              );
              if (selected.length)
                setSelectedEdges((value) => [
                  ...value.filter(
                    (id) => !selected.some((change) => change.id === id),
                  ),
                  ...selected
                    .filter((change) => change.selected)
                    .map((change) => change.id),
                ]);
              const removed = changes.filter(
                (change) => change.type === "remove",
              );
              if (removed.length)
                update((value) => ({
                  ...value,
                  edges: value.edges.filter(
                    (edge) => !removed.some((change) => change.id === edge.id),
                  ),
                }));
            }}
            onConnect={(connection) => {
              if (connectable(connection))
                update((value) => ({
                  ...value,
                  edges: [
                    ...value.edges,
                    {
                      id: crypto.randomUUID(),
                      source: connection.source,
                      target: connection.target,
                      port: connection.sourceHandle as Port,
                    },
                  ],
                }));
            }}
            isValidConnection={connectable}
            onNodeClick={(_, node) => setSelected(node.id)}
            onPaneClick={() => setSelected(undefined)}
            colorMode="dark"
            fitView
            minZoom={0.2}
            maxZoom={2}
            fitViewOptions={{ maxZoom: 1.1, padding: 0.2 }}
            nodesConnectable={!busy}
            nodesDraggable={!busy}
            elementsSelectable={!busy}
            edgesReconnectable={false}
            ariaLabelConfig={{
              "node.a11yDescription.default":
                "Pressione Enter para selecionar o bloco e Delete para excluir.",
              "edge.a11yDescription.default":
                "Pressione Delete para excluir a conexão selecionada.",
              "controls.ariaLabel": "Controles do editor",
              "controls.zoomIn.ariaLabel": "Aumentar zoom",
              "controls.zoomOut.ariaLabel": "Diminuir zoom",
              "controls.fitView.ariaLabel": "Enquadrar o fluxo",
              "controls.interactive.ariaLabel": "Alternar interação",
              "minimap.ariaLabel": "Minimapa do fluxo",
            }}
          >
            <Background
              variant={BackgroundVariant.Dots}
              color="#292737"
              gap={22}
              size={1.2}
            />
            <Controls showInteractive={false} />
            <MiniMap
              pannable
              zoomable
              nodeColor={(item) =>
                item.data.block &&
                catalog[(item.data.block as Block).kind].group === "trigger"
                  ? "#8b5cf6"
                  : "#4a4d69"
              }
              maskColor="rgba(10,10,16,.65)"
            />
          </ReactFlow>
          {!nodes.length && (
            <div className="canvas-empty">
              <Workflow size={34} />
              <strong>Seu fluxo começa aqui</strong>
              <span>Arraste um gatilho para o editor.</span>
            </div>
          )}
          <div className="canvas-caption">
            {nodes.length} bloco(s) · {edges.length} conexão(ões)
          </div>
        </div>
        <aside className="inspector">
          <div className="aside-title">
            <Settings2 size={17} />
            <h2>Propriedades</h2>
          </div>
          {node ? (
            <>
              <div className="inspector-intro">
                <strong>{catalog[node.kind].label}</strong>
                <p>{catalog[node.kind].description}</p>
              </div>
              {catalog[node.kind].fields.map((field) => (
                <FieldInput
                  key={`${node.id}-${field.key}`}
                  field={field}
                  value={node.config[field.key] || ""}
                  dual={
                    (node.kind === "file_watch" || node.kind === "backup") &&
                    ["path", "source"].includes(field.key)
                  }
                  inform={inform}
                  change={(input) =>
                    update((value) => ({
                      ...value,
                      nodes: value.nodes.map((item) =>
                        item.id === node.id
                          ? {
                              ...item,
                              config: { ...item.config, [field.key]: input },
                            }
                          : item,
                      ),
                    }))
                  }
                />
              ))}
              {node.kind === "file_watch" && (
                <p className="field-hint">
                  Use {"{{arquivo}}"} e {"{{evento}}"} nas ações seguintes.
                </p>
              )}
              {destructive(node) && (
                <p className="field-hint warning">
                  <CircleAlert size={15} /> Requer confirmação antes de
                  executar.
                </p>
              )}
              <button
                className="button danger-subtle"
                onClick={() => remove([node.id])}
              >
                <Trash2 size={16} /> Excluir bloco
              </button>
            </>
          ) : (
            <>
              <div className="inspector-intro">
                <strong>Sobre o fluxo</strong>
                <p>Selecione um bloco para editar suas propriedades.</p>
              </div>
              <label className="field">
                Descrição
                <textarea
                  rows={4}
                  maxLength={450}
                  value={flow.description}
                  onChange={(event) =>
                    update((value) => ({
                      ...value,
                      description: event.target.value,
                    }))
                  }
                  placeholder="O que esta automação faz?"
                />
              </label>
              {selectedEdges.length > 0 && (
                <button
                  className="button danger-subtle"
                  onClick={() => {
                    update((value) => ({
                      ...value,
                      edges: value.edges.filter(
                        (edge) => !selectedEdges.includes(edge.id),
                      ),
                    }));
                    setSelectedEdges([]);
                  }}
                >
                  <Trash2 size={16} /> Excluir conexão
                </button>
              )}
            </>
          )}
        </aside>
      </div>
    </div>
  );
}
function FieldInput({
  field,
  value,
  change,
  dual,
  inform,
}: {
  field: Field;
  value: string;
  change: (value: string) => void;
  dual: boolean;
  inform: EditorProps["inform"];
}) {
  const choose = async (directory: boolean) => {
    try {
      const path = await api.pick(directory);
      if (typeof path === "string") change(path);
    } catch (error) {
      inform(errorText(error), true);
    }
  };
  return (
    <div className="field">
      <label>
        {field.label}
        {field.optional && <small>Opcional</small>}
        {field.type === "multiline" ? (
          <textarea
            rows={4}
            maxLength={2000}
            value={value}
            onChange={(event) => change(event.target.value)}
            placeholder={field.placeholder}
          />
        ) : field.type === "select" ? (
          <select
            value={value}
            onChange={(event) => change(event.target.value)}
          >
            {!value && <option value="">Selecionar</option>}
            {field.choices?.map(([key, label]) => (
              <option value={key} key={key}>
                {label}
              </option>
            ))}
          </select>
        ) : (
          <input
            type={field.type === "time" ? "time" : "text"}
            maxLength={2000}
            value={value}
            onChange={(event) => change(event.target.value)}
            placeholder={field.placeholder}
          />
        )}
      </label>
      {(field.type === "file" || field.type === "folder") && (
        <div className="path-pickers">
          <button
            className="button small secondary"
            onClick={() => void choose(field.type === "folder")}
          >
            <FolderOpen size={14} />
            {field.type === "folder" ? "Escolher pasta" : "Escolher arquivo"}
          </button>
          {dual && (
            <button
              className="button small secondary"
              onClick={() => void choose(false)}
            >
              Arquivo
            </button>
          )}
        </div>
      )}
    </div>
  );
}
