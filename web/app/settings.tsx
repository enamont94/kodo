"use client";
import { useEffect, useState } from "react";
import {
  CircleAlert,
  CircleCheck,
  CircleDashed,
  LoaderCircle,
  LogOut,
  Monitor,
  Moon,
  RefreshCw,
  Sun,
} from "lucide-react";
import { message, type Api } from "./api";
import { Button } from "./button";
import { ago, short } from "./format";
import { Sheet } from "./sheet";
import { Meter } from "./sidebar";
import type { Connection, Integration, Project, Studio } from "./types";
import type { Theme } from "./use-screen";

const states: Record<string, [string, "ok" | "bad" | "off"]> = {
  CONNECTED: ["Connecté", "ok"],
  DISCONNECTED: ["Non connecté", "off"],
  EXPIRED: ["Expiré", "bad"],
  ERROR: ["En erreur", "bad"],
  INSUFFICIENT_PERMISSIONS: ["Droits insuffisants", "bad"],
};
const modes: Record<string, string> = {
  docker: "Bac à sable Docker",
  direct: "Sans exécution",
  demo: "Démonstration locale",
};
const themes: [Theme, string, typeof Sun][] = [
  ["system", "Système", Monitor],
  ["light", "Clair", Sun],
  ["dark", "Sombre", Moon],
];
function Integrations({ api }: { api: Api }) {
  const [items, setItems] = useState<Integration[]>();
  const [error, setError] = useState("");
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    let current = true;
    setItems(undefined);
    setError("");
    api
      .get("/integrations")
      .then((r) => current && setItems(r.items || []))
      .catch((e) => current && setError(message(e)));
    return () => {
      current = false;
    };
  }, [api, nonce]);
  return (
    <section>
      <div className="setHead">
        <h3>Intégrations</h3>
        <button
          type="button"
          className="link"
          disabled={!items && !error}
          onClick={() => setNonce((n) => n + 1)}
        >
          <RefreshCw /> Vérifier
        </button>
      </div>
      {error && <p className="notice bad">{error}</p>}
      {!items && !error && (
        <p className="loading" role="status">
          <LoaderCircle className="spin" /> Vérification des services…
        </p>
      )}
      <ul className="rows">
        {items?.map((i) => {
          const [text, kind] = states[i.state] || [i.state, "off"];
          const Icon =
            kind === "ok"
              ? CircleCheck
              : kind === "bad"
                ? CircleAlert
                : CircleDashed;
          return (
            <li key={i.id} data-integration={i.id}>
              <Icon className={"state " + kind} aria-hidden="true" />
              <div>
                <strong>{i.label}</strong>
                <p>{i.detail}</p>
              </div>
              <span className="stamp">
                {text}
                {i.checked > 0 && <small>{ago(i.checked)}</small>}
              </span>
            </li>
          );
        })}
        {items && !items.length && (
          <li className="empty">Aucune intégration déclarée par le serveur.</li>
        )}
      </ul>
    </section>
  );
}
function Service({
  service,
  connect,
}: {
  service: Connection;
  connect: (c: Connection, form: FormData, off?: boolean) => Promise<void>;
}) {
  const names = Object.keys(service.tools || {});
  const [busy, setBusy] = useState(false);
  async function run(form: FormData, off = false) {
    setBusy(true);
    await connect(service, form, off);
    setBusy(false);
  }
  return (
    <form
      className="serviceForm"
      onSubmit={(e) => {
        e.preventDefault();
        run(new FormData(e.currentTarget));
      }}
    >
      <strong>
        {service.name} <small>{service.type}</small>
      </strong>
      {names.length ? (
        <>
          <p className="hint">Outils autorisés : {names.join(", ")}</p>
          <Button
            variant="outline"
            disabled={busy}
            onClick={() => run(new FormData(), true)}
          >
            Déconnecter
          </Button>
        </>
      ) : (
        <>
          <input
            className="field"
            aria-label={"Endpoint de " + service.name}
            name="url"
            type="url"
            defaultValue={service.url}
          />
          <input
            className="field"
            aria-label={"Clé de " + service.name}
            name="token"
            autoComplete="off"
            placeholder="Clé ou secret OAuth"
            type="password"
          />
          <Button type="submit" disabled={busy}>
            Connecter
          </Button>
        </>
      )}
    </form>
  );
}
export function Settings({
  api,
  data,
  repo,
  project,
  user,
  theme,
  setTheme,
  revoke,
  connect,
  togglePush,
  showStatus,
  signOut,
  close,
}: {
  api: Api;
  data?: Studio;
  repo: string;
  project?: Project;
  user: string;
  theme: Theme;
  setTheme: (t: Theme) => void;
  revoke: (repo: string) => void;
  connect: (c: Connection, form: FormData, off?: boolean) => Promise<void>;
  togglePush: () => Promise<void>;
  showStatus: () => void;
  signOut?: () => void;
  close: () => void;
}) {
  const [pushing, setPushing] = useState(false);
  const [canPush, setCanPush] = useState(true);
  useEffect(() => setCanPush("PushManager" in window), []);
  const shared = Object.entries(data?.projects || {})
    .filter(([, p]) => p.shared)
    .map(([k]) => k);
  const context = project?.context && Object.keys(project.context).length > 0;
  return (
    <Sheet close={close} title="Paramètres" size="wide">
      <div className="settings">
        <section>
          <h3>Apparence</h3>
          <div className="segmented" role="group" aria-label="Thème">
            {themes.map(([id, name, Icon]) => (
              <button
                type="button"
                key={id}
                aria-pressed={theme === id}
                onClick={() => setTheme(id)}
              >
                <Icon /> {name}
              </button>
            ))}
          </div>
        </section>
        {(data?.quota || data?.remaining != null) && (
          <section>
            <h3>Utilisation</h3>
            {data.quota && (
              <Meter
                label="Appels Gemini aujourd’hui"
                used={data.quota.used}
                limit={data.quota.limit}
              />
            )}
            {data.remaining != null && (
              <p className="hint">
                Missions encore possibles cette heure : {data.remaining}
              </p>
            )}
            {data.free && (
              <p className="hint">
                Offre gratuite uniquement. Quand le quota est épuisé, les
                missions attendent puis reprennent seules.
              </p>
            )}
          </section>
        )}
        {data?.runtime && (
          <section>
            <h3>Exécution</h3>
            <ul className="rows">
              <li>
                {data.runtime.executes ? (
                  <CircleCheck className="state ok" aria-hidden="true" />
                ) : (
                  <CircleDashed className="state off" aria-hidden="true" />
                )}
                <div>
                  <strong>
                    {modes[data.runtime.mode] || data.runtime.mode}
                  </strong>
                  <p>{data.runtime.detail}</p>
                </div>
              </li>
            </ul>
          </section>
        )}
        <section>
          <h3>Confidentialité</h3>
          {data?.demo ? (
            <p className="hint">
              En démonstration, le code reste sur cette machine.
            </p>
          ) : shared.length ? (
            <>
              <p className="hint">Dépôts que Gemini peut lire :</p>
              <ul className="rows">
                {shared.map((k) => (
                  <li key={k}>
                    <div>
                      <strong>{short(k)}</strong>
                      <p>{k}</p>
                    </div>
                    <Button
                      variant="outline"
                      aria-label={"Révoquer " + k}
                      onClick={() => revoke(k)}
                    >
                      Révoquer
                    </Button>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="hint">
              Aucun dépôt partagé avec Gemini. Kodo vous le demandera avant la
              première mission.
            </p>
          )}
        </section>
        <Integrations api={api} />
        {!!project?.connections?.length && (
          <section>
            <h3>Services de {short(repo)}</h3>
            {project.connections.map((c) => (
              <Service key={c.name} service={c} connect={connect} />
            ))}
          </section>
        )}
        {data?.push && (
          <section>
            <h3>Notifications</h3>
            {canPush ? (
              <Button
                variant="outline"
                disabled={pushing}
                onClick={async () => {
                  setPushing(true);
                  await togglePush();
                  setPushing(false);
                }}
              >
                {data.subscribed
                  ? "Désactiver les notifications"
                  : "Me prévenir quand une mission est prête"}
              </Button>
            ) : (
              <p className="hint">
                Notifications indisponibles dans ce navigateur. Sur iPhone,
                ajoutez d’abord Kodo à l’écran d’accueil (Partager › Sur l’écran
                d’accueil), puis ouvrez-le depuis l’icône.
              </p>
            )}
          </section>
        )}
        {context && (
          <section>
            <h3>Contexte de {short(repo)}</h3>
            <pre className="context" tabIndex={0}>
              {JSON.stringify(project.context, null, 2)}
            </pre>
          </section>
        )}
        <section>
          <h3>Compte</h3>
          <p className="hint">{user || "Espace local, sans compte."}</p>
          <div className="setActions">
            <Button variant="outline" onClick={showStatus}>
              État des services
            </Button>
            {signOut && (
              <Button variant="outline" onClick={signOut}>
                <LogOut /> Se déconnecter
              </Button>
            )}
          </div>
        </section>
      </div>
    </Sheet>
  );
}
