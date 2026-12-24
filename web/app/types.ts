export type Step = {
  id: string;
  kind: string;
  label: string;
  status: string;
  start: number;
  at: number;
  duration?: number;
  depends: string[];
  input?: string;
  output?: string;
  files?: string[];
  proof?: string;
  source?: string;
  error?: string;
  /** What the model wrote in this turn, before calling its tools. */
  text?: string;
  /** One edit, as a unified diff that may be cut. */
  patch?: string;
  additions?: number;
  deletions?: number;
  run_id?: string | number;
};
export type Summary = {
  id: string;
  repo: string;
  branch: string;
  prompt: string;
  state: string;
  updated?: number;
};
export type FileChange = {
  path: string;
  status: string;
  additions: number;
  deletions: number;
};
export type Tests = { status: string; detail?: string; edited?: boolean };
export type PrStatus = {
  state?: string;
  mergeable?: boolean | string | null;
  checks?: string | null;
  detail?: string;
  deployment?: string | null;
};
export type Job = Summary & {
  phase?: string;
  wait_reason?: string;
  conflict?: boolean;
  resume_at?: number;
  answer?: string;
  plan?: { text: string; done: boolean }[];
  diff?: string;
  files?: FileChange[];
  tests?: Tests;
  url?: string;
  pr?: number | string;
  sha?: string;
  head?: string;
  /** Commit the work started from. The target is always `branch`. */
  base?: string;
  provider?: string;
  tokens?: number;
  calls?: number;
  pr_status?: PrStatus | null;
  thread?: { prompt: string; answer?: string; sha?: string }[];
  events?: [number, string][];
  steps?: Step[];
  rollback?: string;
  workflow?: string;
  error?: string;
  preview?: string;
  parent?: string;
  attempt?: number;
  merged_sha?: string;
};
export type Connection = {
  name: string;
  url: string;
  type: string;
  tools: Record<string, { fields: string[] }>;
};
export type Project = {
  branches: string[];
  shared: boolean;
  can_run: boolean;
  merge: boolean;
  auto: boolean;
  connections: Connection[];
  context?: Record<string, unknown>;
  models?: string[];
};
export type Studio = {
  demo: boolean;
  push: string;
  subscribed: boolean;
  semantic: boolean;
  free: boolean;
  remaining: number | null;
  quota?: { used: number; limit: number } | null;
  runtime?: { mode: string; executes: boolean; detail: string };
  github_app?: string;
  projects: Record<string, Project>;
  history: Summary[];
};
export type Integration = {
  id: string;
  label: string;
  state: string;
  detail: string;
  checked: number;
};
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

/** Mission states, step statuses and a few server keys, in French. */
export const labels: Record<string, string> = {
  analyzing: "Analyse en cours",
  draft: "Brouillon sans tests",
  queued: "En file d’attente",
  running: "En cours",
  review: "À valider",
  approved: "Approuvée",
  publishing: "Publication en cours",
  pr_open: "PR ouverte",
  pushed: "Publiée en local",
  failed: "Échec",
  stopped: "Arrêtée",
  paused: "En pause",
  pausing: "Pause demandée",
  resuming: "Reprise en cours",
  interrupted: "Interrompue",
  answered: "Répondu",
  merged: "Fusionnée",
  merging: "Fusion en cours",
  merge_requested: "Fusion demandée",
  closed: "PR fermée",
  waiting: "En attente",
  pending: "En attente",
  completed: "Terminé",
  retrying: "Nouvel essai",
  cancelled: "Annulé",
};
export const phases: Record<string, string> = {
  planning: "Planification",
  running: "Écriture du code",
  testing: "Exécution des tests",
  fixing: "Correction après tests",
};
const running = new Set([
  "analyzing",
  "queued",
  "running",
  "approved",
  "publishing",
  "merge_requested",
  "merging",
  "resuming",
  "pausing",
]);
/** The server is working on the mission right now. */
export const active = (state = "") => running.has(state);
/** Paused by the server itself: it will restart without the user. */
export const autoResumes = (job?: Job) =>
  job?.state === "paused" &&
  (job.wait_reason === "quota" || job.wait_reason === "service");
export type Tone = "run" | "wait" | "ok" | "bad" | "off";
export function tone(state: string): Tone {
  if (active(state)) return "run";
  if (["review", "paused"].includes(state)) return "wait";
  if (["failed", "interrupted"].includes(state)) return "bad";
  if (["pr_open", "merged", "pushed", "answered"].includes(state)) return "ok";
  return "off";
}
