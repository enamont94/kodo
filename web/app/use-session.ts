"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  createClient,
  type Session,
  type SupabaseClient,
} from "@supabase/supabase-js";
import { ApiError, createApi, message, origin } from "./api";
import type { Status } from "./types";

const clients = new Map<string, SupabaseClient>();
function supabase(url?: string, key?: string) {
  url ||= process.env.NEXT_PUBLIC_SUPABASE_URL;
  key ||=
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ||
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (!url || !key) return null;
  if (!clients.has(url)) clients.set(url, createClient(url, key));
  return clients.get(url)!;
}

/** Server status, Supabase session and the authenticated API client. */
export function useSession() {
  const [status, setStatus] = useState<Status>();
  const [error, setError] = useState("");
  const [client, setClient] = useState<SupabaseClient | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [resolved, setResolved] = useState(false);

  const check = useCallback(async () => {
    setError("");
    try {
      const r = await fetch(origin + "/api/status", {
        cache: "no-store",
        signal: AbortSignal.timeout(15000),
      });
      if (!r.ok)
        throw new ApiError(
          (await r.json().catch(() => ({}))).detail ||
            "Serveur Kodo indisponible (" + r.status + ")",
          r.status,
        );
      const next: Status = await r.json();
      const sb = next.demo
        ? null
        : supabase(next.auth?.url, next.auth?.anon_key);
      setStatus(next);
      setClient(sb);
      if (!sb) setResolved(true);
    } catch (e) {
      setError(message(e)); // The last known status is kept: do not eject the user.
    }
  }, []);

  useEffect(() => {
    check();
  }, [check]);
  useEffect(() => {
    if (status) return;
    window.addEventListener("online", check);
    return () => window.removeEventListener("online", check);
  }, [check, status]);

  useEffect(() => {
    if (!client) return setSession(null);
    client.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setResolved(true);
    });
    const sub = client.auth.onAuthStateChange((_, s) => setSession(s));
    return () => sub.data.subscription.unsubscribe();
  }, [client]);

  // Reading the session on every call refreshes a token that expired while the
  // phone was locked, instead of failing with 401.
  const api = useMemo(
    () =>
      createApi(async () =>
        client
          ? (await client.auth.getSession()).data.session?.access_token
          : undefined,
      ),
    [client],
  );
  return {
    status,
    error,
    client,
    session,
    api,
    check,
    loading: !error && (!status || !resolved),
    unlocked: !!status?.ready && (status.demo || (!!client && !!session)),
  };
}
