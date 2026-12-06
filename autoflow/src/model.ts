import {
  AlarmClock,
  AppWindow,
  Bell,
  Bot,
  Braces,
  CircleAlert,
  Clock3,
  Copy,
  FileClock,
  FilePenLine,
  FolderInput,
  FolderOpen,
  FolderPlus,
  FolderTree,
  GitBranch,
  Globe2,
  HardDrive,
  Play,
  Power,
  Repeat2,
  Timer,
  Variable,
  CaseSensitive,
  Calculator,
  CalendarClock,
  FileJson,
  NotebookPen,
  type LucideIcon,
} from "lucide-react";

export type Group = "trigger" | "action" | "logic";
export type Kind =
  | "manual"
  | "schedule"
  | "interval"
  | "startup"
  | "file_watch"
  | "copy"
  | "move"
  | "rename"
  | "mkdir"
  | "organize"
  | "backup"
  | "open_app"
  | "notify"
  | "http"
  | "wait"
  | "ollama"
  | "condition"
  | "variable"
  | "format_text"
  | "calculate"
  | "date_time"
  | "json_field"
  | "log"
  | "compare"
  | "repeat"
  | "error";
export type Port = "next" | "yes" | "no" | "body" | "error";
export interface Point {
  x: number;
  y: number;
}
export interface Block {
  id: string;
  kind: Kind;
  position: Point;
  config: Record<string, string>;
}
export interface Link {
  id: string;
  source: string;
  target: string;
  port: Port;
}
export interface Flow {
  id: string;
  name: string;
  description: string;
  nodes: Block[];
  edges: Link[];
  enabled: boolean;
  revision: number;
  updatedAt: string;
  approvedRevision: number | null;
}
export interface Settings {
  roots: string[];
  background: boolean;
  autostart: boolean;
  notifications: boolean;
  ollamaUrl: string;
  ollamaModel: string;
}
export type Status =
  | "running"
  | "success"
  | "error"
  | "cancelled"
  | "interrupted";
export interface Run {
  id: string;
  flowId: string;
  flowName: string;
  simulation: boolean;
  trigger: string;
  status: Status;
  startedAt: string;
  finishedAt: string | null;
  detail: string;
}
export interface Step {
  at: string;
  nodeId: string;
  kind: Kind;
  status: "success" | "simulated" | "error";
  message: string;
}
export interface Overview {
  flows: Flow[];
  runs: Run[];
  completedToday: number;
  succeededToday: number;
}
export interface Field {
  key: string;
  label: string;
  type?: "multiline" | "time" | "file" | "folder" | "select";
  choices?: [string, string][];
  placeholder?: string;
  optional?: boolean;
}
interface Definition {
  label: string;
  description: string;
  group: Group;
  icon: LucideIcon;
  fields: Field[];
  defaults?: Record<string, string>;
  destructive?: boolean;
}
const compareOptions: [string, string][] = [
  ["eq", "Igual a"],
  ["ne", "Diferente de"],
  ["gt", "Maior que"],
  ["gte", "Maior ou igual"],
  ["lt", "Menor que"],
  ["lte", "Menor ou igual"],
  ["contains", "Contém"],
];
const compareFields: Field[] = [
  { key: "left", label: "Primeiro valor", placeholder: "{{variavel}}" },
  {
    key: "operator",
    label: "Operador",
    type: "select",
    choices: compareOptions,
  },
  { key: "right", label: "Segundo valor" },
];
const source: Field = {
  key: "source",
  label: "Arquivo de origem",
  type: "file",
  placeholder: "/caminho/arquivo.txt",
};
const target: Field = {
  key: "target",
  label: "Novo caminho completo",
  placeholder: "/caminho/novo-arquivo.txt",
};
const folder: Field = {
  key: "path",
  label: "Pasta",
  type: "folder",
  placeholder: "/caminho/pasta",
};
const output: Field = {
  key: "name",
  label: "Variável de saída",
  placeholder: "resultado",
};
export const catalog: Record<Kind, Definition> = {
  manual: {
    label: "Execução manual",
    description: "Ao clicar em Executar.",
    group: "trigger",
    icon: Play,
    fields: [],
  },
  schedule: {
    label: "Horário específico",
    description: "Todos os dias no horário local definido.",
    group: "trigger",
    icon: AlarmClock,
    fields: [{ key: "time", label: "Horário local", type: "time" }],
    defaults: { time: "18:00" },
  },
  interval: {
    label: "Intervalo de tempo",
    description: "Repete enquanto o AutoFlow está aberto.",
    group: "trigger",
    icon: Timer,
    fields: [
      {
        key: "seconds",
        label: "Intervalo em segundos",
        placeholder: "1 a 86400",
      },
    ],
    defaults: { seconds: "60" },
  },
  startup: {
    label: "Ao iniciar o AutoFlow",
    description: "Executa quando o aplicativo inicia.",
    group: "trigger",
    icon: Power,
    fields: [],
  },
  file_watch: {
    label: "Alteração de arquivo",
    description: "Observa um arquivo ou os arquivos diretos de uma pasta.",
    group: "trigger",
    icon: FileClock,
    fields: [
      { ...folder, label: "Arquivo ou pasta observada" },
      {
        key: "event",
        label: "Evento",
        type: "select",
        choices: [
          ["any", "Criação ou alteração"],
          ["created", "Criação"],
          ["modified", "Alteração"],
        ],
      },
    ],
    defaults: { event: "any" },
  },
  copy: {
    label: "Copiar arquivo",
    description: "Copia um arquivo para um destino novo.",
    group: "action",
    icon: Copy,
    fields: [source, target],
  },
  move: {
    label: "Mover arquivo",
    description: "Move um arquivo no mesmo sistema de arquivos.",
    group: "action",
    icon: FolderInput,
    fields: [source, target],
    destructive: true,
  },
  rename: {
    label: "Renomear arquivo",
    description: "Troca o nome de um arquivo na mesma pasta.",
    group: "action",
    icon: FilePenLine,
    fields: [source, target],
    destructive: true,
  },
  mkdir: {
    label: "Criar pasta",
    description: "Cria a pasta e os diretórios necessários.",
    group: "action",
    icon: FolderPlus,
    fields: [folder],
  },
  organize: {
    label: "Organizar por extensão",
    description: "Agrupa arquivos diretos em subpastas como pdf e jpg.",
    group: "action",
    icon: FolderTree,
    fields: [folder],
    destructive: true,
  },
  backup: {
    label: "Fazer backup",
    description: "Cria uma cópia de um arquivo ou pasta em um destino novo.",
    group: "action",
    icon: HardDrive,
    fields: [
      { ...source, label: "Arquivo ou pasta de origem", type: "folder" },
      target,
    ],
  },
  open_app: {
    label: "Abrir aplicativo",
    description: "Abre um aplicativo instalado da lista aprovada.",
    group: "action",
    icon: AppWindow,
    fields: [
      {
        key: "app",
        label: "Aplicativo",
        type: "select",
        choices: [
          ["files", "Arquivos"],
          ["editor", "Editor de texto"],
          ["calculator", "Calculadora"],
        ],
      },
    ],
    defaults: { app: "files" },
  },
  notify: {
    label: "Exibir notificação",
    description: "Mostra uma notificação no desktop.",
    group: "action",
    icon: Bell,
    fields: [
      { key: "title", label: "Título", optional: true },
      { key: "message", label: "Mensagem", type: "multiline" },
    ],
    defaults: { title: "AutoFlow" },
  },
  http: {
    label: "Requisição HTTP",
    description: "Consulta uma API acessível somente nesta máquina.",
    group: "action",
    icon: Globe2,
    fields: [
      {
        key: "url",
        label: "Endereço local",
        placeholder: "http://127.0.0.1:8080",
      },
      {
        key: "method",
        label: "Método",
        type: "select",
        choices: ["GET", "HEAD", "POST", "PUT", "PATCH"].map((v) => [v, v]),
      },
      {
        key: "body",
        label: "Corpo JSON (POST, PUT, PATCH)",
        type: "multiline",
        optional: true,
      },
      { ...output, optional: true },
    ],
    defaults: { method: "GET" },
  },
  wait: {
    label: "Aguardar",
    description: "Espera antes de seguir para o próximo bloco.",
    group: "action",
    icon: Clock3,
    fields: [
      { key: "seconds", label: "Tempo em segundos", placeholder: "1 a 3600" },
    ],
    defaults: { seconds: "5" },
  },
  ollama: {
    label: "Consultar Ollama",
    description: "Envia um texto ao modelo local configurado.",
    group: "action",
    icon: Bot,
    fields: [{ key: "prompt", label: "Instrução", type: "multiline" }, output],
    defaults: { name: "resposta" },
  },
  condition: {
    label: "Condição SE / SENÃO",
    description: "Escolhe a saída Sim ou Senão.",
    group: "logic",
    icon: GitBranch,
    fields: compareFields,
    defaults: { operator: "eq" },
  },
  format_text: {
    label: "Formatar texto", description: "Remove espaços nas pontas ou altera maiúsculas e minúsculas.",
    group: "logic", icon: CaseSensitive,
    fields: [{ key: "value", label: "Texto", type: "multiline", optional: true }, { key: "mode", label: "Formato", type: "select", choices: [["trim", "Remover espaços nas pontas"], ["upper", "Maiúsculas"], ["lower", "Minúsculas"]] }, output],
    defaults: { mode: "trim", name: "texto" },
  },
  calculate: {
    label: "Calcular", description: "Soma, subtrai, multiplica ou divide números e guarda o resultado.",
    group: "logic", icon: Calculator,
    fields: [{ key: "left", label: "Primeiro número" }, { key: "operator", label: "Operação", type: "select", choices: [["add", "Somar"], ["subtract", "Subtrair"], ["multiply", "Multiplicar"], ["divide", "Dividir"]] }, { key: "right", label: "Segundo número" }, output],
    defaults: { operator: "add", name: "resultado" },
  },
  date_time: {
    label: "Obter data e hora", description: "Guarda a data ou hora local. O formato para arquivos ajuda a nomear backups.",
    group: "logic", icon: CalendarClock,
    fields: [{ key: "mode", label: "Formato", type: "select", choices: [["iso", "Data e hora completas"], ["date", "Só a data"], ["time", "Só a hora"], ["stamp", "Para nomes de arquivos"]] }, output],
    defaults: { mode: "iso", name: "datahora" },
  },
  json_field: {
    label: "Extrair valor de JSON", description: "Seleciona um campo com JSON Pointer, como /itens/0/nome.",
    group: "logic", icon: FileJson,
    fields: [{ key: "value", label: "JSON de origem", type: "multiline", placeholder: "{{resposta}}" }, { key: "pointer", label: "Caminho do campo", placeholder: "/itens/0/nome", optional: true }, output],
    defaults: { name: "campo" },
  },
  log: {
    label: "Registrar mensagem", description: "Grava uma mensagem nos passos do histórico.",
    group: "action", icon: NotebookPen,
    fields: [{ key: "message", label: "Mensagem", type: "multiline" }],
  },
  variable: {
    label: "Definir variável",
    description: "Guarda um valor para usar em {{nome}}.",
    group: "logic",
    icon: Variable,
    fields: [
      { key: "name", label: "Nome", placeholder: "nome" },
      { key: "value", label: "Valor", type: "multiline", optional: true },
    ],
  },
  compare: {
    label: "Comparar valores",
    description: "Guarda true ou false em uma variável.",
    group: "logic",
    icon: Braces,
    fields: [...compareFields, output],
    defaults: { operator: "eq", name: "comparacao" },
  },
  repeat: {
    label: "Repetir",
    description: "Executa a saída Corpo e então segue pela saída Próximo.",
    group: "logic",
    icon: Repeat2,
    fields: [
      {
        key: "count",
        label: "Quantidade de repetições",
        placeholder: "1 a 100",
      },
    ],
    defaults: { count: "3" },
  },
  error: {
    label: "Tratar erro",
    description: "Recebe a saída Erro e disponibiliza {{erro}}.",
    group: "logic",
    icon: CircleAlert,
    fields: [
      {
        key: "message",
        label: "Mensagem para o histórico",
        type: "multiline",
        optional: true,
      },
    ],
  },
};
export const groups: [Group, string][] = [
  ["trigger", "Gatilhos"],
  ["action", "Ações"],
  ["logic", "Lógica"],
];
export const groupLabel: Record<Group, string> = {
  trigger: "Gatilho",
  action: "Ação",
  logic: "Lógica",
};
export const portLabel: Record<Port, string> = {
  next: "Próximo",
  yes: "Sim",
  no: "Senão",
  body: "Corpo",
  error: "Erro",
};
export function ports(kind: Kind): Port[] {
  if (catalog[kind].group === "trigger") return ["next"];
  if (kind === "condition") return ["yes", "no", "error"];
  if (kind === "repeat") return ["body", "next", "error"];
  return ["next", "error"];
}
export function destructive(node: Block) {
  return Boolean(
    catalog[node.kind].destructive ||
      (node.kind === "http" &&
        ["POST", "PUT", "PATCH"].includes(node.config.method)),
  );
}
export function block(
  kind: Kind,
  position: Point,
  config: Record<string, string> = {},
): Block {
  return {
    kind,
    position,
    id: crypto.randomUUID(),
    config: { ...catalog[kind].defaults, ...config },
  };
}
export function draft(
  name = "Nova automação",
  description = "",
  nodes = [block("manual", { x: 20, y: 40 })],
): Flow {
  return {
    id: crypto.randomUUID(),
    name,
    description,
    nodes,
    edges: [],
    enabled: false,
    revision: 0,
    updatedAt: "",
    approvedRevision: null,
  };
}
function template(
  name: string,
  description: string,
  kinds: [Kind, Record<string, string>][],
) {
  const nodes = kinds.map(([kind, config], i) =>
    block(kind, { x: i * 270, y: 40 }, config),
  );
  const flow = draft(name, description, nodes);
  flow.edges = nodes
    .slice(1)
    .map((node, i) => ({
      id: crypto.randomUUID(),
      source: nodes[i].id,
      target: node.id,
      port: "next",
    }));
  return flow;
}
export const templates = [
  {
    name: "Organizar Downloads",
    description: "Separe seus arquivos por extensão diariamente às 18h.",
    icon: FolderOpen,
    tone: "purple",
    kinds: ["schedule", "organize"] as Kind[],
    build: () =>
      template(
        "Organizar Downloads",
        "Separe seus arquivos por extensão diariamente às 18h.",
        [
          ["schedule", {}],
          ["organize", {}],
        ],
      ),
  },
  {
    name: "Backup de arquivos",
    description: "Copie arquivos importantes ao executar o fluxo.",
    icon: HardDrive,
    tone: "blue",
    kinds: ["manual", "backup"] as Kind[],
    build: () =>
      template(
        "Backup de arquivos",
        "Copie arquivos importantes ao executar o fluxo.",
        [
          ["manual", {}],
          ["backup", {}],
        ],
      ),
  },
  {
    name: "Lembrete diário",
    description: "Receba uma notificação em um horário escolhido.",
    icon: Bell,
    tone: "amber",
    kinds: ["schedule", "notify"] as Kind[],
    build: () =>
      template(
        "Lembrete diário",
        "Receba uma notificação em um horário escolhido.",
        [
          ["schedule", { time: "09:00" }],
          [
            "notify",
            {
              title: "Lembrete diário",
              message: "Hora de revisar suas tarefas de hoje.",
            },
          ],
        ],
      ),
  },
];
export const statusLabel: Record<Status, string> = {
  running: "Em execução",
  success: "Concluída",
  error: "Com erro",
  cancelled: "Interrompida",
  interrupted: "Encerrada",
};
export function localDate(value: string) {
  return value
    ? new Intl.DateTimeFormat("pt-BR", {
        dateStyle: "short",
        timeStyle: "short",
      }).format(new Date(value))
    : "—";
}
export function runTime(run: Run) {
  if (!run.finishedAt) return "Em andamento";
  const seconds = Math.max(
    0,
    Math.round((Date.parse(run.finishedAt) - Date.parse(run.startedAt)) / 1000),
  );
  return seconds < 60
    ? `${seconds} s`
    : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}
