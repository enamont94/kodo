"use client";
import dynamic from "next/dynamic";
import { useRef } from "react";
import {
  FolderTree,
  GitCompare,
  Monitor,
  Network,
  SquareTerminal,
  X,
} from "lucide-react";
import type { Api } from "./api";
import { IconButton } from "./button";
import { DiffView } from "./changes";
import { Files } from "./files";
import type { Job } from "./types";
const Graph = dynamic(() => import("./graph"), { ssr: false });
const Console = dynamic(() => import("./terminal"), { ssr: false });

const tabs = [
  ["diff", "Diff", GitCompare],
  ["files", "Fichiers", FolderTree],
  ["graph", "Graphe", Network],
  ["terminal", "Terminal", SquareTerminal],
  ["preview", "Aperçu", Monitor],
] as const;
export type Tab = (typeof tabs)[number][0];

export function Inspector({
  api,
  job,
  repo,
  branch,
  tab,
  setTab,
  focus,
  light,
  desktop,
  semantic,
  close,
}: {
  api: Api;
  job?: Job;
  repo: string;
  branch: string;
  tab: Tab;
  setTab: (t: Tab) => void;
  focus?: string;
  light: boolean;
  desktop: boolean;
  semantic: boolean;
  close: () => void;
}) {
  const list = useRef<HTMLDivElement>(null);
  // Without a mission, only the explorer has something real to show.
  const shown = tabs.filter(([id]) =>
    job ? id !== "preview" || !!job.preview : id === "files",
  );
  const chosen = shown.some(([id]) => id === tab) ? tab : shown[0][0];
  function arrows(e: React.KeyboardEvent) {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const at = shown.findIndex(([id]) => id === chosen);
    const next = (at + step + shown.length) % shown.length;
    setTab(shown[next][0]);
    list.current?.querySelectorAll("button")[next]?.focus();
  }
  return (
    <>
      <div className="inspectorHead">
        <div
          className="tabs"
          role="tablist"
          aria-label="Détails de la mission"
          ref={list}
          onKeyDown={arrows}
        >
          {shown.map(([id, name, Icon]) => (
            <button
              type="button"
              role="tab"
              key={id}
              id={"tab-" + id}
              aria-selected={chosen === id}
              aria-controls="panel"
              tabIndex={chosen === id ? 0 : -1}
              onClick={() => setTab(id)}
            >
              <Icon />
              {name}
            </button>
          ))}
        </div>
        <IconButton label="Fermer le panneau" onClick={close}>
          <X />
        </IconButton>
      </div>
      <div
        className="panel"
        role="tabpanel"
        id="panel"
        aria-labelledby={"tab-" + chosen}
      >
        {chosen === "diff" && job && <DiffView diff={job.diff} focus={focus} />}
        {chosen === "files" && (
          <Files
            key={(job?.id || "") + repo + branch}
            {...{ api, repo, branch, job, light, desktop, semantic }}
          />
        )}
        {chosen === "graph" && job && (
          <Graph key={job.id} steps={job.steps || []} light={light} />
        )}
        {chosen === "terminal" && job && <Console key={job.id} job={job} />}
        {chosen === "preview" && job?.preview && (
          <iframe
            title="Aperçu"
            sandbox=""
            srcDoc={
              "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; form-action 'none'\">" +
              job.preview
            }
          />
        )}
      </div>
    </>
  );
}
