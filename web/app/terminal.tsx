"use client";
import { useEffect, useRef } from "react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { plain } from "./format";
import { labels, type Job } from "./types";

type Entry = { key: string; at: number; text: string };
const dim = (s: string) => "\x1b[38;5;245m" + s + "\x1b[0m";
const orange = (s: string) => "\x1b[38;5;208m" + s + "\x1b[0m";
/** Events of the mission, plus commands really run and their output. */
function entries(job: Job): Entry[] {
  const seen = new Map<string, number>();
  const events = (job.events || []).map(([at, msg]) => {
    const base = at + "|" + msg;
    const n = seen.get(base) || 0;
    seen.set(base, n + 1);
    return {
      key: base + "|" + n,
      at: at * 1000,
      text:
        dim(new Date(at * 1000).toLocaleTimeString("fr-FR")) +
        "  " +
        plain(labels[msg] || msg).replace(/\n/g, "\r\n          "),
    };
  });
  const commands = (job.steps || [])
    .filter(
      (s) =>
        ["command", "test"].includes(s.kind) &&
        ["completed", "failed"].includes(s.status) &&
        (s.input || s.output),
    )
    .map((s) => ({
      key: s.id + "|" + s.status + "|" + s.at,
      at: s.at || s.start,
      text: [
        orange("$ ") + plain(s.input || s.label).replace(/\n/g, "\r\n  "),
        ...(s.output ? [plain(s.output).replace(/\n/g, "\r\n")] : []),
        ...(s.error
          ? [
              "\x1b[38;5;203m" +
                plain(s.error).replace(/\n/g, "\r\n") +
                "\x1b[0m",
            ]
          : []),
      ].join("\r\n"),
    }));
  return [...events, ...commands].sort((a, b) => a.at - b.at);
}
export default function Console({ job }: { job: Job }) {
  const host = useRef<HTMLDivElement>(null);
  const term = useRef<Terminal>(undefined);
  const written = useRef(new Set<string>());
  useEffect(() => {
    const t = new Terminal({
      disableStdin: true,
      cursorInactiveStyle: "none",
      fontSize: 12,
      lineHeight: 1.45,
      scrollback: 5000,
      theme: { background: "#141413", foreground: "#dededa" },
    });
    const fit = new FitAddon();
    t.loadAddon(fit);
    t.open(host.current!);
    fit.fit();
    const observer = new ResizeObserver(() => fit.fit());
    observer.observe(host.current!);
    term.current = t;
    written.current = new Set();
    return () => {
      observer.disconnect();
      t.dispose();
    };
  }, []);
  useEffect(() => {
    // The terminal is kept: only what was not shown yet is appended.
    for (const e of entries(job))
      if (!written.current.has(e.key)) {
        written.current.add(e.key);
        term.current?.writeln(e.text);
      }
  }, [job]);
  return (
    <div
      className="terminal"
      ref={host}
      role="region"
      aria-label="Journal d’exécution"
    />
  );
}
