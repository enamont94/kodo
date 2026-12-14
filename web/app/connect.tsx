"use client";
import { useState } from "react";
import type { Session, SupabaseClient } from "@supabase/supabase-js";
import {
  Check,
  CircleAlert,
  CircleDashed,
  LoaderCircle,
  RefreshCw,
  ArrowRight,
  LogOut,
} from "lucide-react";
import { Button } from "./button";
import type { Status } from "./types";

const where: Record<string, string> = {
  app: "API",
  worker: "Worker",
};

/** Start screen: connection status of every service, then sign-in. */
export function Connect({
  status,
  error,
  client,
  session,
  retry,
  enter,
}: {
  status?: Status;
  error: string;
  client: SupabaseClient | null;
  session: Session | null;
  retry: () => void;
  enter: () => void;
}) {
  const [msg, setMsg] = useState(""),
    [busy, setBusy] = useState(false),
    [signup, setSignup] = useState(false);
  const needsLogin = !!client && !session;
  const canEnter = !!status?.ready && !needsLogin;

  async function submit(form: FormData) {
    if (!client) return;
    setBusy(true);
    setMsg("");
    const creds = {
      email: String(form.get("email")),
      password: String(form.get("password")),
    };
    const { data, error } = signup
      ? await client.auth.signUp(creds)
      : await client.auth.signInWithPassword(creds);
    setBusy(false);
    if (error) setMsg(error.message);
    else if (signup && !data.session)
      setMsg("Compte créé. Confirmez votre e-mail puis connectez-vous.");
  }

  return (
    <section className="connect" aria-labelledby="connect-title">
      <div className="connectCard">
        <span className="mark" />
        <h1 id="connect-title">Connexion</h1>
        <p className="muted">
          {status
            ? status.demo
              ? "Espace local de démonstration · aucun compte requis."
              : "État des services Kodo · " + status.environment
            : error || "Vérification des services…"}
        </p>

        <ul className="checks" aria-label="Services">
          {!status && !error && (
            <li>
              <LoaderCircle className="spin" />
              <span>Interrogation du serveur Kodo</span>
            </li>
          )}
          {!status && error && (
            <li className="ko">
              <CircleAlert />
              <span>
                <b>Serveur Kodo</b>
                <small>{error}</small>
              </span>
            </li>
          )}
          {status?.checks.map((c) => (
            <li
              key={c.id}
              className={c.ok ? "ok" : c.required ? "ko" : "opt"}
              data-check={c.id}
            >
              {c.ok ? <Check /> : c.required ? <CircleAlert /> : <CircleDashed />}
              <span>
                <b>{c.label}</b>
                <small>{c.detail}</small>
              </span>
              <em>{where[c.where] || c.where}</em>
            </li>
          ))}
        </ul>

        {needsLogin && (
          <form
            className="login inline"
            onSubmit={(e) => {
              e.preventDefault();
              submit(new FormData(e.currentTarget));
            }}
          >
            <input name="email" placeholder="E-mail" type="email" required autoComplete="email" />
            <input
              name="password"
              placeholder="Mot de passe"
              type="password"
              minLength={6}
              required
              autoComplete={signup ? "new-password" : "current-password"}
            />
            <Button disabled={busy}>
              {busy && <LoaderCircle className="spin" size={15} />}
              {signup ? "Créer le compte" : "Se connecter"}
            </Button>
            <button type="button" className="link" onClick={() => setSignup(!signup)}>
              {signup ? "J’ai déjà un compte" : "Créer un compte"}
            </button>
            {msg && <p role="status">{msg}</p>}
          </form>
        )}

        {session && (
          <p className="who">
            Connecté · {session.user.email}
            <button
              type="button"
              className="link"
              onClick={() => client?.auth.signOut()}
            >
              <LogOut size={13} /> Se déconnecter
            </button>
          </p>
        )}

        {status && !status.ready && (
          <p className="hint">
            Ajoutez les variables manquantes dans Vercel → Settings →
            Environment Variables, puis redéployez.
          </p>
        )}

        <div className="row">
          <Button variant="outline" type="button" onClick={retry}>
            <RefreshCw size={15} /> Vérifier
          </Button>
          <Button type="button" disabled={!canEnter} onClick={enter}>
            Entrer dans le studio <ArrowRight size={15} />
          </Button>
        </div>
      </div>
    </section>
  );
}
