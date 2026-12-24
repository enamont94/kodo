"use client";
import { useState } from "react";
import type { Session, SupabaseClient } from "@supabase/supabase-js";
import {
  Check,
  ChevronRight,
  CircleAlert,
  CircleDashed,
  LoaderCircle,
  RefreshCw,
  ArrowRight,
  LogOut,
} from "lucide-react";
import { Button } from "./button";
import { Mark } from "./mark";
import type { Status } from "./types";

const where: Record<string, string> = {
  app: "API",
  worker: "Worker",
};

const errors: Record<string, string> = {
  invalid_credentials: "E-mail ou mot de passe incorrect.",
  email_not_confirmed: "Confirmez votre e-mail avant de vous connecter.",
  user_already_exists: "Un compte existe déjà avec cet e-mail.",
  signup_disabled: "La création de compte est désactivée.",
  weak_password: "Mot de passe trop faible.",
  over_request_rate_limit: "Trop d’essais. Réessayez dans quelques minutes.",
};

/** Start screen: sign-in first, then the status of the services. */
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
  const troubled = !!error || (!!status && !status.ready);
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
    if (error) setMsg(errors[error.code || ""] || error.message);
    else if (signup && !data.session)
      setMsg("Compte créé. Confirmez votre e-mail puis connectez-vous.");
  }

  return (
    <section className="connect" aria-labelledby="connect-title">
      <div className="connectCard">
        <Mark size={40} />
        <h1 id="connect-title">
          {signup && needsLogin ? "Créer un compte" : "Connexion"}
        </h1>
        <p className="hint">
          {status?.demo
            ? "Espace local de démonstration · aucun compte requis."
            : "Décrivez un changement, Kodo l’écrit."}
        </p>

        {needsLogin && (
          <form
            className="login"
            onSubmit={(e) => {
              e.preventDefault();
              submit(new FormData(e.currentTarget));
            }}
          >
            <input
              name="email"
              className="field"
              aria-label="E-mail"
              inputMode="email"
              autoCapitalize="none"
              enterKeyHint="next"
              placeholder="E-mail"
              type="email"
              required
              autoComplete="email"
            />
            <input
              className="field"
              aria-label="Mot de passe"
              enterKeyHint="go"
              name="password"
              placeholder="Mot de passe"
              type="password"
              minLength={6}
              required
              autoComplete={signup ? "new-password" : "current-password"}
            />
            <Button type="submit" disabled={busy}>
              {busy && <LoaderCircle className="spin" />}
              {signup ? "Créer le compte" : "Se connecter"}
            </Button>
            <button
              type="button"
              className="link"
              onClick={() => setSignup(!signup)}
            >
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
              <LogOut /> Se déconnecter
            </button>
          </p>
        )}

        {status && !status.ready && (
          <p className="hint">
            Kodo ne peut pas démarrer tant que les services requis ci-dessous ne
            répondent pas. Les variables se règlent dans Vercel › Settings ›
            Environment Variables, puis il faut redéployer.
          </p>
        )}

        {!needsLogin && (
          <Button type="button" disabled={!canEnter} onClick={enter}>
            Entrer dans le studio <ArrowRight />
          </Button>
        )}

        {/* Diagnostics stay out of the way unless something is wrong. */}
        <details className="services" open={troubled || (!!status && !needsLogin)}>
          <summary>
            {!status && !error ? (
              <LoaderCircle className="spin" />
            ) : troubled ? (
              <CircleAlert />
            ) : (
              <Check />
            )}
            {!status && !error
              ? "Vérification des services…"
              : troubled
                ? "Un service ne répond pas"
                : "Services opérationnels"}
            <ChevronRight className="chevron" />
          </summary>
          <ul className="checks" aria-label="Services">
            {!status && !error && (
              <li>
                <LoaderCircle className="spin" />
                <span>Interrogation du serveur Kodo</span>
              </li>
            )}
            {error && (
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
                {c.ok ? (
                  <Check />
                ) : c.required ? (
                  <CircleAlert />
                ) : (
                  <CircleDashed />
                )}
                <span>
                  <b>{c.label}</b>
                  <small>{c.detail}</small>
                </span>
                <em>{where[c.where] || c.where}</em>
              </li>
            ))}
          </ul>
          <Button variant="outline" type="button" onClick={retry}>
            <RefreshCw /> Vérifier
          </Button>
        </details>
      </div>
    </section>
  );
}
