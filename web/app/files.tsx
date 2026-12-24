"use client";
import dynamic from "next/dynamic";
import { Fragment, useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  ChevronRight,
  FileCode2,
  Folder,
  LoaderCircle,
  Search,
} from "lucide-react";
import { aborted, message, type Api } from "./api";
import { CopyButton } from "./answer";
import { Button, IconButton } from "./button";
import { FileStatus, PathName, useFiles } from "./changes";
import { short } from "./format";
import type { Job } from "./types";
const Code = dynamic(() => import("./code"), {
  ssr: false,
  loading: () => <Loading text="Ouverture de l’éditeur…" />,
});

function Loading({ text }: { text: string }) {
  return (
    <p className="loading" role="status">
      <LoaderCircle className="spin" /> {text}
    </p>
  );
}
type Node = { name: string; path: string; children?: Node[] };
export function tree(paths: string[]): Node[] {
  type Dir = { dirs: Map<string, Dir>; files: string[] };
  const root: Dir = { dirs: new Map(), files: [] };
  for (const path of paths) {
    let dir = root;
    const parts = path.split("/");
    for (const part of parts.slice(0, -1)) {
      if (!dir.dirs.has(part))
        dir.dirs.set(part, { dirs: new Map(), files: [] });
      dir = dir.dirs.get(part)!;
    }
    dir.files.push(path);
  }
  const walk = (dir: Dir, prefix: string): Node[] => [
    ...[...dir.dirs]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([name, child]) => {
        let label = name,
          path = prefix + name;
        // Chains of single folders are shown on one line, as on GitHub.
        while (!child.files.length && child.dirs.size === 1) {
          const [next, inner] = [...child.dirs][0];
          label += "/" + next;
          path += "/" + next;
          child = inner;
        }
        return { name: label, path, children: walk(child, path + "/") };
      }),
    ...dir.files
      .sort((a, b) => a.localeCompare(b))
      .map((path) => ({ name: path.slice(prefix.length), path })),
  ];
  return walk(root, "");
}
function Branch({
  nodes,
  depth,
  open,
  toggle,
  pick,
  status,
}: {
  nodes: Node[];
  depth: number;
  open: Set<string>;
  toggle: (path: string) => void;
  pick: (path: string) => void;
  status: Map<string, string>;
}) {
  return (
    <ul>
      {nodes.map((n) => {
        const expanded = open.has(n.path);
        return (
          <li key={n.path}>
            <button
              type="button"
              style={{ paddingLeft: 10 + Math.min(depth, 8) * 14 }}
              aria-expanded={n.children ? expanded : undefined}
              onClick={() => (n.children ? toggle(n.path) : pick(n.path))}
            >
              {n.children ? (
                <>
                  <ChevronRight className="chevron" />
                  <Folder />
                </>
              ) : (
                <FileCode2 />
              )}
              <span>{n.name}</span>
              {status.has(n.path) && (
                <FileStatus status={status.get(n.path)!} />
              )}
            </button>
            {n.children && expanded && (
              <Branch
                nodes={n.children}
                depth={depth + 1}
                {...{ open, toggle, pick, status }}
              />
            )}
          </li>
        );
      })}
    </ul>
  );
}
function Viewer({
  path,
  load,
  light,
  desktop,
  back,
}: {
  path: string;
  load: (path: string) => Promise<string>;
  light: boolean;
  desktop: boolean;
  back: () => void;
}) {
  const [content, setContent] = useState<string>();
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    load(path)
      .then((c) => current && setContent(c))
      .catch((e) => current && setError(message(e)));
    return () => {
      current = false;
    };
  }, [path, load]);
  const lines = content?.split("\n") || [];
  return (
    <div className="viewer">
      <div className="viewerHead">
        <IconButton label="Retour aux fichiers" onClick={back}>
          <ArrowLeft />
        </IconButton>
        <PathName path={path} />
        {content && <CopyButton value={content} />}
      </div>
      {error ? (
        <p className="empty" role="alert">
          {error}
        </p>
      ) : content === undefined ? (
        <Loading text="Lecture du fichier…" />
      ) : !content ? (
        <p className="empty">Ce fichier est vide ou n’est pas lisible.</p>
      ) : desktop ? (
        <Code value={content} path={path} light={light} />
      ) : (
        <div
          className="plainCode"
          tabIndex={0}
          role="group"
          aria-label={"Contenu de " + path}
        >
          <pre>
            {lines.slice(0, 4000).map((l, n) => (
              <Fragment key={n}>
                <span className="ln" data-n={n + 1} />
                <code>{l || " "}</code>
              </Fragment>
            ))}
          </pre>
          {lines.length > 4000 && (
            <p className="hint">Affichage limité aux 4 000 premières lignes.</p>
          )}
        </div>
      )}
    </div>
  );
}
/** Read-only explorer: files of the mission, or of any branch before one. */
export function Files({
  api,
  repo,
  branch,
  job,
  light,
  desktop,
  semantic,
}: {
  api: Api;
  repo: string;
  branch: string;
  job?: Job;
  light: boolean;
  desktop: boolean;
  semantic: boolean;
}) {
  const [source, setSource] = useState(job ? "mission" : "branch");
  const [query, setQuery] = useState("");
  const [meaning, setMeaning] = useState(false);
  const [paths, setPaths] = useState<string[]>();
  const [truncated, setTruncated] = useState(false);
  const [error, setError] = useState("");
  const [nonce, setNonce] = useState(0);
  const [path, setPath] = useState("");
  const [open, setOpen] = useState<Set<string>>(new Set());
  const mission = source === "mission" && !!job;
  const id = job?.id;
  const state = job?.state;
  const search = mission ? query.trim() : "";
  const target =
    "repo=" +
    encodeURIComponent(repo) +
    "&branch=" +
    encodeURIComponent(branch);

  useEffect(() => {
    if (!mission && (!repo || !branch)) return;
    const stop = new AbortController();
    const timer = setTimeout(
      async () => {
        setError("");
        try {
          const r = await api.get(
            mission
              ? `/jobs/${id}/files?q=${encodeURIComponent(search)}` +
                  (meaning ? "&semantic=true" : "")
              : "/repos/tree?" + target,
            stop.signal,
          );
          setPaths(r.files || []);
          setTruncated(!!r.truncated);
        } catch (e) {
          if (!aborted(e)) setError(message(e));
        }
      },
      search ? 250 : 0,
    );
    return () => {
      clearTimeout(timer);
      stop.abort();
    };
  }, [api, mission, id, state, search, meaning, repo, branch, target, nonce]);

  const changes = useFiles(job || ({ id: "", state: "" } as unknown as Job));
  const status = useMemo(
    () => new Map(mission ? changes.map((f) => [f.path, f.status]) : []),
    [changes, mission],
  );
  const nodes = useMemo(() => tree(paths || []), [paths]);
  const load = useMemo(
    () => async (p: string) =>
      (
        await api.get(
          mission
            ? `/jobs/${id}/files?path=${encodeURIComponent(p)}`
            : `/repos/file?${target}&path=${encodeURIComponent(p)}`,
        )
      ).content as string,
    [api, mission, id, target],
  );
  function change(next: string) {
    setSource(next);
    setPaths(undefined);
    setPath("");
  }
  if (path)
    return (
      <Viewer
        key={source + path}
        {...{ path, load, light, desktop }}
        back={() => setPath("")}
      />
    );
  const q = query.trim().toLowerCase();
  const found = q
    ? (paths || []).filter((p) => mission || p.toLowerCase().includes(q))
    : [];
  return (
    <div className="explorer">
      {job && (
        <div
          className="segmented"
          role="group"
          aria-label="Source des fichiers"
        >
          <button
            type="button"
            aria-pressed={mission}
            onClick={() => change("mission")}
          >
            Cette mission
          </button>
          <button
            type="button"
            aria-pressed={!mission}
            onClick={() => change("branch")}
          >
            {short(repo)} · {branch}
          </button>
        </div>
      )}
      <label className="search">
        <Search />
        <input
          type="search"
          placeholder={mission ? "Chercher dans le code" : "Filtrer par nom"}
          aria-label={mission ? "Chercher dans le code" : "Filtrer par nom"}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </label>
      {semantic && mission && (
        <label className="toggle">
          <input
            type="checkbox"
            checked={meaning}
            onChange={(e) => setMeaning(e.target.checked)}
          />
          Recherche par le sens
        </label>
      )}
      {error ? (
        <div className="notice bad" role="alert">
          <div>
            <p>{error}</p>
            <Button variant="outline" onClick={() => setNonce((n) => n + 1)}>
              Réessayer
            </Button>
          </div>
        </div>
      ) : !paths ? (
        <Loading text="Lecture des fichiers…" />
      ) : (
        <div className="tree">
          {q ? (
            <ul>
              {found.slice(0, 200).map((p) => (
                <li key={p}>
                  <button type="button" onClick={() => setPath(p)}>
                    <FileCode2 />
                    <PathName path={p} />
                    {status.has(p) && <FileStatus status={status.get(p)!} />}
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <Branch
              nodes={nodes}
              depth={0}
              open={open}
              toggle={(p) =>
                setOpen((old) => {
                  const next = new Set(old);
                  if (!next.delete(p)) next.add(p);
                  return next;
                })
              }
              pick={setPath}
              status={status}
            />
          )}
          {!(q ? found : paths).length && (
            <p className="empty">
              {q
                ? "Aucun fichier ne correspond."
                : mission
                  ? "Le serveur n’a pas encore enregistré de fichiers pour cette mission."
                  : "Cette branche ne contient aucun fichier."}
            </p>
          )}
          {(truncated || found.length > 200) && (
            <p className="hint">Liste partielle : précisez votre recherche.</p>
          )}
        </div>
      )}
    </div>
  );
}
