"use client";
import { useState } from "react";
import {
  BookOpen,
  Bot,
  Check,
  ChevronRight,
  Clock,
  Cloud,
  Database,
  FileCode2,
  FlaskConical,
  GitBranch,
  ListChecks,
  Minus,
  Pencil,
  Plug,
  Radio,
  RotateCw,
  Search,
  Server,
  ShieldCheck,
  Sparkles,
  SquareTerminal,
  Stamp,
  Wrench,
  X,
} from "lucide-react";
import { duration, plain, plural } from "./format";
import { labels, type Job, type Step } from "./types";

export const stepIcons: Record<string, typeof Check> = {
  model: Sparkles,
  agent: Bot,
  read: BookOpen,
  search: Search,
  edit: Pencil,
  file: FileCode2,
  command: SquareTerminal,
  test: FlaskConical,
  fix: Wrench,
  plan: ListChecks,
  git: GitBranch,
  repository: GitBranch,
  api: Radio,
  security: ShieldCheck,
  queue: Clock,
  worker: Server,
  database: Database,
  approval: Stamp,
  service: Plug,
  deployment: Cloud,
};
export const stepIcon = (kind: string) => stepIcons[kind] || Radio;
export const kinds: Record<string, string> = {
  model: "Modèle",
  agent: "Agent",
  read: "Lecture",
  search: "Recherche",
  edit: "Modification",
  file: "Fichier",
  command: "Commande",
  test: "Tests",
  fix: "Correction",
  plan: "Plan",
  git: "Git",
  repository: "Dépôt",
  api: "API",
  security: "Sécurité",
  queue: "File d’attente",
  worker: "Worker",
  database: "Base de données",
  approval: "Validation",
  status: "Statut",
  service: "Service",
  deployment: "Déploiement",
};
export const stepName = (s: Step) => labels[s.label] || plain(s.label);

export function StepState({ status }: { status: string }) {
  const Icon =
    status === "completed"
      ? Check
      : status === "failed"
        ? X
        : status === "retrying"
          ? RotateCw
          : status === "cancelled"
            ? Minus
            : null;
  return (
    <span className={"stepState " + status}>
      {Icon ? <Icon aria-hidden="true" /> : <i aria-hidden="true" />}
      <span className="sr">{labels[status] || status}</span>
    </span>
  );
}
function Block({ title, value }: { title: string; value?: string }) {
  if (!value) return null;
  return (
    <div className="stepBlock">
      <small>{title}</small>
      <pre tabIndex={0}>{plain(value)}</pre>
    </div>
  );
}
/** Every field the server sent for a step, and nothing else. */
export function StepDetail({ step, steps }: { step: Step; steps?: Step[] }) {
  const before = steps
    ? step.depends
        .map((d) => steps.find((s) => s.id === d))
        .filter((s) => s !== undefined)
    : [];
  return (
    <div className="stepDetail">
      {steps && (
        <dl>
          <dt>Statut</dt>
          <dd>{labels[step.status] || step.status}</dd>
          <dt>Type</dt>
          <dd>{kinds[step.kind] || step.kind}</dd>
          <dt>Début</dt>
          <dd>{new Date(step.start).toLocaleTimeString("fr-FR")}</dd>
          {step.duration != null && (
            <>
              <dt>Durée</dt>
              <dd>{duration(step.duration)}</dd>
            </>
          )}
          {before.length > 0 && (
            <>
              <dt>Après</dt>
              <dd>{before.map(stepName).join(", ")}</dd>
            </>
          )}
          {step.run_id && (
            <>
              <dt>Exécution</dt>
              <dd className="mono">{step.run_id}</dd>
            </>
          )}
        </dl>
      )}
      {step.error && <p className="notice bad">{plain(step.error)}</p>}
      <Block title="Entrée" value={step.input} />
      <Block title="Sortie" value={step.output} />
      {!!step.files?.length && (
        <div className="stepBlock">
          <small>Fichiers</small>
          <ul className="paths">
            {step.files.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
        </div>
      )}
      <Block title="Preuve" value={step.proof} />
      <Block title="Source" value={step.source} />
    </div>
  );
}
const hasDetail = (s: Step) =>
  !!(s.input || s.output || s.files?.length || s.proof || s.source || s.error);

function Row({ step, now }: { step: Step; now: number }) {
  const [open, toggle] = useState(false);
  const Icon = stepIcon(step.kind);
  const time =
    step.duration ??
    (step.status === "running" ? Math.max(0, now - step.start) : null);
  const expandable = hasDetail(step);
  return (
    <li className={"row " + step.status}>
      <button
        type="button"
        disabled={!expandable}
        aria-expanded={expandable ? open : undefined}
        onClick={() => toggle(!open)}
      >
        <Icon className="kind" aria-hidden="true" />
        <span className="rowLabel">{stepName(step)}</span>
        {time != null && <small>{duration(time)}</small>}
        <StepState status={step.status} />
        {expandable ? (
          <ChevronRight className="chevron" aria-hidden="true" />
        ) : (
          <span className="chevron" />
        )}
      </button>
      {open && <StepDetail step={step} />}
    </li>
  );
}
const VISIBLE = 6;
/** Work feed built from the steps recorded by the server. */
export function Activity({
  job,
  live,
  now,
}: {
  job: Job;
  live: boolean;
  now: number;
}) {
  const steps = job.steps || [];
  const [open, toggle] = useState(false);
  const [all, showAll] = useState(false);
  if (!steps.length) return null;
  const span =
    Math.max(...steps.map((s) => s.at || s.start)) -
    Math.min(...steps.map((s) => s.start));
  const failed = steps.filter((s) => s.status === "failed").length;
  const hidden = live && !all ? Math.max(0, steps.length - VISIBLE) : 0;
  const rows = (
    <ol className="feed" aria-label="Activité">
      {steps.slice(hidden).map((s) => (
        <Row key={s.id} step={s} now={now} />
      ))}
    </ol>
  );
  if (live)
    return (
      <div className="activity">
        {hidden > 0 && (
          <button type="button" className="fold" onClick={() => showAll(true)}>
            {plural(hidden, "étape")} avant
          </button>
        )}
        {rows}
      </div>
    );
  return (
    <div className="activity">
      <button
        type="button"
        className="fold"
        aria-expanded={open}
        onClick={() => toggle(!open)}
      >
        <ChevronRight className="chevron" aria-hidden="true" />
        Détail du travail · {plural(steps.length, "étape")}
        {span > 0 && " · " + duration(span)}
        {failed > 0 && " · " + failed + " en échec"}
      </button>
      {open && rows}
    </div>
  );
}
export function Plan({ plan }: { plan?: Job["plan"] }) {
  if (!plan?.length) return null;
  const done = plan.filter((p) => p.done).length;
  return (
    <section className="card plan" aria-label="Plan">
      <div className="planHead">
        <strong>Plan</strong>
        <small>
          {done}/{plan.length}
        </small>
      </div>
      {plan.map((p, n) => (
        <div className={"check" + (p.done ? " done" : "")} key={n}>
          <i aria-hidden="true">{p.done && <Check />}</i>
          <span>
            <span className="sr">{p.done ? "Fait : " : "À faire : "}</span>
            {p.text}
          </span>
        </div>
      ))}
    </section>
  );
}
