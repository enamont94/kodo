"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronRight,
  CircleCheck,
  CircleDashed,
  CircleX,
  GitCompare,
} from "lucide-react";
import { parseDiff, type DiffFile } from "./diff";
import { plural } from "./format";
import type { FileChange, Job, Tests } from "./types";

const letters: Record<string, [string, string]> = {
  added: ["A", "Ajouté"],
  modified: ["M", "Modifié"],
  deleted: ["D", "Supprimé"],
};
export function FileStatus({ status }: { status: string }) {
  const [letter, name] = letters[status] || letters.modified;
  return (
    <b className={"fileStatus " + status} title={name}>
      <span aria-hidden="true">{letter}</span>
      <span className="sr">{name}</span>
    </b>
  );
}
export function Counts({
  additions,
  deletions,
}: Omit<FileChange, "path" | "status">) {
  return (
    <span className="counts">
      <span className="add">+{additions}</span>
      <span className="del">−{deletions}</span>
    </span>
  );
}
export function PathName({ path }: { path: string }) {
  const cut = path.lastIndexOf("/") + 1;
  return (
    <span className="path" title={path}>
      {cut > 0 && <span className="dir">{path.slice(0, cut)}</span>}
      <span className="base">{path.slice(cut)}</span>
    </span>
  );
}
export function TestBadge({ tests }: { tests: Tests }) {
  const [Icon, text, kind] =
    tests.status === "passed"
      ? [
          CircleCheck,
          tests.edited ? "Tests réussis · tests modifiés" : "Tests réussis",
          "ok",
        ]
      : tests.status === "failed"
        ? [CircleX, "Échec des tests", "bad"]
        : [CircleDashed, "Tests non exécutés", "wait"];
  return (
    <div className="tests">
      <span className={"chip " + kind}>
        <Icon />
        {text}
      </span>
      {tests.detail && <p>{tests.detail}</p>}
    </div>
  );
}
/** Files as reported by the server, or read from the diff itself. */
export function useFiles(job: Job): FileChange[] {
  return useMemo(
    () => (job.files?.length ? job.files : parseDiff(job.diff)),
    [job.files, job.diff],
  );
}
export function FilesCard({
  job,
  open,
}: {
  job: Job;
  open: (path?: string) => void;
}) {
  const files = useFiles(job);
  const [all, showAll] = useState(false);
  if (!files.length) return null;
  const sum = (k: "additions" | "deletions") =>
    files.reduce((n, f) => n + f[k], 0);
  return (
    <section className="card filesCard" aria-label="Fichiers modifiés">
      <button type="button" className="cardHead" onClick={() => open()}>
        <GitCompare />
        <strong>
          {plural(files.length, "fichier")} modifié{files.length > 1 && "s"}
        </strong>
        <Counts additions={sum("additions")} deletions={sum("deletions")} />
        <ChevronRight />
      </button>
      <ul>
        {(all ? files : files.slice(0, 6)).map((f) => (
          <li key={f.path}>
            <button type="button" onClick={() => open(f.path)}>
              <FileStatus status={f.status} />
              <PathName path={f.path} />
              <Counts additions={f.additions} deletions={f.deletions} />
            </button>
          </li>
        ))}
      </ul>
      {files.length > 6 && !all && (
        <button type="button" className="more" onClick={() => showAll(true)}>
          Afficher les {files.length - 6} autres
        </button>
      )}
    </section>
  );
}

const LIMIT = 600;
function DiffSection({
  file,
  initial,
  focus,
}: {
  file: DiffFile;
  initial: boolean;
  focus: boolean;
}) {
  const [open, toggle] = useState(initial || focus);
  const [all, showAll] = useState(false);
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!focus) return;
    toggle(true);
    ref.current?.scrollIntoView({ block: "start" });
  }, [focus]);
  const lines = all ? file.lines : file.lines.slice(0, LIMIT);
  return (
    <section className="diffFile" ref={ref}>
      <h3>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => toggle(!open)}
        >
          <ChevronRight className="chevron" />
          <FileStatus status={file.status} />
          <PathName path={file.path} />
          <Counts additions={file.additions} deletions={file.deletions} />
        </button>
      </h3>
      {open && (
        <div
          className="diffScroll"
          tabIndex={0}
          role="group"
          aria-label={"Diff de " + file.path}
        >
          <div className="diffLines">
            {lines.map((l, n) => (
              <div key={n} className={"dl " + l.kind}>
                <span className="ln" data-n={l.before ?? ""} />
                <span className="ln" data-n={l.after ?? ""} />
                <code>{l.text || " "}</code>
              </div>
            ))}
            {!lines.length && <p className="hint">Aucun contenu textuel.</p>}
          </div>
          {file.lines.length > lines.length && (
            <button
              type="button"
              className="more"
              onClick={() => showAll(true)}
            >
              Afficher les {file.lines.length - lines.length} lignes restantes
            </button>
          )}
        </div>
      )}
    </section>
  );
}
export function DiffView({ diff, focus }: { diff?: string; focus?: string }) {
  const files = useMemo(() => parseDiff(diff), [diff]);
  if (!files.length)
    return diff?.trim() ? (
      <pre className="plainDiff">{diff}</pre>
    ) : (
      <p className="empty">Aucune modification pour l’instant.</p>
    );
  const total = files.reduce((n, f) => n + f.lines.length, 0);
  return (
    <div className="diff">
      {files.map((f, n) => (
        <DiffSection
          key={f.path + n}
          file={f}
          initial={total < 800 || (n === 0 && !focus)}
          focus={focus === f.path}
        />
      ))}
    </div>
  );
}
