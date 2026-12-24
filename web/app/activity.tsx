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
  MessageSquare,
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
import { Answer } from "./answer";
import { Counts, PathName } from "./changes";
import { parseDiff } from "./diff";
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
  message: MessageSquare,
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
  message: "Message",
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
/** "4 lectures · 2 recherches", in the order things happened. */
function summary(steps: Step[]) {
  const names: Record<string, string> = {
    read: "lecture",
    search: "recherche",
    command: "commande",
    test: "test",
    edit: "modification",
  };
  const count = new Map<string, number>();
  for (const s of steps) {
    const name = names[s.kind] || "étape";
    count.set(name, (count.get(name) || 0) + 1);
  }
  return [...count].map(([name, n]) => plural(n, name)).join(" · ");
}
const VISIBLE = 4;
/** Consecutive tool calls: the current ones are listed, past ones are folded. */
function Group({
  steps,
  live,
  now,
}: {
  steps: Step[];
  live: boolean;
  now: number;
}) {
  const [open, toggle] = useState(false);
  const failed = steps.filter((s) => s.status === "failed").length;
  const shown = open ? steps : live ? steps.slice(-VISIBLE) : [];
  const hidden = steps.length - shown.length;
  const single = !live && steps.length === 1;
  return (
    <div className="activity">
      {!single && (open || hidden > 0) && (
        <button
          type="button"
          className="fold"
          aria-expanded={open}
          onClick={() => toggle(!open)}
        >
          <ChevronRight className="chevron" aria-hidden="true" />
          <span>
            {summary(open ? steps : steps.slice(0, hidden))}
            {!live && failed > 0 && " · " + failed + " en échec"}
          </span>
        </button>
      )}
      {(single || shown.length > 0) && (
        <ol className="feed" aria-label="Activité">
          {(single ? steps : shown).map((s) => (
            <Row key={s.id} step={s} now={now} />
          ))}
        </ol>
      )}
    </div>
  );
}
const PREVIEW = 8;
/** An edit is shown where it happened, like in a review. */
function Edit({ step }: { step: Step }) {
  const [open, toggle] = useState(false);
  const file = parseDiff(step.patch)[0];
  const lines = file?.lines.filter((l, n) => l.kind !== "hunk" || n > 0) || [];
  const rest = lines.length - PREVIEW;
  return (
    <section className="card editCard" aria-label={stepName(step)}>
      <div className="editHead">
        <Pencil aria-hidden="true" />
        <PathName path={step.files?.[0] || file?.path || ""} />
        <Counts
          additions={step.additions || 0}
          deletions={step.deletions || 0}
        />
      </div>
      {lines.length > 0 && (
        <div className="diffLines">
          {(open ? lines : lines.slice(0, PREVIEW)).map((l, n) => (
            <div key={n} className={"dl " + l.kind}>
              <code>{l.text || " "}</code>
            </div>
          ))}
        </div>
      )}
      {rest > 0 && (
        <button
          type="button"
          className="more"
          aria-expanded={open}
          onClick={() => toggle(!open)}
        >
          {open ? "Réduire" : `Afficher ${plural(rest, "ligne")} de plus`}
        </button>
      )}
    </section>
  );
}
type Item =
  | { kind: "tools"; id: string; steps: Step[] }
  | { kind: "say" | "edit" | "user"; id: string; step: Step };

/** The steps recorded by the server, told as a conversation. */
export function transcript(job: Job): Item[] {
  const items: Item[] = [];
  const answer = (job.answer || "").trim();
  for (const step of job.steps || []) {
    if (step.kind === "message") {
      items.push({ kind: "user", id: step.id, step });
      continue;
    }
    if (step.kind === "model") {
      const text = step.text?.trim();
      // The last turn is the answer itself, displayed below.
      if (text && !(answer && answer.startsWith(text.slice(0, 200))))
        items.push({ kind: "say", id: step.id, step });
      // A turn that went well has nothing else to say: the graph has the details.
      if (step.status === "completed") continue;
    }
    if (step.kind === "edit" && step.patch && step.status === "completed") {
      items.push({ kind: "edit", id: step.id, step });
      continue;
    }
    const last = items[items.length - 1];
    if (last?.kind === "tools") last.steps.push(step);
    else items.push({ kind: "tools", id: step.id, steps: [step] });
  }
  return items;
}
export function Activity({
  job,
  live,
  now,
}: {
  job: Job;
  live: boolean;
  now: number;
}) {
  const items = transcript(job);
  return items.map((item, n) =>
    item.kind === "tools" ? (
      <Group
        key={item.id}
        steps={item.steps}
        live={live && n === items.length - 1}
        now={now}
      />
    ) : item.kind === "edit" ? (
      <Edit key={item.id} step={item.step} />
    ) : item.kind === "say" ? (
      <Answer key={item.id} value={item.step.text || ""} />
    ) : (
      <div key={item.id} className="aside">
        <Bubble>{item.step.label}</Bubble>
        {item.step.status === "queued" && live && (
          <small>Lu à la prochaine étape</small>
        )}
        {(item.step.status === "cancelled" ||
          (item.step.status === "queued" && !live)) && <small>Non lu</small>}
      </div>
    ),
  );
}
export function Bubble({
  children,
  current,
}: {
  children: string;
  current?: boolean;
}) {
  const Tag = current ? "h2" : "div";
  return <Tag className="bubble">{children}</Tag>;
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
