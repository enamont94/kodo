"use client";
import { useRef, useEffect } from "react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { labels } from "./types";
export default function Console({ events }: { events: [number, string][] }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const term = new Terminal({
      disableStdin: true,
      cursorInactiveStyle: "none",
      fontSize: 12,
      lineHeight: 1.5,
      theme: { background: "#101010", foreground: "#dfdfdf" },
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(host.current!);
    fit.fit();
    const obs = new ResizeObserver(() => fit.fit());
    obs.observe(host.current!);
    for (const [time, msg] of events)
      term.writeln(
        "\x1b[38;5;208m" +
          new Date(time * 1000).toLocaleTimeString("fr-FR") +
          "\x1b[0m  " +
          (labels[msg] || msg).replace(/[\x00-\x1f\x7f-\x9f]/g, " "),
      );
    return () => {
      obs.disconnect();
      term.dispose();
    };
  }, [events]);
  return <div className="terminal" ref={host} />;
}
