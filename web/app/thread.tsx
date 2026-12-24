"use client";
import { Fragment } from "react";
import {
  ArrowUpRight,
  CircleAlert,
  CloudCog,
  GitCommitHorizontal,
  GitPullRequest,
  Hourglass,
  LoaderCircle,
} from "lucide-react";
import { Activity, Plan } from "./activity";
import { Answer } from "./answer";
import { actionsFor } from "./actions";
import { Button } from "./button";
import { FilesCard, TestBadge } from "./changes";
import { duration, moment, plain, plural } from "./format";
import { Mark } from "./mark";
import { useNow } from "./use-screen";
import {
  active,
  autoResumes,
  labels,
  phases,
  tone,
  type Job,
  type Project,
} from "./types";

function Phase({ job, now, lost }: { job: Job; now: number; lost: boolean }) {
  const start = job.steps?.[0]?.start;
  const text =
    job.state === "running" && job.phase
      ? phases[job.phase] || labels.running
      : labels[job.state] || job.state;
  return (
    <div className="phase">
      <p role="status">
        <LoaderCircle className="spin" aria-hidden="true" />
        <strong>{text}</strong>
        {start && <small>{duration(Math.max(0, now - start))}</small>}
      </p>
      <p className="hint">
        {lost
          ? "Connexion perdue : reconnexion automatique. La mission continue sur le serveur."
          : "Vous pouvez fermer Kodo : la mission continue sur le serveur."}
      </p>
    </div>
  );
}
function Paused({ job }: { job: Job }) {
  const automatic = autoResumes(job);
  return (
    <div className="notice wait" role="status">
      <Hourglass aria-hidden="true" />
      <div>
        <strong>
          {!automatic
            ? "Mission en pause"
            : job.wait_reason === "service"
              ? "Service momentanément indisponible"
              : "Quota Gemini gratuit épuisé"}
        </strong>
        <p>
          {automatic
            ? "Rien n’est perdu. Reprise automatique" +
              (job.resume_at ? " " + moment(job.resume_at) : "") +
              ", même si Kodo est fermé."
            : "Reprenez-la quand vous voulez."}
        </p>
      </div>
    </div>
  );
}
const ciStates: Record<string, string> = {
  success: "Réussie",
  failure: "En échec",
  pending: "En cours",
  none: "Aucun contrôle",
  unknown: "Inconnue",
};
const prStates: Record<string, string> = {
  open: "Ouverte",
  closed: "Fermée",
  merged: "Fusionnée",
  draft: "Brouillon",
};
function PullRequest({ job, demo }: { job: Job; demo?: boolean }) {
  if (!job.url && !job.head) return null;
  if (
    !job.url &&
    !["pushed", "merged", "pr_open", "closed"].includes(job.state)
  )
    return null;
  const pr = job.pr_status;
  const number = job.pr || job.url?.match(/\/pull\/(\d+)/)?.[1];
  const facts: [string, string][] = [];
  if (pr?.checks) facts.push(["CI", ciStates[pr.checks] || pr.checks]);
  if (pr?.mergeable != null)
    facts.push([
      "Fusion",
      typeof pr.mergeable === "string"
        ? pr.mergeable
        : pr.mergeable
          ? "Possible"
          : "Bloquée",
    ]);
  if (pr?.deployment) facts.push(["Déploiement", pr.deployment]);
  return (
    <section
      className="card prCard"
      aria-label={job.url ? "Pull request" : "Branche"}
    >
      <div className="prHead">
        {job.url ? <GitPullRequest /> : <GitCommitHorizontal />}
        <div>
          <strong>
            {job.url
              ? "Pull request" + (number ? " #" + number : "")
              : demo
                ? "Branche locale"
                : "Branche publiée"}
          </strong>
          <small className="mono">
            {job.head?.replace(/^(kodo\/[0-9a-f]{8})[0-9a-f]{24}$/, "$1")} →{" "}
            {job.branch}
            {(job.merged_sha || job.sha) &&
              " · " + (job.merged_sha || job.sha)!.slice(0, 8)}
          </small>
        </div>
        <span className={"chip " + tone(job.state)}>
          {(pr?.state && (prStates[pr.state.toLowerCase()] || pr.state)) ||
            labels[job.state] ||
            job.state}
        </span>
      </div>
      {facts.length > 0 && (
        <dl>
          {facts.map(([k, v]) => (
            <Fragment key={k}>
              <dt>{k}</dt>
              <dd>
                {/^https:\/\//.test(v) ? (
                  <a href={v} target="_blank" rel="noreferrer noopener">
                    {v.replace("https://", "")}
                  </a>
                ) : (
                  v
                )}
              </dd>
            </Fragment>
          ))}
        </dl>
      )}
      {pr?.detail && <p className="hint">{pr.detail}</p>}
      {job.url && (
        <a
          className="btn btnOutline"
          href={job.url}
          target="_blank"
          rel="noreferrer noopener"
        >
          Voir sur GitHub <ArrowUpRight />
        </a>
      )}
    </section>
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
function Sender({ job }: { job?: Job }) {
  return (
    <div className="sender">
      <Mark size={22} live={!!job && active(job.state)} />
      Kodo
      {job && !active(job.state) && job.state !== "answered" && (
        <span className={"chip " + tone(job.state)}>
          {labels[job.state] || job.state}
        </span>
      )}
    </div>
  );
}
export function Thread({
  job,
  project,
  demo,
  lost,
  pending,
  act,
  showDiff,
}: {
  job: Job;
  project?: Project;
  demo?: boolean;
  lost: boolean;
  pending: string;
  act: (action: string) => void;
  showDiff: (path?: string) => void;
}) {
  const live = active(job.state);
  const now = useNow(live);
  const failed = ["failed", "interrupted"].includes(job.state);
  const changed = !!(job.diff || job.files?.length);
  const usage = [
    job.provider,
    job.attempt && job.attempt > 1 ? "essai " + job.attempt : "",
    job.calls ? plural(job.calls, "appel") : "",
    job.tokens ? job.tokens.toLocaleString("fr-FR") + " tokens" : "",
  ].filter(Boolean);
  return (
    <div className="thread">
      {job.thread?.map((t, n) => (
        <Fragment key={n}>
          <Bubble>{t.prompt}</Bubble>
          <div className="reply">
            <Sender />
            {t.answer && <Answer value={labels[t.answer] || t.answer} />}
          </div>
        </Fragment>
      ))}
      <Bubble current>{job.prompt}</Bubble>
      <div className="reply" aria-busy={live}>
        <Sender job={job} />
        {live && <Phase job={job} now={now} lost={lost} />}
        {job.state === "paused" && <Paused job={job} />}
        {(live || job.state === "paused") && <Plan plan={job.plan} />}
        <Activity job={job} live={live || job.state === "paused"} now={now} />
        {!failed && job.error && (
          <div className="notice bad" role="alert">
            <CircleAlert aria-hidden="true" />
            <div>
              <strong>
                {job.state === "review"
                  ? "La publication a été refusée"
                  : "Le serveur signale une erreur"}
              </strong>
              <p>{plain(job.error)}</p>
            </div>
          </div>
        )}
        {failed && (
          <div className="notice bad" role="alert">
            <CircleAlert aria-hidden="true" />
            <div>
              <strong>La mission n’a pas abouti</strong>
              <p>
                {plain(
                  job.error ||
                    job.answer ||
                    "Le serveur n’a pas donné de détail.",
                )}
              </p>
            </div>
          </div>
        )}
        {job.answer && !(failed && !job.error) && (
          <div className={live ? "streaming" : ""}>
            <Answer value={job.answer} />
            {live && <span className="caret" aria-hidden="true" />}
          </div>
        )}
        {job.state === "stopped" && !job.answer && (
          <p className="hint">Mission arrêtée. Aucune publication effectuée.</p>
        )}
        <FilesCard job={job} open={showDiff} />
        {!live && job.tests && (changed || job.tests.status !== "not_run") && (
          <TestBadge tests={job.tests} />
        )}
        <PullRequest job={job} demo={demo} />
        <div className="actions">
          {actionsFor(job, project).map((a) => (
            <Button
              key={a.id}
              variant={a.variant}
              disabled={!!pending}
              onClick={() => act(a.id)}
            >
              {pending === a.id && <LoaderCircle className="spin" />}
              {a.label}
            </Button>
          ))}
          {job.state === "review" && changed && (
            <Button variant="outline" onClick={() => showDiff()}>
              Voir le diff
            </Button>
          )}
          {job.workflow && (
            <a
              className="btn btnGhost"
              href={job.workflow}
              target="_blank"
              rel="noreferrer noopener"
            >
              <CloudCog /> GitHub Actions
            </a>
          )}
        </div>
        {!live && usage.length > 0 && (
          <p className="usage">{usage.join(" · ")}</p>
        )}
      </div>
    </div>
  );
}
