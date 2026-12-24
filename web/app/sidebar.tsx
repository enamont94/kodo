"use client";
import { useState } from "react";
import { PanelLeftClose, Search, Settings2, SquarePen, X } from "lucide-react";
import { IconButton } from "./button";
import { ago, plural, short } from "./format";
import { Mark } from "./mark";
import {
  active,
  labels,
  phases,
  tone,
  type Job,
  type Studio,
  type Summary,
} from "./types";

export function StateDot({ state }: { state: string }) {
  return <span className={"dot " + tone(state)} aria-hidden="true" />;
}
function groups(items: Summary[]): [string, Summary[]][] {
  const today = new Date().setHours(0, 0, 0, 0) / 1000;
  const of = (x: Summary) =>
    active(x.state) || x.state === "paused"
      ? "En cours"
      : x.state === "review"
        ? "À valider"
        : !x.updated
          ? "Récentes"
          : x.updated >= today
            ? "Aujourd’hui"
            : x.updated >= today - 6 * 86400
              ? "7 derniers jours"
              : "Plus anciennes";
  const found = items.map((x) => [of(x), x] as const);
  return [
    "En cours",
    "À valider",
    "Récentes",
    "Aujourd’hui",
    "7 derniers jours",
    "Plus anciennes",
  ]
    .map((name): [string, Summary[]] => [
      name,
      found.filter(([g]) => g === name).map(([, x]) => x),
    ])
    .filter(([, list]) => list.length);
}
/** Replace the listed state of the open mission with the live one. */
export function withLive(history: Summary[] = [], job?: Job): Summary[] {
  if (!job) return history;
  const found = history.some((x) => x.id === job.id);
  return found
    ? history.map((x) => (x.id === job.id ? { ...x, state: job.state } : x))
    : [{ ...job, updated: Date.now() / 1000 }, ...history];
}
export function MissionRow({
  mission,
  job,
  current,
  open,
}: {
  mission: Summary;
  job?: Job;
  current?: boolean;
  open: () => void;
}) {
  const phase =
    job?.id === mission.id && job.state === "running" && job.phase
      ? phases[job.phase]
      : "";
  return (
    <button
      type="button"
      className="mission"
      aria-current={current ? "page" : undefined}
      onClick={open}
    >
      <StateDot state={mission.state} />
      <span>
        <span className="missionTitle">{mission.prompt}</span>
        <small>
          {phase || labels[mission.state] || mission.state} ·{" "}
          {short(mission.repo)}
        </small>
      </span>
      <small>{ago(mission.updated)}</small>
    </button>
  );
}
export function Sidebar({
  data,
  job,
  id,
  user,
  open,
  settings,
  close,
  modal,
}: {
  data?: Studio;
  job?: Job;
  id: string;
  user: string;
  open: (id?: string) => void;
  settings: () => void;
  close: () => void;
  modal: boolean;
}) {
  const [filter, setFilter] = useState("");
  const all = withLive(data?.history, job);
  const list = all.filter((x) =>
    (x.prompt + " " + x.repo).toLowerCase().includes(filter.toLowerCase()),
  );
  const working = all.some((x) => active(x.state));
  return (
    <>
      <div className="brand">
        <Mark size={26} />
        <span>Kodo</span>
        <IconButton label="Masquer le panneau" onClick={close}>
          {modal ? <X /> : <PanelLeftClose />}
        </IconButton>
      </div>
      <button type="button" className="new" onClick={() => open()}>
        <SquarePen /> Nouvelle mission
      </button>
      {all.length > 5 && (
        <label className="search">
          <Search />
          <input
            type="search"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Rechercher"
            aria-label="Rechercher une mission"
          />
        </label>
      )}
      <nav className="missions" aria-label="Missions">
        {working && (
          <p className="hint">
            Les missions en cours continuent sur le serveur, même si Kodo est
            fermé.
          </p>
        )}
        {groups(list).map(([name, items]) => (
          <section key={name}>
            <h2>{name}</h2>
            {items.map((x) => (
              <MissionRow
                key={x.id}
                mission={x}
                job={job}
                current={x.id === id}
                open={() => open(x.id)}
              />
            ))}
          </section>
        ))}
        {data && !list.length && (
          <p className="empty">
            {filter
              ? "Aucune mission ne correspond."
              : "Vos missions apparaîtront ici."}
          </p>
        )}
      </nav>
      <div className="sideFoot">
        {data?.quota && (
          <Meter
            label="Gemini aujourd’hui"
            used={data.quota.used}
            limit={data.quota.limit}
          />
        )}
        {data?.remaining != null && (
          <small>
            {plural(data.remaining, "mission")} possible
            {data.remaining > 1 && "s"} cette heure
          </small>
        )}
        <button type="button" className="profile" onClick={settings}>
          <b aria-hidden="true">{user[0]?.toUpperCase() || "K"}</b>
          <span>
            <span>{user || "Espace local"}</span>
            <small>Paramètres</small>
          </span>
          <Settings2 />
        </button>
      </div>
    </>
  );
}
export function Meter({
  label,
  used,
  limit,
}: {
  label: string;
  used: number;
  limit: number;
}) {
  const full = used >= limit;
  return (
    <div className="meter">
      <div>
        <span>{label}</span>
        <span>
          {used.toLocaleString("fr-FR")} / {limit.toLocaleString("fr-FR")}
        </span>
      </div>
      <progress
        className={full ? "full" : ""}
        value={Math.min(used, limit)}
        max={Math.max(1, limit)}
        aria-label={label}
      />
    </div>
  );
}
