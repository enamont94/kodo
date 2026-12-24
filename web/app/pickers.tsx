"use client";
import { useState } from "react";
import {
  Check,
  FolderGit2,
  GitBranch,
  LoaderCircle,
  Plus,
  Search,
} from "lucide-react";
import { Button } from "./button";
import { short } from "./format";
import { Sheet } from "./sheet";
import type { Studio } from "./types";

function Options({
  items,
  value,
  search,
  pick,
  icon: Icon,
  render,
}: {
  items: string[];
  value: string;
  search: string;
  pick: (v: string) => void;
  icon: typeof Check;
  render?: (v: string) => React.ReactNode;
}) {
  const [query, setQuery] = useState("");
  const found = items.filter((k) =>
    k.toLowerCase().includes(query.trim().toLowerCase()),
  );
  return (
    <>
      {items.length > 6 && (
        <label className="search">
          <Search />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) =>
              e.key === "Enter" && found.length === 1 && pick(found[0])
            }
            placeholder={search}
            aria-label={search}
          />
        </label>
      )}
      <ul className="options">
        {found.map((k) => (
          <li key={k}>
            <button
              type="button"
              aria-current={k === value ? "true" : undefined}
              onClick={() => pick(k)}
            >
              <Icon />
              <span>{render ? render(k) : k}</span>
              {k === value && <Check className="picked" />}
            </button>
          </li>
        ))}
        {!found.length && <li className="empty">Aucun résultat.</li>}
      </ul>
    </>
  );
}
export function RepoSheet({
  data,
  repo,
  pick,
  close,
}: {
  data?: Studio;
  repo: string;
  pick: (repo: string) => void;
  close: () => void;
}) {
  const repos = Object.keys(data?.projects || {}).sort((a, b) =>
    short(a).localeCompare(short(b), "fr", { sensitivity: "base" }),
  );
  return (
    <Sheet close={close} title="Choisir un dépôt" size="tall">
      <Options
        items={repos}
        value={repo}
        search="Rechercher un dépôt"
        pick={pick}
        icon={FolderGit2}
        render={(k) => (
          <>
            {short(k)}
            <small>{k.split("/").slice(0, -1).join("/")}</small>
          </>
        )}
      />
      {data?.github_app && (
        <a
          className="btn btnOutline"
          href={data.github_app}
          target="_blank"
          rel="noreferrer noopener"
        >
          <Plus /> Ajouter un dépôt GitHub
        </a>
      )}
    </Sheet>
  );
}
export function BranchSheet({
  repo,
  branch,
  branches,
  error,
  retry,
  pick,
  close,
}: {
  repo: string;
  branch: string;
  branches?: string[];
  error?: string;
  retry: () => void;
  pick: (branch: string) => void;
  close: () => void;
}) {
  return (
    <Sheet
      close={close}
      title="Choisir une branche"
      description={repo}
      size="tall"
    >
      {error ? (
        <div className="notice bad" role="alert">
          <div>
            <p>{error}</p>
            <Button variant="outline" onClick={retry}>
              Réessayer
            </Button>
          </div>
        </div>
      ) : branches ? (
        <Options
          items={branches}
          value={branch}
          search="Rechercher une branche"
          pick={pick}
          icon={GitBranch}
        />
      ) : (
        <p className="loading" role="status">
          <LoaderCircle className="spin" /> Lecture des branches sur GitHub…
        </p>
      )}
    </Sheet>
  );
}
