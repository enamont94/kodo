import type { FileChange } from "./types";
export type DiffLine = {
  kind: "add" | "del" | "same" | "hunk" | "note";
  text: string;
  before?: number;
  after?: number;
};
export type DiffFile = FileChange & { lines: DiffLine[] };

const unquote = (p: string) => p.replace(/^"|"$/g, "").replace(/^[ab]\//, "");

/** Invisible characters can make code read differently from what it does. */
const reveal = (s: string) =>
  s.replace(
    /[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/g,
    (c) => `⟦U+${c.charCodeAt(0).toString(16).toUpperCase().padStart(4, "0")}⟧`,
  );

/** Parse a unified git diff. Counts and line numbers come from the hunks. */
export function parseDiff(diff = ""): DiffFile[] {
  const files: DiffFile[] = [];
  let file: DiffFile | undefined,
    before = 0,
    after = 0,
    body = false;
  for (const line of diff.split("\n")) {
    const raw = reveal(line);
    if (raw.startsWith("diff --git ")) {
      const path = raw.match(/ "?b\/(.+?)"?$/)?.[1] || raw.slice(11);
      file = {
        path,
        status: "modified",
        additions: 0,
        deletions: 0,
        lines: [],
      };
      files.push(file);
      body = false;
      continue;
    }
    const hunk = raw.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (hunk && file) {
      before = +hunk[1];
      after = +hunk[2];
      body = true;
      file.lines.push({ kind: "hunk", text: raw });
      continue;
    }
    if (!body) {
      // Some producers emit only ---/+++ headers.
      if (raw.startsWith("--- ")) {
        if (!file || file.lines.length) {
          file = {
            path: unquote(raw.slice(4)),
            status: "modified",
            additions: 0,
            deletions: 0,
            lines: [],
          };
          files.push(file);
        }
      } else if (!file) continue;
      else if (raw.startsWith("+++ ") && !raw.endsWith("/dev/null"))
        file.path = unquote(raw.slice(4).trim());
      else if (raw.startsWith("new file")) file.status = "added";
      else if (raw.startsWith("deleted file")) file.status = "deleted";
      else if (/^(rename|Binary|GIT binary)/.test(raw))
        file.lines.push({ kind: "note", text: raw });
      continue;
    }
    if (!file) continue;
    if (raw.startsWith("+")) {
      file.additions++;
      file.lines.push({ kind: "add", text: raw, after: after++ });
    } else if (raw.startsWith("-")) {
      file.deletions++;
      file.lines.push({ kind: "del", text: raw, before: before++ });
    } else if (raw.startsWith("\\"))
      file.lines.push({ kind: "note", text: raw });
    else if (raw.startsWith(" "))
      file.lines.push({
        kind: "same",
        text: raw,
        before: before++,
        after: after++,
      });
    else if (raw) body = false;
  }
  return files;
}
