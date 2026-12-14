"use client";
import { useState, useEffect, useRef } from "react";
import { createClient } from "@supabase/supabase-js";
import { motion } from "framer-motion";
import * as Dialog from "@radix-ui/react-dialog";
import {
  ArrowUp,
  PanelLeft,
  Plus,
  FolderGit2,
  GitBranch,
  ChevronDown,
  Paperclip,
  Settings2,
  Terminal,
  FileCode2,
  GitCompare,
  Monitor,
  Search,
  X,
  Check,
  Box,
  ChevronRight,
  SquarePen,
  Braces,
  Type,
  Palette,
  ShieldCheck,
  Cpu,
  MessageSquare,
  LoaderCircle,
} from "lucide-react";
const configuredApi = process.env.NEXT_PUBLIC_API_URL?.trim().replace(/\/+$/, "");
const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
const sb = supabaseUrl && anonKey ? createClient(supabaseUrl, anonKey) : null;

function apiBase() {
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
  if (!configuredApi && local) return "http://localhost:8000";
  if (!configuredApi) throw Error("Adresse du serveur Kodo manquante. Configurez NEXT_PUBLIC_API_URL sur Vercel puis redéployez.");
  let url;
  try {
    url = new URL(configuredApi);
  } catch {
    throw Error("Adresse du serveur Kodo invalide.");
  }
  if (!local && (url.protocol !== "https:" || ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)))
    throw Error("Configurez une adresse HTTPS publique pour le serveur Kodo.");
  return configuredApi;
}

const labels = {
  queued: "En attente",
  running: "En cours",
  failed: "Échec",
  review: "À approuver",
  pushed: "Branche locale publiée",
  pr_open: "PR ouverte",
  merged: "Fusionnée",
  stopped: "Arrêtée",
  approved: "Approuvée",
  publishing: "Publication",
  merging: "Fusion",
  merge_requested: "Fusion demandée",
  interrupted: "Interrompue",
};
const tabs = [
  ["Terminal", Terminal],
  ["Diff", GitCompare],
  ["Fichiers", FileCode2],
  ["Aperçu", Monitor],
];
const examples = [
  [Type, "Modifier le titre", "Remplace Bonjour par Bienvenue"],
  [Palette, "Changer le fond", "Remplace #fff7ed par #e0f2fe"],
  [
    Braces,
    "Ajuster le texte",
    "Remplace Mon premier projet par Créé avec Kodo",
  ],
];
function Mark() {
  return <span className="mark" aria-hidden="true" />;
}
function Select({ icon: Icon, label, options, value, change }) {
  return (
    <label className="pick">
      <Icon />
      <span>{value || label}</span>
      <ChevronDown size={13} />
      <select
        aria-label={label}
        value={value}
        onChange={(e) => change(e.target.value)}
      >
        {options.map((x) => (
          <option key={x}>{x}</option>
        ))}
      </select>
    </label>
  );
}
function FormLogin() {
  const [err, set] = useState("");
  return (
    <form
      className="login"
      onSubmit={async (e) => {
        e.preventDefault();
        const { error } = await sb.auth.signInWithPassword(
          Object.fromEntries(new FormData(e.target)),
        );
        if (error) set(error.message);
      }}
    >
      <Mark />
      <h2>Connexion à Kodo</h2>
      <input name="email" placeholder="E-mail" type="email" required />
      <input
        name="password"
        placeholder="Mot de passe"
        type="password"
        required
      />
      <button className="primary">Se connecter</button>
      {err}
    </form>
  );
}
function Circuit() {
  return (
    <div className="circuit">
      <svg viewBox="0 0 640 120" aria-hidden="true">
        {[1, -1].map((n) => (
          <g key={n} transform={n === 1 ? "" : "translate(640,0) scale(-1,1)"}>
            {[0, 1, 2].map((v) => (
              <g key={v}>
                <path
                  d={
                    [
                      "M90 23 H179 Q187 23 193 29 L209 45 Q215 51 223 51 H304",
                      "M45 60 H304",
                      "M120 97 H162 Q170 97 176 91 L192 75 Q198 69 206 69 H304",
                    ][v]
                  }
                />
                <circle cx={[90, 45, 120][v]} cy={[23, 60, 97][v]} r="3.5" />
              </g>
            ))}
          </g>
        ))}
      </svg>
      <div>
        <Mark />
      </div>
    </div>
  );
}
export default function Studio() {
  const [auth, login] = useState(null),
    [data, set] = useState(),
    [offline, setOffline] = useState(false),
    [repo, R] = useState(""),
    [branch, B] = useState(""),
    [model, M] = useState(""),
    [prompt, P] = useState(""),
    [file, F] = useState(),
    [err, E] = useState(""),
    [side, S] = useState(true),
    [id, I] = useState(""),
    [job, J] = useState(),
    [tab, T] = useState(0),
    [filter, Q] = useState(""),
    [query, U] = useState(""),
    [semantic, sem] = useState(false),
    [deploy, D] = useState(""),
    [files, L] = useState([]),
    [code, C] = useState(""),
    [pending, W] = useState(false),
    [reload, H] = useState(0);
  const input = useRef(),
    box = useRef();
  const cfg = data?.projects[repo],
    demo = data?.demo;
  function select(k, d = data) {
    R(k);
    B(d?.projects[k]?.branches[0] || "");
    M(d?.projects[k]?.models[0] || "");
  }
  async function api(path, body, signal) {
    const r = await fetch(apiBase() + path, {
      headers: {
        "Content-Type": "application/json",
        ...(auth ? { Authorization: "Bearer " + auth.access_token } : {}),
      },
      method: body ? "POST" : "GET",
      body: body ? JSON.stringify(body) : undefined,
      signal,
    });
    if (!r.ok) {
      const msg = (await r.json()).detail;
      throw Error(typeof msg === "string" ? msg : "Requête refusée");
    }
    return path.endsWith("/events") ? r : r.json();
  }
  const fail = (e) => {
    if (e.name !== "AbortError")
      E(
        /^(Failed to fetch|Load failed|NetworkError)/i.test(e.message)
          ? "API inaccessible. Vérifiez la connexion au serveur Kodo."
          : e.message,
      );
  };
  useEffect(() => {
    S(window.innerWidth > 760);
    if (sb) {
      const { data } = sb.auth.onAuthStateChange((_, s) => login(s));
      return () => data.subscription.unsubscribe();
    }
  }, []);
  function refresh() {
    setOffline(false);
    E("");
    api("/studio", undefined, AbortSignal.timeout(15000))
      .then((d) => {
        set(d);
        if (!repo) select(Object.keys(d.projects)[0] || "", d);
      })
      .catch((e) => {
        setOffline(true);
        if (e.name === "TimeoutError") E("Le serveur Kodo ne répond pas.");
        else fail(e);
      });
  }
  useEffect(() => {
    if (!sb || auth) refresh();
  }, [auth]);
  useEffect(() => {
    if (!id) return;
    const ctrl = new AbortController();
    async function read() {
      const r = await api("/jobs/" + id + "/events", null, ctrl.signal);
      const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += value;
        const parts = buf.split("\n\n");
        buf = parts.pop();
        for (const line of parts)
          if (line.startsWith("data: ")) {
            const j = JSON.parse(line.slice(6));
            J(j);
            R(j.repo);
            B(j.branch);
            M(j.model);
          }
      }
      refresh();
    }
    read().catch(fail);
    return () => ctrl.abort();
  }, [id, reload, auth]);
  useEffect(() => {
    if (tab !== 2 || !id) return;
    const c = new AbortController();
    api(
      "/jobs/" +
        id +
        "/files?q=" +
        encodeURIComponent(query) +
        "&semantic=" +
        semantic,
      null,
      c.signal,
    )
      .then((x) => L(x.files || []))
      .catch(fail);
    return () => c.abort();
  }, [id, query, semantic, tab, job?.state]);
  function open(i = "") {
    E("");
    D("");
    J(null);
    I(i);
    T(0);
    C("");
    L([]);
    U("");
    P("");
    F(null);
    H((x) => x + 1);
    if (window.innerWidth <= 760) S(false);
  }
  async function send(action) {
    if (pending) return;
    E("");
    W(true);
    try {
      const result = action
        ? await api("/jobs/" + id + "/" + action, {})
        : await api("/jobs", {
            repo,
            branch,
            model,
            prompt,
            attachment: file?.body || "",
          });
      open(result.id);
      refresh();
    } catch (e) {
      fail(e);
    } finally {
      W(false);
    }
  }
  if (sb && !auth) return <FormLogin />;
  const state = job?.state;
  const actions = {
    running: ["stop", "Arrêter"],
    queued: ["stop", "Arrêter"],
    failed: ["retry", "Réessayer"],
    interrupted: ["retry", "Réessayer"],
    stopped: ["retry", "Réessayer"],
    review: ["approve", "Approuver et publier"],
    pr_open: cfg?.merge ? ["merge", "Fusionner"] : null,
    merged: ["rollback", "Préparer le revert"],
    pushed: ["rollback", "Annuler par revert"],
  }[state];
  return (
    <main>
      {side && (
        <>
          <div className="overlay" onClick={() => S(false)} />
          <aside>
            <div className="brand">
              <Mark />
              KODO
              <button aria-label="Masquer le panneau" onClick={() => S(false)}>
                <PanelLeft />
              </button>
            </div>
            <button className="new" onClick={() => open()}>
              <SquarePen />
              Nouvelle mission
              <Plus size={15} />
            </button>
            <h3>Projets</h3>
            {Object.keys(data?.projects || {}).map((k) => (
              <button
                key={k}
                className={"item " + (repo === k ? "sel" : "")}
                onClick={() => {
                  open();
                  select(k);
                }}
              >
                <FolderGit2 />
                <span>{k.split("/")[1]}</span>
                {repo === k && <Check size={14} />}
              </button>
            ))}
            <div className="section">
              <h3>Historique</h3>
              <Search />
            </div>
            <input
              className="search"
              value={filter}
              onChange={(e) => Q(e.target.value)}
              placeholder="Rechercher une mission…"
            />
            <div className="grow overflow-auto">
              {data?.history
                .filter((x) =>
                  x.prompt.toLowerCase().includes(filter.toLowerCase()),
                )
                .map((x) => (
                  <button
                    key={x.id}
                    className={"item " + (id === x.id ? "sel" : "")}
                    onClick={() => open(x.id)}
                  >
                    <MessageSquare />
                    <span>{x.prompt}</span>
                  </button>
                ))}
              {!data?.history.length && (
                <p className="muted text-xs py-3 px-2">
                  Aucune mission récente
                </p>
              )}
            </div>
            <Dialog.Root>
              <Dialog.Trigger className="item">
                <Settings2 />
                Fournisseurs IA
              </Dialog.Trigger>
              <Dialog.Portal>
                <Dialog.Overlay className="shade" />
                <Dialog.Content className="modal">
                  <Dialog.Title>Fournisseurs IA</Dialog.Title>
                  <Dialog.Description>
                    Modèles autorisés pour {repo}
                  </Dialog.Description>
                  {cfg?.models.map((m) => (
                    <button className="item" key={m} onClick={() => M(m)}>
                      <Cpu />
                      {m}
                      {model === m && <Check />}
                    </button>
                  ))}
                  <p>
                    {demo
                      ? "La démo exécute des remplacements de texte sans appel IA."
                      : data?.free
                        ? "Mode gratuit uniquement. Les autorisations sont définies sur le serveur."
                        : "Accès selon la politique du projet."}
                  </p>
                  <Dialog.Close className="close" aria-label="Fermer">
                    <X />
                  </Dialog.Close>
                </Dialog.Content>
              </Dialog.Portal>
            </Dialog.Root>
            {data?.remaining != null && (
              <small className="pl-3">
                {data.remaining} missions restantes cette heure
              </small>
            )}
            <div className="profile">
              <b>{auth?.user.email[0].toUpperCase() || "K"}</b>
              <div>
                {auth?.user.email || "Espace local"}
                <small>{demo ? "Démonstration" : "Studio Kodo"}</small>
              </div>
              {sb && (
                <button
                  onClick={() =>
                    sb.auth.signOut().then(() => location.reload())
                  }
                >
                  Quitter
                </button>
              )}
            </div>
          </aside>
        </>
      )}
      <section className="canvas">
        <header>
          {!side && (
            <button aria-label="Menu" onClick={() => S(true)}>
              <PanelLeft />
            </button>
          )}
          <span className="muted">Studio</span>
          <ChevronRight size={14} />
          <strong>{id ? "Mission" : "Nouvelle mission"}</strong>
          <div className="badge">
            <span className={data ? "dot" : ""} />
            {demo
              ? "Démo locale"
              : data
                ? data.free
                  ? "Gratuit uniquement"
                  : "Connecté"
                : offline
                  ? <button type="button" onClick={refresh}>Hors ligne · Réessayer</button>
                  : "Connexion…"}
          </div>
        </header>
        {err && (
          <div role="alert">
            {err}
            <button onClick={() => E("")}>
              <X />
            </button>
          </div>
        )}
        {!id ? (
          <motion.div
            className="start"
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
          >
            <Circuit />
            <h1>Que voulez-vous créer ?</h1>
            <p>
              {demo
                ? "Essayez une modification sur le dépôt de démonstration."
                : "Décrivez votre mission. Kodo prépare les modifications à valider."}
            </p>
            <div className="composer">
              <textarea
                aria-label="Mission"
                ref={box}
                placeholder={
                  demo
                    ? "Remplace Bonjour par Bienvenue…"
                    : "Décrivez une fonctionnalité, un bug ou une amélioration…"
                }
                value={prompt}
                maxLength={5000}
                onChange={(e) => P(e.target.value)}
                onKeyDown={(e) => {
                  if (
                    e.key === "Enter" &&
                    !e.shiftKey &&
                    !e.nativeEvent.isComposing &&
                    prompt.trim().length >= 3 &&
                    model
                  ) {
                    e.preventDefault();
                    send();
                  }
                }}
              />
              {file && (
                <button onClick={() => F(null)}>
                  {file.name}
                  <X />
                </button>
              )}
              <div className="tools">
                {!demo && (
                  <>
                    <input
                      hidden
                      type="file"
                      ref={input}
                      accept=".md,.txt"
                      onChange={async (e) => {
                        const f = e.target.files[0];
                        e.target.value = "";
                        if (!f) return;
                        if (
                          f.size > 12000 ||
                          !/^([^.]+)\.(md|txt)$/i.test(f.name)
                        )
                          return E("Document .txt ou .md de 12 Ko maximum");
                        F({ name: f.name, body: await f.text() });
                      }}
                    />
                    <button
                      aria-label="Joindre un document"
                      onClick={() => input.current.click()}
                    >
                      <Paperclip />
                    </button>
                  </>
                )}
                <Select
                  icon={FolderGit2}
                  label="Dépôt"
                  options={Object.keys(data?.projects || {})}
                  value={repo}
                  change={(k) => select(k)}
                />
                <Select
                  icon={GitBranch}
                  label="Branche"
                  options={cfg?.branches || []}
                  value={branch}
                  change={B}
                />
                <div className="grow" />
                <Select
                  icon={Box}
                  label="Modèle"
                  options={cfg?.models || []}
                  value={model}
                  change={M}
                />
                <button
                  className="go"
                  aria-label="Lancer la mission"
                  disabled={!model || pending || prompt.trim().length < 3}
                  onClick={() => send()}
                >
                  <ArrowUp size={21} />
                </button>
              </div>
            </div>
            {demo && (
              <div className="examples">
                {examples.map(([Icon, name, s]) => (
                  <button
                    key={name}
                    onClick={() => {
                      P(s);
                      box.current.focus();
                    }}
                  >
                    <Icon />
                    {name}
                  </button>
                ))}
              </div>
            )}
            {data && !model && <p>Aucun modèle autorisé pour ce projet.</p>}
          </motion.div>
        ) : job ? (
          <div className="work">
            <div className="row">
              <small>
                {job.repo} / {job.branch}
              </small>
              <span className="status">{labels[state]}</span>
            </div>
            <h2>{job.prompt}</h2>
            <div className="row wrap">
              <span>
                {job.provider || job.model} · {job.tokens ?? "—"} tokens ·{" "}
                {job.attempt || 0}/{demo || job.rollback ? 1 : 3} essais
              </span>
              {job.url && (
                <a href={job.url} rel="noreferrer" target="_blank">
                  Voir la PR ↗
                </a>
              )}
              {state === "review" && cfg?.auto && (
                <button
                  onClick={() => {
                    if (
                      confirm(
                        "Publier et tenter une fusion automatique si la branche est protégée et les contrôles validés ?",
                      )
                    )
                      send("approve_auto");
                  }}
                >
                  Approuver avec fusion auto
                </button>
              )}
              {actions && (
                <button
                  disabled={pending}
                  className="primary"
                  onClick={() => {
                    if (
                      !["approve", "merge", "rollback"].includes(actions[0]) ||
                      confirm(actions[1] + " ?")
                    )
                      send(actions[0]);
                  }}
                >
                  {actions[1]}
                </button>
              )}
            </div>
            {job.url && (
              <div className="row mt-4">
                <button
                  onClick={() =>
                    api("/jobs/" + id + "/deployment", {})
                      .then((d) => D(d.status))
                      .catch(fail)
                  }
                >
                  Vérifier le déploiement
                </button>
                {deploy}
              </div>
            )}
            {state === "review" && (
              <p className="mt-4">
                Vérifiez le diff avant de publier la branche et d’ouvrir une PR.
              </p>
            )}
            <div className="roles">
              {Array.from(
                new Set(
                  job.events
                    .map((e) => e[1].split(" · ")[0])
                    .filter((x) =>
                      [
                        "Explorer",
                        "Architect",
                        "Designer",
                        "Developer",
                        "QA",
                        "QA Engineer",
                        "Security Engineer",
                        "DevOps",
                      ].includes(x),
                    ),
                ),
              ).map((x) => (
                <span key={x}>{x}</span>
              ))}
            </div>
            <div className="viewer">
              <nav>
                {tabs.map(([name, Icon], n) => (
                  <button
                    key={name}
                    className={tab === n ? "active" : ""}
                    onClick={() => T(n)}
                  >
                    <Icon />
                    {name}
                  </button>
                ))}
              </nav>
              {tab === 0 && (
                <div className="term">
                  {job.events.map(([at, line], n) => (
                    <pre key={n}>
                      <time>
                        {new Date(at * 1000).toLocaleTimeString("fr-FR")}
                      </time>
                      {labels[line] || line}
                    </pre>
                  ))}
                </div>
              )}
              {tab === 1 && (
                <div className="term">
                  {job.diff?.split("\n").map((l, n) => (
                    <pre
                      className={
                        l.startsWith("+")
                          ? "plus"
                          : l.startsWith("-")
                            ? "minus"
                            : ""
                      }
                      key={n}
                    >
                      {l}
                    </pre>
                  )) || "Aucune modification."}
                </div>
              )}
              {tab === 2 && (
                <div className="explore">
                  <div>
                    <input
                      placeholder="Chercher…"
                      value={query}
                      onChange={(e) => U(e.target.value)}
                    />
                    {data?.semantic && (
                      <label className="flex items-center gap-2">
                        <input
                          style={{ width: 16 }}
                          type="checkbox"
                          checked={semantic}
                          onChange={(e) => sem(e.target.checked)}
                        />
                        Sémantique
                      </label>
                    )}
                    {files.map((path) => (
                      <button
                        key={path}
                        onClick={() =>
                          api(
                            "/jobs/" +
                              id +
                              "/files?path=" +
                              encodeURIComponent(path),
                          )
                            .then((d) => C(d.content))
                            .catch(fail)
                        }
                      >
                        {path}
                      </button>
                    ))}
                  </div>
                  <pre>{code}</pre>
                </div>
              )}
              {tab === 3 &&
                (job.preview ? (
                  <iframe
                    title="Aperçu"
                    sandbox=""
                    srcDoc={
                      "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; form-action 'none'\">" +
                      job.preview
                    }
                  />
                ) : (
                  <p className="p-6">Aucun index.html à afficher.</p>
                ))}
            </div>
            {job.sha && (
              <pre className="mt-4 break-all whitespace-pre-wrap">
                Commit · {job.sha}
              </pre>
            )}
          </div>
        ) : (
          <LoaderCircle className="animate-spin m-auto" />
        )}
        {!id && (
          <footer>
            <ShieldCheck />
            {demo
              ? "Git local · Aucun envoi vers GitHub"
              : "Validation avant publication"}
          </footer>
        )}
      </section>
    </main>
  );
}
