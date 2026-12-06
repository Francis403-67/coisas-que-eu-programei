import { invoke } from "@tauri-apps/api/core";
import { open, save } from "@tauri-apps/plugin-dialog";
import type { Flow, Overview, Run, Settings, Step } from "./model";

const jsonFilter = [{ name: "Automação do AutoFlow", extensions: ["json"] }];
export const api = {
  overview: () => invoke<Overview>("overview"),
  settings: () => invoke<Settings>("read_settings"),
  saveSettings: (settings: Settings) =>
    invoke<Settings>("save_settings", { settings }),
  save: (flow: Flow) => invoke<Flow>("save_flow", { flow }),
  enable: (id: string, enabled: boolean, approve = false) =>
    invoke<Flow>("enable_flow", { id, enabled, approve }),
  remove: (id: string) => invoke<void>("delete_flow", { id }),
  cancel: (id: string) => invoke<void>("cancel_run", { id }),
  run: (id: string, simulation: boolean, approve = false, trigger?: string) =>
    invoke<string>("run_flow", { id, simulation, approve, trigger }),
  runs: (before?: string) => invoke<Run[]>("list_runs", { before }),
  steps: (id: string) => invoke<Step[]>("list_steps", { id }),
  models: (settings: Settings) =>
    invoke<string[]>("ollama_models", { settings }),
  proposal: (instruction: string) =>
    invoke<Flow>("propose_flow", { instruction }),
  pick: (directory: boolean) =>
    open({
      directory,
      multiple: false,
      title: directory ? "Selecionar pasta" : "Selecionar arquivo",
    }),
  async import() {
    const path = await open({
      multiple: false,
      filters: jsonFilter,
      title: "Importar automação",
    });
    if (path) return invoke<Flow>("import_flow", { path });
  },
  async export(flow: Flow) {
    const name =
      flow.name.replace(/[^\p{L}\p{N}-]+/gu, "-").replace(/^-|-$/g, "") ||
      "automacao";
    const path = await save({
      defaultPath: `${name}.json`,
      filters: jsonFilter,
      title: "Exportar automação",
    });
    if (!path) return false;
    await invoke("export_flow", { id: flow.id, path });
    return true;
  },
};
export const errorText = (error: unknown) =>
  typeof error === "string"
    ? error
    : error instanceof Error
      ? error.message
      : "O AutoFlow encontrou um erro.";
