"use client";
import { useEffect, useRef, useState } from "react";
import { aborted, transient, type Api } from "./api";
import { active, autoResumes, type Job } from "./types";

const wait = (ms: number, signal: AbortSignal) =>
  new Promise<void>((done) => {
    const timer = setTimeout(done, ms);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      done();
    });
  });

/**
 * Follow a mission over SSE. The mission lives on the server: closing the app,
 * locking the phone or losing the network only stops the display, and the next
 * connection receives the complete current state.
 */
export function useJob(
  api: Api,
  id: string,
  {
    onJob,
    onSettled,
    onError,
  }: {
    onJob: (job: Job) => void;
    onSettled: () => void;
    onError: (e: unknown) => void;
  },
) {
  const [job, setJob] = useState<Job>();
  const [lost, setLost] = useState(false);
  const [nonce, setNonce] = useState(0);
  const handlers = useRef({ onJob, onSettled, onError });
  useEffect(() => {
    handlers.current = { onJob, onSettled, onError };
  });
  const reconnect = () => setNonce((n) => n + 1);

  useEffect(() => {
    // iOS freezes the connection in the background without closing it.
    const visible = () => document.visibilityState === "visible" && reconnect();
    window.addEventListener("online", reconnect);
    document.addEventListener("visibilitychange", visible);
    return () => {
      window.removeEventListener("online", reconnect);
      document.removeEventListener("visibilitychange", visible);
    };
  }, []);

  useEffect(() => {
    if (!id) return;
    const stop = new AbortController();
    async function connect() {
      let last: Job | undefined;
      const attempt = new AbortController();
      const cancel = () => attempt.abort();
      stop.signal.addEventListener("abort", cancel);
      let watchdog = setTimeout(cancel, 45000);
      try {
        const r = await api.request(
          "/jobs/" + id + "/events",
          undefined,
          attempt.signal,
        );
        const reader = r.body!.pipeThrough(new TextDecoderStream()).getReader();
        let buffer = "";
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          clearTimeout(watchdog);
          watchdog = setTimeout(cancel, 45000);
          const parts = (buffer + value).split("\n\n");
          buffer = parts.pop() || "";
          for (const part of parts) {
            if (!part.startsWith("data: ") || stop.signal.aborted) continue;
            last = JSON.parse(part.slice(6)) as Job;
            setLost(false);
            setJob(last);
            handlers.current.onJob(last);
          }
        }
        return last;
      } finally {
        clearTimeout(watchdog);
        stop.signal.removeEventListener("abort", cancel);
      }
    }
    async function follow() {
      let delay = 700;
      while (!stop.signal.aborted) {
        try {
          const last = await connect();
          if (last) {
            delay = 700;
            if (!active(last.state)) {
              handlers.current.onSettled();
              if (!autoResumes(last)) return;
              delay = 20000;
            }
          }
        } catch (e) {
          if (stop.signal.aborted) return;
          if (!aborted(e) && !transient(e)) {
            handlers.current.onError(e);
            return;
          }
          setLost(true);
        }
        await wait(delay, stop.signal);
        delay = Math.min(20000, delay * 2);
      }
    }
    follow();
    return () => stop.abort();
  }, [api, id, nonce]);

  return {
    job: job?.id === id ? job : undefined,
    lost: !!id && lost,
    reconnect,
  };
}
