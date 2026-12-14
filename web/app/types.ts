export type Step = {
  id: string;
  label: string;
  status: string;
  kind: string;
  start: number;
  at: number;
  duration?: number;
  source?: string;
  proof?: string;
  error?: string;
  depends: string[];
};
export type Summary = {
  id: string;
  repo: string;
  branch: string;
  prompt: string;
  state: string;
};
export type Job = Summary & {
  model: string;
  thread?: { prompt: string; answer: string; sha?: string }[];
  steps: Step[];
  events: [number, string][];
  preview?: string;
  answer?: string;
  diff?: string;
  attempt?: number;
  tokens?: number;
  direct?: boolean;
  provider?: string;
  workflow?: string;
  worker_error?: string;
  inspection?: string;
  can_inspect?: boolean;
  url?: string;
  sha?: string;
  deployment?: string;
  head?: string;
  rollback?: string;
};
export type Connection = {
  name: string;
  url: string;
  type: string;
  tools: Record<string, { fields: string[] }>;
};
export type Project = {
  models: string[];
  branches: string[];
  merge: boolean;
  auto: boolean;
  context: Record<string, unknown>;
  connections: Connection[];
};
export type Studio = {
  projects: Record<string, Project>;
  demo: boolean;
  semantic: boolean;
  history: Summary[];
  remaining: number | null;
  push: string;
  subscribed: boolean;
  free: boolean;
  github_app?: string;
};
export const labels: Record<string, string> = {
  analyzing: "Analyse directe en cours",
  draft: "Brouillon sans tests",
  queued: "En attente",
  running: "En cours",
  review: "À approuver",
  approved: "Approuvée",
  publishing: "Publication",
  pr_open: "PR ouverte",
  pushed: "Branche locale publiée",
  failed: "Échec",
  stopped: "Arrêtée",
  paused: "En pause",
  pausing: "Pause demandée",
  resuming: "Reprise",
  interrupted: "Interrompue",
  answered: "Réponse disponible",
  merged: "Fusionnée",
  merging: "Fusion",
  merge_requested: "Fusion demandée",
  waiting: "À approuver",
  pending: "En attente",
  completed: "Terminé",
  retrying: "Nouvel essai",
  cancelled: "Annulé",
};
export const active = (state: string) =>
  [
    "analyzing",
    "queued",
    "running",
    "approved",
    "publishing",
    "merge_requested",
    "merging",
    "resuming",
    "pausing",
  ].includes(state);
export type Check = {
  id: string;
  label: string;
  ok: boolean;
  detail: string;
  where: string;
  required: boolean;
};
export type Status = {
  service: string;
  demo: boolean;
  environment: string;
  ready: boolean;
  auth: { url: string; anon_key: string } | null;
  checks: Check[];
};
